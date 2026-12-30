import io
import re
from collections import Counter
from datetime import datetime

import pandas as pd
from flask import Blueprint, jsonify, request, send_file

from backend.auth import login_required
from database import get_db

validation_bp = Blueprint("validation", __name__, url_prefix="/api/validation")

EMAIL_REGEX = re.compile(
    r"^(?!.*\.\.)[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$"
)
VALID_SUBSCRIPTION_STATUSES = {"Subscribed", "Unsubscribed"}


def is_valid_email(email: str | None) -> bool:
    if not email or not isinstance(email, str):
        return False
    cleaned = email.strip()
    if not cleaned or cleaned.startswith(".") or cleaned.endswith("."):
        return False
    return bool(EMAIL_REGEX.match(cleaned))


def is_customer_eligible(row: dict) -> tuple[bool, list[str]]:
    """Return (is_eligible, reasons_list) for marketing email eligibility."""
    reasons = []
    email = (row.get("email") or "").strip() if row.get("email") is not None else ""
    if not email:
        reasons.append("Missing email address")
    elif not is_valid_email(email):
        reasons.append("Invalid email format")

    sub_status = (row.get("subscription_status") or "").strip()
    if sub_status != "Subscribed":
        reasons.append(f"Subscription status is '{sub_status or 'Missing'}'")

    consent_status = (row.get("consent_status") or "Pending").strip()
    consent_date = (row.get("consent_date") or "").strip() if row.get("consent_date") else ""
    unsub_date = (row.get("unsubscribe_date") or "").strip() if row.get("unsubscribe_date") else ""

    if consent_status != "Granted":
        reasons.append(f"Marketing consent is '{consent_status}'")
    if not consent_date:
        reasons.append("Missing consent date")
    if unsub_date:
        reasons.append(f"Unsubscribed on {unsub_date}")

    return (len(reasons) == 0, reasons)


