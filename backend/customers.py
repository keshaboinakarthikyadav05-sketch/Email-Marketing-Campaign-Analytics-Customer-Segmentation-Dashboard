import io
import os
import secrets
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from flask import Blueprint, current_app, jsonify, request, send_file

from backend.auth import current_user_id, login_required
from backend.validation import VALID_SUBSCRIPTION_STATUSES, is_customer_eligible, is_valid_email
from database import get_db, log_audit

customers_bp = Blueprint("customers", __name__, url_prefix="/api/customers")

ALLOWED_SORT_COLS = {
    "id": "c.id",
    "full_name": "c.full_name",
    "email": "c.email",
    "age": "c.age",
    "city": "c.city",
    "interest": "c.interest",
    "subscription_status": "c.subscription_status",
    "date_added": "c.date_added",
}

EXPECTED_IMPORT_COLS = {"full_name", "email", "city", "interest", "subscription_status"}
OPTIONAL_IMPORT_COLS = {"age", "gender", "activity_status", "date_added", "consent_status", "consent_date"}

# In-memory cache for previewed imports (cleared after commit; also persisted error reports on disk)
_IMPORT_PREVIEWS: dict[str, dict] = {}


def _normalize_col(col: str) -> str:
    return str(col).strip().lower().replace(" ", "_").replace("-", "_")


def _safe_str(val) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    s = str(val).strip()
    return "" if s.lower() in ("nan", "none", "null") else s


def _safe_int(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    s = str(val).strip()
    if not s or s.lower() in ("nan", "none", "null"):
        return None
    try:
        f = float(s)
        if f.is_integer():
            return int(f)
        return s  # preserve invalid non-integer for reporting
    except ValueError:
        return s


@customers_bp.route("", methods=["GET"])
@login_required
def list_customers():
    search = (request.args.get("search") or "").strip()
    city = (request.args.get("city") or "").strip()
    interest = (request.args.get("interest") or "").strip()
    subscription_status = (request.args.get("subscription_status") or "").strip()
    sort_by = request.args.get("sort_by", "id")
    sort_dir = "ASC" if (request.args.get("sort_dir", "desc").lower() == "asc") else "DESC"
    page = max(1, int(request.args.get("page", 1)))
    per_page = min(100, max(5, int(request.args.get("per_page", 15))))

    sort_col = ALLOWED_SORT_COLS.get(sort_by, "c.id")

    where_clauses = []
    params = []

    if search:
        where_clauses.append("(c.full_name LIKE ? OR c.email LIKE ? OR c.city LIKE ? OR c.interest LIKE ?)")
        like = f"%{search}%"
        params.extend([like, like, like, like])
    if city:
        where_clauses.append("lower(c.city) = lower(?)")
        params.append(city)
    if interest:
        where_clauses.append("lower(c.interest) = lower(?)")
        params.append(interest)
    if subscription_status:
        where_clauses.append("lower(c.subscription_status) = lower(?)")
        params.append(subscription_status)

    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    db = get_db()
    total = db.execute(f"SELECT COUNT(*) FROM customers c {where_sql}", params).fetchone()[0]
    offset = (page - 1) * per_page

    rows = db.execute(
        f"""
        SELECT c.id, c.full_name, c.email, c.age, c.gender, c.city, c.interest,
               c.subscription_status, c.activity_status, c.date_added, c.created_at, c.updated_at,
               cc.consent_status, cc.consent_date, cc.unsubscribe_date, cc.consent_source
        FROM customers c
        LEFT JOIN customer_consent cc ON cc.customer_id = c.id
        {where_sql}
        ORDER BY {sort_col} {sort_dir}
        LIMIT ? OFFSET ?
        """,
        (*params, per_page, offset),
    ).fetchall()

    items = []
    for r in rows:
        item = dict(r)
        eligible, reasons = is_customer_eligible(item)
        item["email_valid"] = is_valid_email(item.get("email"))
        item["marketing_eligible"] = eligible
        item["eligibility_reasons"] = reasons
        items.append(item)

    # Distinct filter options from DB
    cities = [r[0] for r in db.execute("SELECT DISTINCT city FROM customers WHERE city IS NOT NULL AND trim(city) != '' ORDER BY city").fetchall()]
    interests = [r[0] for r in db.execute("SELECT DISTINCT interest FROM customers WHERE interest IS NOT NULL AND trim(interest) != '' ORDER BY interest").fetchall()]
    statuses = [r[0] for r in db.execute("SELECT DISTINCT subscription_status FROM customers WHERE subscription_status IS NOT NULL AND trim(subscription_status) != '' ORDER BY subscription_status").fetchall()]

    return jsonify({
        "items": items,
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": max(1, (total + per_page - 1) // per_page),
        },
        "filters": {
            "cities": cities,
            "interests": interests,
            "subscription_statuses": statuses,
        },
    })


