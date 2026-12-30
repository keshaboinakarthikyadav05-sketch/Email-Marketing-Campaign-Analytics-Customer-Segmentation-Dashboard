from datetime import date
from flask import Blueprint, jsonify, request

from backend.auth import current_user_id, login_required
from backend.validation import is_customer_eligible
from database import get_db, log_audit

compliance_bp = Blueprint("compliance", __name__, url_prefix="/api/compliance")


@compliance_bp.route("/customers", methods=["GET"])
@login_required
def list_consent_records():
    status_filter = (request.args.get("eligibility") or "").strip().lower()
    search = (request.args.get("search") or "").strip().lower()

    db = get_db()
    rows = db.execute(
        """
        SELECT c.id, c.full_name, c.email, c.city, c.interest,
               c.subscription_status, c.activity_status, c.date_added,
               cc.consent_status, cc.consent_date, cc.unsubscribe_date, cc.consent_source, cc.updated_at AS consent_updated_at
        FROM customers c
        LEFT JOIN customer_consent cc ON cc.customer_id = c.id
        ORDER BY c.id DESC
        """
    ).fetchall()

    records = []
    eligible_count = 0
    ineligible_count = 0
    unsubscribed_count = 0
    pending_consent_count = 0

    for r in rows:
        item = dict(r)
        eligible, reasons = is_customer_eligible(item)
        item["marketing_eligible"] = eligible
        item["eligibility_reasons"] = reasons
        if eligible:
            eligible_count += 1
        else:
            ineligible_count += 1
        if (item.get("subscription_status") or "").strip() == "Unsubscribed":
            unsubscribed_count += 1
        if (item.get("consent_status") or "Pending").strip() == "Pending":
            pending_consent_count += 1

        if search:
            hay = f"{item.get('full_name') or ''} {item.get('email') or ''} {item.get('city') or ''}".lower()
            if search not in hay:
                continue
        if status_filter == "eligible" and not eligible:
            continue
        if status_filter == "ineligible" and eligible:
            continue
        if status_filter == "unsubscribed" and (item.get("subscription_status") or "") != "Unsubscribed":
            continue
        if status_filter == "pending" and (item.get("consent_status") or "Pending") != "Pending":
            continue

        records.append(item)

    return jsonify({
        "summary": {
            "total_customers": len(rows),
            "eligible_count": eligible_count,
            "ineligible_count": ineligible_count,
            "unsubscribed_count": unsubscribed_count,
            "pending_consent_count": pending_consent_count,
        },
        "records": records,
    })


@compliance_bp.route("/customers/<int:customer_id>/consent", methods=["PUT"])
@login_required
def update_consent(customer_id: int):
    data = request.get_json(silent=True) or {}
    consent_status = (data.get("consent_status") or "").strip()
    consent_source = (data.get("consent_source") or "Admin Review").strip()
    today_str = date.today().isoformat()

    if consent_status not in ("Granted", "Revoked", "Pending"):
        return jsonify({"error": "Consent status must be 'Granted', 'Revoked', or 'Pending'."}), 400

    db = get_db()
    customer = db.execute("SELECT id, full_name, email, subscription_status FROM customers WHERE id = ?", (customer_id,)).fetchone()
    if not customer:
        return jsonify({"error": "Customer not found."}), 404

    existing = db.execute("SELECT * FROM customer_consent WHERE customer_id = ?", (customer_id,)).fetchone()
    old_status = existing["consent_status"] if existing else "None"

    if consent_status == "Granted":
        consent_date = data.get("consent_date") or (existing["consent_date"] if existing and existing["consent_date"] else today_str)
        unsubscribe_date = None
        new_sub_status = "Subscribed"
    elif consent_status == "Revoked":
        consent_date = existing["consent_date"] if existing else None
        unsubscribe_date = data.get("unsubscribe_date") or today_str
        new_sub_status = "Unsubscribed"
    else:
        consent_date = None
        unsubscribe_date = None
        new_sub_status = customer["subscription_status"]

    if existing:
        db.execute(
            """
            UPDATE customer_consent
            SET consent_status = ?, consent_date = ?, unsubscribe_date = ?, consent_source = ?, updated_at = datetime('now')
            WHERE customer_id = ?
            """,
            (consent_status, consent_date, unsubscribe_date, consent_source, customer_id),
        )
    else:
        db.execute(
            """
            INSERT INTO customer_consent (customer_id, consent_status, consent_date, unsubscribe_date, consent_source)
            VALUES (?, ?, ?, ?, ?)
            """,
            (customer_id, consent_status, consent_date, unsubscribe_date, consent_source),
        )

    if new_sub_status != customer["subscription_status"]:
        db.execute(
            "UPDATE customers SET subscription_status = ?, updated_at = datetime('now') WHERE id = ?",
            (new_sub_status, customer_id),
        )

    log_audit(
        db,
        current_user_id(),
        "customer_consent",
        customer_id,
        "update_consent",
        f"Consent changed from '{old_status}' to '{consent_status}' (source: {consent_source}); subscription_status='{new_sub_status}'.",
    )
    db.commit()

    return jsonify({"message": f"Consent updated to '{consent_status}' for customer #{customer_id}."})