def run_customer_validation(db) -> dict:
    """Evaluate all 7 data quality rules across the customers table without mutating data."""
    rows = db.execute(
        """
        SELECT id, full_name, email, age, gender, city, interest, subscription_status
        FROM customers
        ORDER BY id ASC
        """
    ).fetchall()

    customers = [dict(r) for r in rows]
    total = len(customers)

    # Count non-empty normalized emails for duplicate detection
    email_counts = Counter()
    for c in customers:
        em = (c["email"] or "").strip().lower()
        if em:
            email_counts[em] += 1

    issues = []
    valid_email_count = 0
    invalid_email_count = 0
    missing_email_count = 0
    duplicate_record_ids = set()

    for c in customers:
        cid = c["id"]
        name = (c["full_name"] or "").strip()
        email = (c["email"] or "").strip()
        email_lower = email.lower()
        age = c["age"]
        interest = (c["interest"] or "").strip()
        sub_status = (c["subscription_status"] or "").strip()

        # Rule 3: Missing name
        if not name:
            issues.append({
                "customer_id": cid,
                "customer_name": "(Missing)",
                "email": email or "(Missing)",
                "issue_type": "Missing Name",
                "validation_issue": "Customer full name is empty or missing.",
                "severity": "Medium",
                "suggested_correction": "Edit customer record and provide the full name.",
            })

        # Rule 4 & Rule 1: Missing or invalid email
        if not email:
            missing_email_count += 1
            issues.append({
                "customer_id": cid,
                "customer_name": name or "(Missing)",
                "email": "(Missing)",
                "issue_type": "Missing Email",
                "validation_issue": "Email address is missing.",
                "severity": "High",
                "suggested_correction": "Add a valid email address or exclude from campaigns.",
            })
        elif not is_valid_email(email):
            invalid_email_count += 1
            issues.append({
                "customer_id": cid,
                "customer_name": name or "(Missing)",
                "email": email,
                "issue_type": "Invalid Email Format",
                "validation_issue": f"Email '{email}' does not match a valid email format.",
                "severity": "High",
                "suggested_correction": "Correct the email syntax (e.g., name@domain.com).",
            })
        else:
            valid_email_count += 1

        # Rule 2: Duplicate email
        if email_lower and email_counts[email_lower] > 1:
            duplicate_record_ids.add(cid)
            issues.append({
                "customer_id": cid,
                "customer_name": name or "(Missing)",
                "email": email,
                "issue_type": "Duplicate Email",
                "validation_issue": f"Email '{email}' appears {email_counts[email_lower]} times in the database.",
                "severity": "High",
                "suggested_correction": "Review duplicate records and merge or remove extras.",
            })

        # Rule 5: Missing interest
        if not interest:
            issues.append({
                "customer_id": cid,
                "customer_name": name or "(Missing)",
                "email": email or "(Missing)",
                "issue_type": "Missing Interest",
                "validation_issue": "Customer interest category is missing.",
                "severity": "Low",
                "suggested_correction": "Assign an interest category for accurate segmentation.",
            })

        # Rule 6: Invalid age
        if age is not None:
            try:
                age_val = int(age)
                if age_val < 13 or age_val > 110:
                    issues.append({
                        "customer_id": cid,
                        "customer_name": name or "(Missing)",
                        "email": email or "(Missing)",
                        "issue_type": "Invalid Age",
                        "validation_issue": f"Age value '{age}' is outside the valid range (13-110).",
                        "severity": "Medium",
                        "suggested_correction": "Update age to a valid integer between 13 and 110.",
                    })
            except (ValueError, TypeError):
                issues.append({
                    "customer_id": cid,
                    "customer_name": name or "(Missing)",
                    "email": email or "(Missing)",
                    "issue_type": "Invalid Age",
                    "validation_issue": f"Age value '{age}' is not a valid number.",
                    "severity": "Medium",
                    "suggested_correction": "Replace age with a valid numeric value.",
                })

        # Rule 7: Inconsistent subscription status
        if sub_status not in VALID_SUBSCRIPTION_STATUSES:
            issues.append({
                "customer_id": cid,
                "customer_name": name or "(Missing)",
                "email": email or "(Missing)",
                "issue_type": "Inconsistent Subscription Status",
                "validation_issue": f"Subscription status '{sub_status or '(Empty)'}' must be 'Subscribed' or 'Unsubscribed'.",
                "severity": "High",
                "suggested_correction": "Set status to either 'Subscribed' or 'Unsubscribed' after confirming consent.",
            })

    # Breakdown by issue type
    type_counts = Counter(i["issue_type"] for i in issues)
    severity_counts = Counter(i["severity"] for i in issues)
    affected_customers = len({i["customer_id"] for i in issues})
    clean_customers = max(0, total - affected_customers)
    quality_score = round((clean_customers / total) * 100, 2) if total > 0 else 100.0

    # Extra duplicate records beyond first unique occurrence
    duplicate_extra_count = sum(cnt - 1 for cnt in email_counts.values() if cnt > 1)

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "summary": {
            "total_customers": total,
            "clean_customers": clean_customers,
            "affected_customers": affected_customers,
            "valid_emails": valid_email_count,
            "invalid_emails": invalid_email_count,
            "missing_emails": missing_email_count,
            "duplicate_records": duplicate_extra_count,
            "duplicate_rows_total": len(duplicate_record_ids),
            "total_issues": len(issues),
            "quality_score": quality_score,
            "by_issue_type": dict(type_counts),
            "by_severity": dict(severity_counts),
        },
        "issues": issues,
    }


@validation_bp.route("/run", methods=["GET", "POST"])
@login_required
def run_validation():
    issue_type = (request.args.get("issue_type") or "").strip()
    severity = (request.args.get("severity") or "").strip()

    db = get_db()
    result = run_customer_validation(db)
    issues = result["issues"]

    if issue_type:
        issues = [i for i in issues if i["issue_type"].lower() == issue_type.lower()]
    if severity:
        issues = [i for i in issues if i["severity"].lower() == severity.lower()]

    result["issues"] = issues
    result["filtered_count"] = len(issues)
    return jsonify(result)


@validation_bp.route("/export", methods=["GET"])
@login_required
def export_validation():
    fmt = (request.args.get("format") or "csv").lower()
    db = get_db()
    result = run_customer_validation(db)
    df = pd.DataFrame(result["issues"])

    if df.empty:
        df = pd.DataFrame(columns=[
            "customer_id", "customer_name", "email", "issue_type",
            "validation_issue", "severity", "suggested_correction",
        ])

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if fmt == "xlsx":
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Validation Issues")
        buf.seek(0)
        return send_file(
            buf,
            as_attachment=True,
            download_name=f"data_validation_report_{timestamp}.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    buf = io.BytesIO()
    buf.write(df.to_csv(index=False).encode("utf-8"))
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name=f"data_validation_report_{timestamp}.csv",
        mimetype="text/csv",
    )
