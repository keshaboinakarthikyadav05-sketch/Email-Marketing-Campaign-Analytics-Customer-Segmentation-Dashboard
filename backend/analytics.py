from collections import defaultdict

from flask import Blueprint, jsonify, request

from backend.auth import login_required
from backend.validation import run_customer_validation
from database import get_db

analytics_bp = Blueprint("analytics", __name__, url_prefix="/api/analytics")


def safe_rate(numerator: int, denominator: int) -> float:
    if not denominator or denominator <= 0:
        return 0.0
    return round((numerator / denominator) * 100.0, 2)


def compute_campaign_rates(row: dict) -> dict:
    sent = int(row.get("sent") or 0)
    delivered = int(row.get("delivered") or 0)
    bounced = int(row.get("bounced") or 0)
    opened = int(row.get("opened") or 0)
    clicked = int(row.get("clicked") or 0)
    conversions = int(row.get("conversions") or 0)

    return {
        **row,
        "sent": sent,
        "delivered": delivered,
        "bounced": bounced,
        "opened": opened,
        "clicked": clicked,
        "conversions": conversions,
        "delivery_rate": safe_rate(delivered, sent),
        "bounce_rate": safe_rate(bounced, sent),
        "open_rate": safe_rate(opened, delivered),
        "click_through_rate": safe_rate(clicked, delivered),
        "conversion_rate": safe_rate(conversions, clicked),
        "is_simulated": True,
    }


@analytics_bp.route("/dashboard", methods=["GET"])
@login_required
def dashboard_overview():
    db = get_db()
    dq = run_customer_validation(db)["summary"]

    active_subscribers = db.execute(
        "SELECT COUNT(*) FROM customers WHERE subscription_status = 'Subscribed'"
    ).fetchone()[0]
    unsubscribed_count = db.execute(
        "SELECT COUNT(*) FROM customers WHERE subscription_status = 'Unsubscribed'"
    ).fetchone()[0]
    other_sub_status = dq["total_customers"] - active_subscribers - unsubscribed_count
    total_campaigns = db.execute("SELECT COUNT(*) FROM campaigns").fetchone()[0]

    # Distributions
    city_rows = db.execute(
        """
        SELECT COALESCE(NULLIF(trim(city), ''), 'Unknown') AS label, COUNT(*) AS count
        FROM customers
        GROUP BY label
        ORDER BY count DESC
        """
    ).fetchall()

    interest_rows = db.execute(
        """
        SELECT COALESCE(NULLIF(trim(interest), ''), 'Unknown') AS label, COUNT(*) AS count
        FROM customers
        GROUP BY label
        ORDER BY count DESC
        """
    ).fetchall()

    # Campaign metrics from DB
    camp_rows = db.execute(
        """
        SELECT c.id, c.name, c.status, c.target_audience,
               COALESCE(m.sent, 0) AS sent, COALESCE(m.delivered, 0) AS delivered,
               COALESCE(m.bounced, 0) AS bounced, COALESCE(m.opened, 0) AS opened,
               COALESCE(m.clicked, 0) AS clicked, COALESCE(m.conversions, 0) AS conversions,
               COALESCE(m.metric_date, substr(c.created_at, 1, 10)) AS metric_date
        FROM campaigns c
        LEFT JOIN campaign_metrics m ON m.campaign_id = c.id
        ORDER BY metric_date ASC, c.id ASC
        """
    ).fetchall()

    campaigns = [compute_campaign_rates(dict(r)) for r in camp_rows]

    totals = {
        "sent": sum(c["sent"] for c in campaigns),
        "delivered": sum(c["delivered"] for c in campaigns),
        "bounced": sum(c["bounced"] for c in campaigns),
        "opened": sum(c["opened"] for c in campaigns),
        "clicked": sum(c["clicked"] for c in campaigns),
        "conversions": sum(c["conversions"] for c in campaigns),
    }
    totals["delivery_rate"] = safe_rate(totals["delivered"], totals["sent"])
    totals["bounce_rate"] = safe_rate(totals["bounced"], totals["sent"])
    totals["open_rate"] = safe_rate(totals["opened"], totals["delivered"])
    totals["click_through_rate"] = safe_rate(totals["clicked"], totals["delivered"])
    totals["conversion_rate"] = safe_rate(totals["conversions"], totals["clicked"])

    # Monthly trend
    monthly_map = defaultdict(lambda: {"sent": 0, "delivered": 0, "bounced": 0, "opened": 0, "clicked": 0, "conversions": 0})
    for c in campaigns:
        month = (c["metric_date"] or "")[:7]
        if month and c["sent"] > 0:
            for k in ("sent", "delivered", "bounced", "opened", "clicked", "conversions"):
                monthly_map[month][k] += c[k]

    monthly_trend = []
    for month in sorted(monthly_map.keys()):
        m = monthly_map[month]
        monthly_trend.append({
            "month": month,
            **m,
            "delivery_rate": safe_rate(m["delivered"], m["sent"]),
            "open_rate": safe_rate(m["opened"], m["delivered"]),
            "click_through_rate": safe_rate(m["clicked"], m["delivered"]),
            "bounce_rate": safe_rate(m["bounced"], m["sent"]),
            "conversion_rate": safe_rate(m["conversions"], m["clicked"]),
        })

    return jsonify({
        "is_simulated": True,
        "kpis": {
            "total_customers": dq["total_customers"],
            "valid_emails": dq["valid_emails"],
            "invalid_emails": dq["invalid_emails"],
            "duplicate_records": dq["duplicate_records"],
            "active_subscribers": active_subscribers,
            "total_campaigns": total_campaigns,
            "quality_score": dq["quality_score"],
        },
        "distributions": {
            "by_city": [dict(r) for r in city_rows],
            "by_interest": [dict(r) for r in interest_rows],
            "subscription_split": [
                {"label": "Subscribed", "count": active_subscribers},
                {"label": "Unsubscribed", "count": unsubscribed_count},
                *([{"label": "Other / Invalid", "count": other_sub_status}] if other_sub_status > 0 else []),
            ],
        },
        "delivery_totals": totals,
        "campaigns": campaigns,
        "monthly_trend": monthly_trend,
    })


