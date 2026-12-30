import io
import json
from datetime import datetime

import pandas as pd
from flask import Blueprint, jsonify, request, send_file

from backend.analytics import compute_campaign_rates, safe_rate
from backend.auth import login_required
from backend.segmentation import conditions_to_text, evaluate_segment
from backend.validation import is_customer_eligible, run_customer_validation
from database import get_db

reports_bp = Blueprint("reports", __name__, url_prefix="/api/reports")


def _build_file(title: str, metadata_rows: list[tuple[str, str]], df: pd.DataFrame, fmt: str, slug: str):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    gen_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    meta = [("Report Title", title), ("Generated At", gen_date)] + metadata_rows

    if fmt == "xlsx":
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            meta_df = pd.DataFrame(meta, columns=["Metric / Property", "Value"])
            meta_df.to_excel(writer, index=False, sheet_name="Summary")
            df.to_excel(writer, index=False, sheet_name="Data")
        buf.seek(0)
        return send_file(
            buf,
            as_attachment=True,
            download_name=f"{slug}_{timestamp}.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    # CSV with clean comment-header metadata followed by CSV table
    buf = io.BytesIO()
    lines = [f"# {k}: {v}" for k, v in meta]
    header_block = "\n".join(lines) + "\n\n"
    buf.write(header_block.encode("utf-8"))
    buf.write(df.to_csv(index=False).encode("utf-8"))
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name=f"{slug}_{timestamp}.csv",
        mimetype="text/csv",
    )


@reports_bp.route("/catalog", methods=["GET"])
@login_required
def report_catalog():
    db = get_db()
    dq = run_customer_validation(db)["summary"]
    seg_count = db.execute("SELECT COUNT(*) FROM segments").fetchone()[0]
    camp_count = db.execute("SELECT COUNT(*) FROM campaigns").fetchone()[0]
    sub_count = db.execute("SELECT COUNT(*) FROM customers WHERE subscription_status = 'Subscribed'").fetchone()[0]

    return jsonify({
        "reports": [
            {
                "key": "customers",
                "title": "Customer Database Report",
                "description": "Full customer roster with demographics, city, interest, subscription status, and marketing eligibility.",
                "record_count": dq["total_customers"],
                "formats": ["csv", "xlsx"],
            },
            {
                "key": "validation",
                "title": "Customer Data Validation Report",
                "description": "All detected data-quality issues across 7 validation rules with severity and suggested corrections.",
                "record_count": dq["total_issues"],
                "formats": ["csv", "xlsx"],
            },
            {
                "key": "segmentation",
                "title": "Audience Segmentation Report",
                "description": "Summary of all predefined and custom segments with condition logic, total matches, and eligible audience counts.",
                "record_count": seg_count,
                "formats": ["csv", "xlsx"],
            },
            {
                "key": "campaigns",
                "title": "Campaign Performance Report (Simulated Data)",
                "description": "Simulated campaign metrics with dynamically calculated Delivery, Bounce, Open, Click-Through, and Conversion rates.",
                "record_count": camp_count,
                "formats": ["csv", "xlsx"],
            },
            {
                "key": "privacy",
                "title": "Privacy and Subscription Report",
                "description": "Consent status, consent/unsubscribe dates, marketing eligibility, and exclusion reasons for every customer.",
                "record_count": sub_count,
                "formats": ["csv", "xlsx"],
            },
        ]
    })