@compliance_bp.route("/customers/<int:customer_id>/unsubscribe", methods=["POST"])
@login_required
def unsubscribe_customer(customer_id: int):
    db = get_db()
    customer = db.execute("SELECT id, email, subscription_status FROM customers WHERE id = ?", (customer_id,)).fetchone()
    if not customer:
        return jsonify({"error": "Customer not found."}), 404

    today_str = date.today().isoformat()
    db.execute(
        "UPDATE customers SET subscription_status = 'Unsubscribed', updated_at = datetime('now') WHERE id = ?",
        (customer_id,),
    )
    existing = db.execute("SELECT id FROM customer_consent WHERE customer_id = ?", (customer_id,)).fetchone()
    if existing:
        db.execute(
            """
            UPDATE customer_consent
            SET consent_status = 'Revoked', unsubscribe_date = ?, consent_source = 'Unsubscribe Action', updated_at = datetime('now')
            WHERE customer_id = ?
            """,
            (today_str, customer_id),
        )
    else:
        db.execute(
            """
            INSERT INTO customer_consent (customer_id, consent_status, consent_date, unsubscribe_date, consent_source)
            VALUES (?, 'Revoked', NULL, ?, 'Unsubscribe Action')
            """,
            (customer_id, today_str),
        )

    log_audit(
        db,
        current_user_id(),
        "customer_consent",
        customer_id,
        "unsubscribe",
        f"Customer #{customer_id} unsubscribed on {today_str} (previous status: {customer['subscription_status']}).",
    )
    db.commit()
    return jsonify({"message": f"Customer #{customer_id} has been unsubscribed."})


@compliance_bp.route("/audit-logs", methods=["GET"])
@login_required
def list_audit_logs():
    limit = min(int(request.args.get("limit", 100)), 500)
    entity_type = (request.args.get("entity_type") or "").strip()

    db = get_db()
    if entity_type:
        rows = db.execute(
            """
            SELECT a.id, a.entity_type, a.entity_id, a.action, a.details, a.created_at,
                   u.username
            FROM audit_logs a
            LEFT JOIN users u ON u.id = a.user_id
            WHERE a.entity_type = ?
            ORDER BY a.id DESC
            LIMIT ?
            """,
            (entity_type, limit),
        ).fetchall()
    else:
        rows = db.execute(
            """
            SELECT a.id, a.entity_type, a.entity_id, a.action, a.details, a.created_at,
                   u.username
            FROM audit_logs a
            LEFT JOIN users u ON u.id = a.user_id
            ORDER BY a.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    return jsonify({"logs": [dict(r) for r in rows]})