@analytics_bp.route("/campaigns", methods=["GET"])
@login_required
def campaign_analytics():
    campaign_id = request.args.get("campaign_id", type=int)
    db = get_db()

    rows = db.execute(
        """
        SELECT c.id, c.name, c.description, c.status, c.target_audience, c.total_recipients,
               COALESCE(m.sent, 0) AS sent, COALESCE(m.delivered, 0) AS delivered,
               COALESCE(m.bounced, 0) AS bounced, COALESCE(m.opened, 0) AS opened,
               COALESCE(m.clicked, 0) AS clicked, COALESCE(m.conversions, 0) AS conversions,
               COALESCE(m.metric_date, substr(c.created_at, 1, 10)) AS metric_date
        FROM campaigns c
        LEFT JOIN campaign_metrics m ON m.campaign_id = c.id
        ORDER BY metric_date ASC, c.id ASC
        """
    ).fetchall()

    campaigns = [compute_campaign_rates(dict(r)) for r in rows]

    if campaign_id:
        selected = next((c for c in campaigns if c["id"] == campaign_id), None)
        if not selected:
            return jsonify({"error": "Campaign not found."}), 404
        target_list = [selected]
    else:
        selected = None
        target_list = campaigns

    totals = {
        "sent": sum(c["sent"] for c in target_list),
        "delivered": sum(c["delivered"] for c in target_list),
        "bounced": sum(c["bounced"] for c in target_list),
        "opened": sum(c["opened"] for c in target_list),
        "clicked": sum(c["clicked"] for c in target_list),
        "conversions": sum(c["conversions"] for c in target_list),
    }
    totals["delivery_rate"] = safe_rate(totals["delivered"], totals["sent"])
    totals["bounce_rate"] = safe_rate(totals["bounced"], totals["sent"])
    totals["open_rate"] = safe_rate(totals["opened"], totals["delivered"])
    totals["click_through_rate"] = safe_rate(totals["clicked"], totals["delivered"])
    totals["conversion_rate"] = safe_rate(totals["conversions"], totals["clicked"])

    monthly_map = defaultdict(lambda: {"sent": 0, "delivered": 0, "bounced": 0, "opened": 0, "clicked": 0, "conversions": 0})
    for c in target_list:
        month = (c["metric_date"] or "")[:7]
        if month and c["sent"] > 0:
            for k in ("sent", "delivered", "bounced", "opened", "clicked", "conversions"):
                monthly_map[month][k] += c[k]

    monthly_trend = []
    for month in sorted(monthly_map.keys()):
        m = monthly_map[month]
        monthly_trend.append({
            "month": month,
            **m,
            "delivery_rate": safe_rate(m["delivered"], m["sent"]),
            "open_rate": safe_rate(m["opened"], m["delivered"]),
            "click_through_rate": safe_rate(m["clicked"], m["delivered"]),
            "bounce_rate": safe_rate(m["bounced"], m["sent"]),
            "conversion_rate": safe_rate(m["conversions"], m["clicked"]),
        })

    return jsonify({
        "is_simulated": True,
        "note": "Campaign delivery and engagement metrics are clearly labeled simulated sample data.",
        "selected_campaign": selected,
        "totals": totals,
        "campaigns": campaigns,
        "monthly_trend": monthly_trend,
    })