@customers_bp.route("/<int:customer_id>", methods=["GET"])
@login_required
def get_customer(customer_id: int):
    db = get_db()
    row = db.execute(
        """
        SELECT c.*, cc.consent_status, cc.consent_date, cc.unsubscribe_date, cc.consent_source, cc.updated_at AS consent_updated_at
        FROM customers c
        LEFT JOIN customer_consent cc ON cc.customer_id = c.id
        WHERE c.id = ?
        """,
        (customer_id,),
    ).fetchone()
    if not row:
        return jsonify({"error": "Customer not found."}), 404

    item = dict(row)
    eligible, reasons = is_customer_eligible(item)
    item["email_valid"] = is_valid_email(item.get("email"))
    item["marketing_eligible"] = eligible
    item["eligibility_reasons"] = reasons
    return jsonify(item)


@customers_bp.route("", methods=["POST"])
@login_required
def create_customer():
    data = request.get_json(silent=True) or {}
    full_name = _safe_str(data.get("full_name"))
    email = _safe_str(data.get("email")).lower()
    age_raw = data.get("age")
    gender = _safe_str(data.get("gender")) or None
    city = _safe_str(data.get("city"))
    interest = _safe_str(data.get("interest"))
    sub_status = _safe_str(data.get("subscription_status")) or "Subscribed"
    activity_status = _safe_str(data.get("activity_status")) or "Active"
    date_added = _safe_str(data.get("date_added")) or date.today().isoformat()
    consent_status = _safe_str(data.get("consent_status"))

    errors = []
    if not full_name:
        errors.append("Full Name is required.")
    if not email:
        errors.append("Email Address is required.")
    elif not is_valid_email(email):
        errors.append("Email Address format is invalid.")

    age = None
    if age_raw not in (None, ""):
        try:
            age = int(age_raw)
            if age < 13 or age > 110:
                errors.append("Age must be between 13 and 110.")
        except (ValueError, TypeError):
            errors.append("Age must be a valid integer.")

    if sub_status not in VALID_SUBSCRIPTION_STATUSES:
        errors.append("Subscription Status must be 'Subscribed' or 'Unsubscribed'.")
    if activity_status not in ("Active", "Inactive", "New"):
        activity_status = "Active"

    if errors:
        return jsonify({"error": " ".join(errors), "errors": errors}), 400

    db = get_db()
    dup = db.execute("SELECT id FROM customers WHERE lower(email) = lower(?)", (email,)).fetchone()
    if dup:
        return jsonify({"error": f"A customer with email '{email}' already exists (ID #{dup['id']})."}), 409

    cur = db.execute(
        """
        INSERT INTO customers
            (full_name, email, age, gender, city, interest, subscription_status, activity_status, date_added)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (full_name, email, age, gender, city, interest, sub_status, activity_status, date_added),
    )
    cid = cur.lastrowid

    if not consent_status:
        consent_status = "Granted" if sub_status == "Subscribed" else "Revoked"
    consent_date = date_added if consent_status == "Granted" else None
    unsubscribe_date = date.today().isoformat() if consent_status == "Revoked" else None

    db.execute(
        """
        INSERT INTO customer_consent (customer_id, consent_status, consent_date, unsubscribe_date, consent_source)
        VALUES (?, ?, ?, ?, ?)
        """,
        (cid, consent_status, consent_date, unsubscribe_date, "Manual Entry"),
    )

    log_audit(db, current_user_id(), "customer", cid, "create", f"Added customer '{full_name}' ({email}).")
    db.commit()
    return jsonify({"message": "Customer added successfully.", "id": cid}), 201


@customers_bp.route("/<int:customer_id>", methods=["PUT"])
@login_required
def update_customer(customer_id: int):
    db = get_db()
    existing = db.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
    if not existing:
        return jsonify({"error": "Customer not found."}), 404

    data = request.get_json(silent=True) or {}
    full_name = _safe_str(data.get("full_name", existing["full_name"]))
    email = _safe_str(data.get("email", existing["email"]))
    city = _safe_str(data.get("city", existing["city"]))
    interest = _safe_str(data.get("interest", existing["interest"]))
    gender = _safe_str(data.get("gender", existing["gender"])) or None
    sub_status = _safe_str(data.get("subscription_status", existing["subscription_status"]))
    activity_status = _safe_str(data.get("activity_status", existing["activity_status"])) or "Active"
    date_added = _safe_str(data.get("date_added", existing["date_added"])) or existing["date_added"]

    age_raw = data.get("age", existing["age"])
    age = None
    if age_raw not in (None, ""):
        try:
            age = int(age_raw)
            if age < 13 or age > 110:
                return jsonify({"error": "Age must be between 13 and 110."}), 400
        except (ValueError, TypeError):
            return jsonify({"error": "Age must be a valid integer."}), 400

    if not full_name:
        return jsonify({"error": "Full Name cannot be empty."}), 400
    if email and not is_valid_email(email):
        return jsonify({"error": "Email Address format is invalid."}), 400
    if sub_status not in VALID_SUBSCRIPTION_STATUSES:
        return jsonify({"error": "Subscription Status must be 'Subscribed' or 'Unsubscribed'."}), 400
    if activity_status not in ("Active", "Inactive", "New"):
        return jsonify({"error": "Activity Status must be 'Active', 'Inactive', or 'New'."}), 400

    db.execute(
        """
        UPDATE customers
        SET full_name = ?, email = ?, age = ?, gender = ?, city = ?, interest = ?,
            subscription_status = ?, activity_status = ?, date_added = ?, updated_at = datetime('now')
        WHERE id = ?
        """,
        (full_name, email.lower() if email else None, age, gender, city, interest, sub_status, activity_status, date_added, customer_id),
    )

    # Keep consent audit trail in sync if subscription status changed
    if sub_status != existing["subscription_status"]:
        today_str = date.today().isoformat()
        consent_row = db.execute("SELECT id FROM customer_consent WHERE customer_id = ?", (customer_id,)).fetchone()
        if sub_status == "Unsubscribed":
            if consent_row:
                db.execute(
                    "UPDATE customer_consent SET consent_status='Revoked', unsubscribe_date=?, updated_at=datetime('now') WHERE customer_id=?",
                    (today_str, customer_id),
                )
            else:
                db.execute(
                    "INSERT INTO customer_consent (customer_id, consent_status, unsubscribe_date, consent_source) VALUES (?, 'Revoked', ?, 'Customer Edit')",
                    (customer_id, today_str),
                )
        else:
            if consent_row:
                db.execute(
                    "UPDATE customer_consent SET consent_status='Granted', consent_date=COALESCE(consent_date, ?), unsubscribe_date=NULL, updated_at=datetime('now') WHERE customer_id=?",
                    (today_str, customer_id),
                )
            else:
                db.execute(
                    "INSERT INTO customer_consent (customer_id, consent_status, consent_date, consent_source) VALUES (?, 'Granted', ?, 'Customer Edit')",
                    (customer_id, today_str),
                )
        log_audit(
            db,
            current_user_id(),
            "customer_consent",
            customer_id,
            "subscription_changed",
            f"Subscription status changed from '{existing['subscription_status']}' to '{sub_status}'.",
        )

    log_audit(db, current_user_id(), "customer", customer_id, "update", f"Updated customer #{customer_id} ({full_name}).")
    db.commit()
    return jsonify({"message": "Customer updated successfully."})


@customers_bp.route("/<int:customer_id>", methods=["DELETE"])
@login_required
def delete_customer(customer_id: int):
    db = get_db()
    existing = db.execute("SELECT id, full_name, email FROM customers WHERE id = ?", (customer_id,)).fetchone()
    if not existing:
        return jsonify({"error": "Customer not found."}), 404

    db.execute("DELETE FROM customers WHERE id = ?", (customer_id,))
    log_audit(db, current_user_id(), "customer", customer_id, "delete", f"Deleted customer #{customer_id} ({existing['full_name']}, {existing['email']}).")
    db.commit()
    return jsonify({"message": "Customer deleted successfully."})


def _read_uploaded_dataframe(file_storage) -> pd.DataFrame:
    filename = (file_storage.filename or "").lower()
    content = file_storage.read()
    if not content:
        raise ValueError("Uploaded file is empty.")

    if filename.endswith(".csv"):
        try:
            df = pd.read_csv(io.BytesIO(content))
        except pd.errors.EmptyDataError:
            raise ValueError("CSV file contains no rows or headers.")
        except Exception as exc:
            raise ValueError(f"Could not parse CSV file: {exc}")
    elif filename.endswith((".xlsx", ".xls")):
        try:
            df = pd.read_excel(io.BytesIO(content))
        except Exception as exc:
            raise ValueError(f"Could not parse Excel file: {exc}")
    else:
        raise ValueError("Unsupported file format. Please upload a .csv, .xlsx, or .xls file.")

    if df.empty and len(df.columns) == 0:
        raise ValueError("File contains no columns or data.")
    return df


@customers_bp.route("/import/preview", methods=["POST"])
@login_required
def import_preview():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded. Please select a CSV or Excel file."}), 400

    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "No file selected."}), 400

    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    if ext not in current_app.config["ALLOWED_EXTENSIONS"]:
        return jsonify({"error": "Invalid file type. Allowed formats: CSV, XLSX, XLS."}), 400

    try:
        df = _read_uploaded_dataframe(f)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    df.columns = [_normalize_col(c) for c in df.columns]

    # Friendly column aliases
    aliases = {
        "name": "full_name",
        "customer_name": "full_name",
        "email_address": "email",
        "mail": "email",
        "status": "subscription_status",
        "sub_status": "subscription_status",
        "interests": "interest",
        "location": "city",
    }
    df = df.rename(columns={k: v for k, v in aliases.items() if k in df.columns and v not in df.columns})

    missing_cols = sorted(EXPECTED_IMPORT_COLS - set(df.columns))
    if missing_cols:
        return jsonify({
            "error": f"Missing required columns: {', '.join(missing_cols)}.",
            "found_columns": list(df.columns),
            "required_columns": sorted(EXPECTED_IMPORT_COLS),
        }), 400

    if len(df) == 0:
        return jsonify({"error": "File has valid headers but contains 0 data rows."}), 400

    db = get_db()
    existing_emails = {
        (r[0] or "").strip().lower()
        for r in db.execute("SELECT email FROM customers WHERE email IS NOT NULL AND trim(email) != ''").fetchall()
    }
    seen_in_file = set()

    valid_rows = []
    rejected_rows = []
    preview_rows = []

    invalid_email_count = 0
    duplicate_count = 0
    missing_data_count = 0

    for idx, row in df.iterrows():
        row_num = int(idx) + 2  # Excel/CSV 1-based + header
        full_name = _safe_str(row.get("full_name"))
        email = _safe_str(row.get("email"))
        email_lower = email.lower()
        age = _safe_int(row.get("age")) if "age" in df.columns else None
        gender = _safe_str(row.get("gender")) if "gender" in df.columns else ""
        city = _safe_str(row.get("city"))
        interest = _safe_str(row.get("interest"))
        sub_status = _safe_str(row.get("subscription_status")) or "Subscribed"
        activity_status = _safe_str(row.get("activity_status")) if "activity_status" in df.columns else "Active"
        if activity_status not in ("Active", "Inactive", "New"):
            activity_status = "Active"
        date_added = _safe_str(row.get("date_added")) if "date_added" in df.columns else ""
        if not date_added:
            date_added = date.today().isoformat()
        consent_status = _safe_str(row.get("consent_status")) if "consent_status" in df.columns else ""
        consent_date = _safe_str(row.get("consent_date")) if "consent_date" in df.columns else ""

        reasons = []
        has_missing = False
        has_invalid_email = False
        has_duplicate = False

        if not full_name:
            reasons.append("Missing full_name")
            has_missing = True
        if not email:
            reasons.append("Missing email")
            has_missing = True
        elif not is_valid_email(email):
            reasons.append(f"Invalid email format: {email}")
            has_invalid_email = True
        else:
            if email_lower in existing_emails:
                reasons.append("Duplicate email (already in database)")
                has_duplicate = True
            elif email_lower in seen_in_file:
                reasons.append("Duplicate email (repeated inside file)")
                has_duplicate = True
            seen_in_file.add(email_lower)

        if not city:
            reasons.append("Missing city")
            has_missing = True
        if not interest:
            reasons.append("Missing interest")
            has_missing = True

        if age is not None:
            if not isinstance(age, int) or age < 13 or age > 110:
                reasons.append(f"Invalid age: {age}")

        if sub_status not in VALID_SUBSCRIPTION_STATUSES:
            reasons.append(f"Invalid subscription_status: {sub_status}")

        record = {
            "row_number": row_num,
            "full_name": full_name,
            "email": email_lower if email else "",
            "age": age if isinstance(age, int) else None,
            "age_raw": age,
            "gender": gender or None,
            "city": city,
            "interest": interest,
            "subscription_status": sub_status,
            "activity_status": activity_status,
            "date_added": date_added,
            "consent_status": consent_status if consent_status in ("Granted", "Revoked", "Pending") else ("Granted" if sub_status == "Subscribed" else "Revoked"),
            "consent_date": consent_date or (date_added if sub_status == "Subscribed" else None),
        }

        if reasons:
            if has_missing:
                missing_data_count += 1
            if has_invalid_email:
                invalid_email_count += 1
            if has_duplicate:
                duplicate_count += 1
            rejected_rows.append({
                "row_number": row_num,
                "full_name": full_name,
                "email": email,
                "city": city,
                "interest": interest,
                "subscription_status": sub_status,
                "rejection_reasons": "; ".join(reasons),
            })
            preview_rows.append({**record, "import_status": "Rejected", "reasons": "; ".join(reasons)})
        else:
            valid_rows.append(record)
            preview_rows.append({**record, "import_status": "Valid", "reasons": ""})

    token = secrets.token_urlsafe(16)
    error_report_name = f"import_errors_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{token[:6]}.csv"
    error_report_path = Path(current_app.config["EXPORT_FOLDER"]) / error_report_name
    error_report_path.parent.mkdir(parents=True, exist_ok=True)
    if rejected_rows:
        pd.DataFrame(rejected_rows).to_csv(error_report_path, index=False)

    summary = {
        "total_rows": len(df),
        "valid_records": len(valid_rows),
        "invalid_records": len(rejected_rows),
        "invalid_email_records": invalid_email_count,
        "duplicate_records": duplicate_count,
        "missing_data_records": missing_data_count,
        "imported_records": 0,
    }

    _IMPORT_PREVIEWS[token] = {
        "valid_rows": valid_rows,
        "rejected_rows": rejected_rows,
        "error_report_name": error_report_name if rejected_rows else None,
        "summary": summary,
        "created_at": datetime.now().isoformat(),
    }

    return jsonify({
        "preview_token": token,
        "summary": summary,
        "preview_rows": preview_rows[:100],
        "preview_truncated": len(preview_rows) > 100,
        "error_report_available": bool(rejected_rows),
        "error_report_url": f"/api/customers/import/error-report/{error_report_name}" if rejected_rows else None,
    })


@customers_bp.route("/import/commit", methods=["POST"])
@login_required
def import_commit():
    data = request.get_json(silent=True) or {}
    token = (data.get("preview_token") or "").strip()
    preview = _IMPORT_PREVIEWS.pop(token, None)
    if not preview:
        return jsonify({"error": "Import preview session not found or already imported. Please upload the file again."}), 404

    valid_rows = preview["valid_rows"]
    db = get_db()
    imported = 0

    for rec in valid_rows:
        cur = db.execute(
            """
            INSERT INTO customers
                (full_name, email, age, gender, city, interest, subscription_status, activity_status, date_added)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rec["full_name"],
                rec["email"],
                rec["age"],
                rec["gender"],
                rec["city"],
                rec["interest"],
                rec["subscription_status"],
                rec["activity_status"],
                rec["date_added"],
            ),
        )
        cid = cur.lastrowid
        consent_status = rec["consent_status"]
        consent_date = rec["consent_date"] if consent_status == "Granted" else None
        unsub_date = date.today().isoformat() if consent_status == "Revoked" else None
        db.execute(
            """
            INSERT INTO customer_consent (customer_id, consent_status, consent_date, unsubscribe_date, consent_source)
            VALUES (?, ?, ?, ?, 'CSV/Excel Import')
            """,
            (cid, consent_status, consent_date, unsub_date),
        )
        imported += 1

    summary = dict(preview["summary"])
    summary["imported_records"] = imported

    log_audit(
        db,
        current_user_id(),
        "customer_import",
        None,
        "import_commit",
        f"Imported {imported} valid records (rejected: {summary['invalid_records']}, total: {summary['total_rows']}).",
    )
    db.commit()

    return jsonify({
        "message": f"Successfully imported {imported} valid customer record(s).",
        "summary": summary,
        "error_report_url": f"/api/customers/import/error-report/{preview['error_report_name']}" if preview["error_report_name"] else None,
    })


@customers_bp.route("/import/error-report/<path:filename>", methods=["GET"])
@login_required
def download_error_report(filename: str):
    safe_name = os.path.basename(filename)
    file_path = Path(current_app.config["EXPORT_FOLDER"]) / safe_name
    if not file_path.exists():
        return jsonify({"error": "Error report not found."}), 404
    return send_file(file_path, as_attachment=True, download_name=safe_name, mimetype="text/csv")