@reports_bp.route("/download/<string:report_key>", methods=["GET"])
@login_required
def download_report(report_key: str):
    fmt = (request.args.get("format") or "csv").strip().lower()
    if fmt not in ("csv", "xlsx"):
        return jsonify({"error": "Format must be 'csv' or 'xlsx'."}), 400

    db = get_db()

    if report_key == "customers":
        rows = db.execute(
            """
            SELECT c.id, c.full_name, c.email, c.age, c.gender, c.city, c.interest,
                   c.subscription_status, c.activity_status, c.date_added,
                   cc.consent_status, cc.consent_date, cc.unsubscribe_date
            FROM customers c
            LEFT JOIN customer_consent cc ON cc.customer_id = c.id
            ORDER BY c.id ASC
            """
        ).fetchall()
        data = []
        eligible_total = 0
        for r in rows:
            item = dict(r)
            elig, _ = is_customer_eligible(item)
            if elig:
                eligible_total += 1
            data.append({
                "Customer ID": item["id"],
                "Full Name": item["full_name"],
                "Email": item["email"],
                "Age": item["age"],
                "Gender": item["gender"],
                "City": item["city"],
                "Interest": item["interest"],
                "Subscription Status": item["subscription_status"],
                "Activity Status": item["activity_status"],
                "Consent Status": item["consent_status"],
                "Marketing Eligible": "Yes" if elig else "No",
                "Date Added": item["date_added"],
            })
        df = pd.DataFrame(data)
        return _build_file(
            "Customer Database Report",
            [("Total Customers", str(len(data))), ("Marketing Eligible", str(eligible_total))],
            df,
            fmt,
            "customer_database_report",
        )

    if report_key == "validation":
        res = run_customer_validation(db)
        s = res["summary"]
        df = pd.DataFrame(res["issues"])
        if df.empty:
            df = pd.DataFrame(columns=[
                "customer_id", "customer_name", "email", "issue_type",
                "validation_issue", "severity", "suggested_correction",
            ])
        return _build_file(
            "Customer Data Validation Report",
            [
                ("Total Customers Checked", str(s["total_customers"])),
                ("Clean Customers", str(s["clean_customers"])),
                ("Data Quality Score (%)", f"{s['quality_score']:.2f}%"),
                ("Total Issues Found", str(s["total_issues"])),
                ("Invalid Emails", str(s["invalid_emails"])),
                ("Duplicate Records", str(s["duplicate_records"])),
            ],
            df,
            fmt,
            "customer_validation_report",
        )

    if report_key == "segmentation":
        seg_rows = db.execute("SELECT * FROM segments ORDER BY is_predefined DESC, name ASC").fetchall()
        data = []
        for r in seg_rows:
            conditions = json.loads(r["conditions_json"])
            ev = evaluate_segment(db, conditions, eligible_only=False)
            data.append({
                "Segment ID": r["id"],
                "Segment Name": r["name"],
                "Type": "Predefined" if r["is_predefined"] else "Custom",
                "Conditions": conditions_to_text(conditions),
                "Total Matched": ev["total_matched"],
                "Eligible Audience": ev["eligible_count"],
                "Ineligible Excluded": ev["ineligible_count"],
            })
        df = pd.DataFrame(data)
        return _build_file(
            "Audience Segmentation Report",
            [("Total Segments", str(len(data)))],
            df,
            fmt,
            "audience_segmentation_report",
        )

    if report_key == "campaigns":
        rows = db.execute(
            """
            SELECT c.id, c.name, c.status, c.target_audience, c.total_recipients,
                   COALESCE(m.sent, 0) AS sent, COALESCE(m.delivered, 0) AS delivered,
                   COALESCE(m.bounced, 0) AS bounced, COALESCE(m.opened, 0) AS opened,
                   COALESCE(m.clicked, 0) AS clicked, COALESCE(m.conversions, 0) AS conversions,
                   COALESCE(m.metric_date, substr(c.created_at, 1, 10)) AS metric_date
            FROM campaigns c
            LEFT JOIN campaign_metrics m ON m.campaign_id = c.id
            ORDER BY c.id ASC
            """
        ).fetchall()
        computed = [compute_campaign_rates(dict(r)) for r in rows]
        data = [
            {
                "Campaign ID": c["id"],
                "Campaign Name": c["name"],
                "Status": c["status"],
                "Target Audience": c["target_audience"],
                "Metric Date": c["metric_date"],
                "Data Source": "Simulated Sample Data",
                "Sent": c["sent"],
                "Delivered": c["delivered"],
                "Bounced": c["bounced"],
                "Opened": c["opened"],
                "Clicked": c["clicked"],
                "Conversions": c["conversions"],
                "Delivery Rate (%)": f"{c['delivery_rate']:.2f}",
                "Bounce Rate (%)": f"{c['bounce_rate']:.2f}",
                "Open Rate (%)": f"{c['open_rate']:.2f}",
                "CTR (%)": f"{c['click_through_rate']:.2f}",
                "Conversion Rate (%)": f"{c['conversion_rate']:.2f}",
            }
            for c in computed
        ]
        tot_sent = sum(c["sent"] for c in computed)
        tot_del = sum(c["delivered"] for c in computed)
        tot_op = sum(c["opened"] for c in computed)
        tot_clk = sum(c["clicked"] for c in computed)
        df = pd.DataFrame(data)
        return _build_file(
            "Campaign Performance Report (Simulated Data)",
            [
                ("Data Notice", "All delivery/engagement figures are simulated sample data."),
                ("Total Campaigns", str(len(computed))),
                ("Total Sent", str(tot_sent)),
                ("Overall Delivery Rate", f"{safe_rate(tot_del, tot_sent):.2f}%"),
                ("Overall Open Rate", f"{safe_rate(tot_op, tot_del):.2f}%"),
                ("Overall CTR", f"{safe_rate(tot_clk, tot_del):.2f}%"),
            ],
            df,
            fmt,
            "campaign_performance_report",
        )

    if report_key == "privacy":
        rows = db.execute(
            """
            SELECT c.id, c.full_name, c.email, c.subscription_status,
                   cc.consent_status, cc.consent_date, cc.unsubscribe_date, cc.consent_source
            FROM customers c
            LEFT JOIN customer_consent cc ON cc.customer_id = c.id
            ORDER BY c.id ASC
            """
        ).fetchall()
        data = []
        eligible_n = 0
        for r in rows:
            item = dict(r)
            elig, reasons = is_customer_eligible(item)
            if elig:
                eligible_n += 1
            data.append({
                "Customer ID": item["id"],
                "Full Name": item["full_name"],
                "Email": item["email"],
                "Subscription Status": item["subscription_status"],
                "Consent Status": item["consent_status"],
                "Consent Date": item["consent_date"] or "",
                "Unsubscribe Date": item["unsubscribe_date"] or "",
                "Consent Source": item["consent_source"] or "",
                "Marketing Eligible": "Yes" if elig else "No",
                "Exclusion Reasons": "; ".join(reasons),
            })
        df = pd.DataFrame(data)
        return _build_file(
            "Privacy and Subscription Report",
            [
                ("Total Records", str(len(data))),
                ("Eligible for Marketing", str(eligible_n)),
                ("Ineligible / Excluded", str(len(data) - eligible_n)),
                ("Disclaimer", "Tool supports consent tracking; not a legal compliance certification."),
            ],
            df,
            fmt,
            "privacy_subscription_report",
        )

    return jsonify({"error": f"Unknown report type '{report_key}'."}), 404
