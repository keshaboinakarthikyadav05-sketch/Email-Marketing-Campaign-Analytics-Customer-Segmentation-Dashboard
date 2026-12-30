import json
from datetime import date

from flask import Blueprint, jsonify, request

from backend.auth import current_user_id, login_required
from backend.segmentation import evaluate_segment
from database import get_db, log_audit

campaigns_bp = Blueprint("campaigns", __name__, url_prefix="/api/campaigns")

VALID_STATUSES = {"Draft", "Scheduled", "Completed", "Cancelled"}


def validate_campaign_metrics(sent: int, delivered: int, bounced: int, opened: int, clicked: int, conversions: int) -> list[str]:
    errors = []
    vals = {"sent": sent, "delivered": delivered, "bounced": bounced, "opened": opened, "clicked": clicked, "conversions": conversions}
    for k, v in vals.items():
        if not isinstance(v, int) or v < 0:
            errors.append(f"{k.title()} must be a non-negative integer.")
    if errors:
        return errors

    if delivered + bounced > sent:
        errors.append("Delivered + Bounced must not exceed Sent.")
    if opened > delivered:
        errors.append("Opened must not exceed Delivered.")
    if clicked > delivered:
        errors.append("Clicked must not exceed Delivered.")
    if conversions > clicked:
        errors.append("Conversions must not exceed Clicked.")
    return errors


@campaigns_bp.route("", methods=["GET"])
@login_required
def list_campaigns():
    status_filter = (request.args.get("status") or "").strip()
    db = get_db()

    if status_filter:
        rows = db.execute(
            """
            SELECT c.*, s.name AS segment_name,
                   COALESCE(m.sent, 0) AS sent, COALESCE(m.delivered, 0) AS delivered,
                   COALESCE(m.bounced, 0) AS bounced, COALESCE(m.opened, 0) AS opened,
                   COALESCE(m.clicked, 0) AS clicked, COALESCE(m.conversions, 0) AS conversions,
                   m.metric_date
            FROM campaigns c
            LEFT JOIN segments s ON s.id = c.segment_id
            LEFT JOIN campaign_metrics m ON m.campaign_id = c.id
            WHERE lower(c.status) = lower(?)
            ORDER BY c.id DESC
            """,
            (status_filter,),
        ).fetchall()
    else:
        rows = db.execute(
            """
            SELECT c.*, s.name AS segment_name,
                   COALESCE(m.sent, 0) AS sent, COALESCE(m.delivered, 0) AS delivered,
                   COALESCE(m.bounced, 0) AS bounced, COALESCE(m.opened, 0) AS opened,
                   COALESCE(m.clicked, 0) AS clicked, COALESCE(m.conversions, 0) AS conversions,
                   m.metric_date
            FROM campaigns c
            LEFT JOIN segments s ON s.id = c.segment_id
            LEFT JOIN campaign_metrics m ON m.campaign_id = c.id
            ORDER BY c.id DESC
            """
        ).fetchall()

    return jsonify({"campaigns": [dict(r) for r in rows]})


@campaigns_bp.route("/<int:campaign_id>", methods=["GET"])
@login_required
def get_campaign(campaign_id: int):
    db = get_db()
    row = db.execute(
        """
        SELECT c.*, s.name AS segment_name, s.conditions_json,
               COALESCE(m.sent, 0) AS sent, COALESCE(m.delivered, 0) AS delivered,
               COALESCE(m.bounced, 0) AS bounced, COALESCE(m.opened, 0) AS opened,
               COALESCE(m.clicked, 0) AS clicked, COALESCE(m.conversions, 0) AS conversions,
               m.metric_date
        FROM campaigns c
        LEFT JOIN segments s ON s.id = c.segment_id
        LEFT JOIN campaign_metrics m ON m.campaign_id = c.id
        WHERE c.id = ?
        """,
        (campaign_id,),
    ).fetchone()
    if not row:
        return jsonify({"error": "Campaign not found."}), 404

    item = dict(row)
    if item.get("conditions_json"):
        eval_res = evaluate_segment(db, json.loads(item["conditions_json"]), eligible_only=False)
        item["segment_total_matched"] = eval_res["total_matched"]
        item["segment_eligible_count"] = eval_res["eligible_count"]
        item["segment_ineligible_count"] = eval_res["ineligible_count"]
    return jsonify(item)


@campaigns_bp.route("", methods=["POST"])
@login_required
def create_campaign():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    description = (data.get("description") or "").strip()
    segment_id = data.get("segment_id")
    status = (data.get("status") or "Draft").strip()
    metric_date = (data.get("metric_date") or date.today().isoformat()).strip()

    if not name:
        return jsonify({"error": "Campaign name is required."}), 400
    if status not in VALID_STATUSES:
        return jsonify({"error": "Invalid campaign status. Use Draft, Scheduled, Completed, or Cancelled."}), 400

    db = get_db()
    target_audience = (data.get("target_audience") or "All Eligible Customers").strip()
    eligible_count = 0
    ineligible_count = 0
    warning = None

    if segment_id:
        seg = db.execute("SELECT * FROM segments WHERE id = ?", (segment_id,)).fetchone()
        if not seg:
            return jsonify({"error": "Selected segment does not exist."}), 400
        target_audience = seg["name"]
        eval_res = evaluate_segment(db, json.loads(seg["conditions_json"]), eligible_only=False)
        eligible_count = eval_res["eligible_count"]
        ineligible_count = eval_res["ineligible_count"]
        if ineligible_count > 0:
            warning = (
                f"{ineligible_count} customer(s) in '{seg['name']}' are ineligible (unsubscribed, missing consent, "
                f"or invalid email) and have been automatically excluded from the recipient count."
            )
    else:
        eval_res = evaluate_segment(db, {"logic": "AND", "rules": []}, eligible_only=False)
        eligible_count = eval_res["eligible_count"]
        ineligible_count = eval_res["ineligible_count"]

    total_recipients = eligible_count

    # Simulated metrics if provided
    sent = int(data.get("sent", 0))
    delivered = int(data.get("delivered", 0))
    bounced = int(data.get("bounced", 0))
    opened = int(data.get("opened", 0))
    clicked = int(data.get("clicked", 0))
    conversions = int(data.get("conversions", 0))

    metric_errors = validate_campaign_metrics(sent, delivered, bounced, opened, clicked, conversions)
    if metric_errors:
        return jsonify({"error": " ".join(metric_errors), "errors": metric_errors}), 400

    cur = db.execute(
        """
        INSERT INTO campaigns
            (name, description, segment_id, target_audience, status, total_recipients, is_simulated, created_by)
        VALUES (?, ?, ?, ?, ?, ?, 1, ?)
        """,
        (name, description, segment_id or None, target_audience, status, total_recipients, current_user_id()),
    )
    camp_id = cur.lastrowid

    db.execute(
        """
        INSERT INTO campaign_metrics
            (campaign_id, sent, delivered, bounced, opened, clicked, conversions, is_simulated, metric_date)
        VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
        """,
        (camp_id, sent, delivered, bounced, opened, clicked, conversions, metric_date),
    )

    log_audit(
        db,
        current_user_id(),
        "campaign",
        camp_id,
        "create",
        f"Created campaign '{name}' (status={status}, target='{target_audience}', eligible_recipients={total_recipients}, simulated=True).",
    )
    db.commit()

    return jsonify({
        "message": "Campaign created successfully. Note: Real email delivery is disabled; metrics are simulated.",
        "id": camp_id,
        "eligible_recipients": total_recipients,
        "ineligible_excluded": ineligible_count,
        "warning": warning,
    }), 201


@campaigns_bp.route("/<int:campaign_id>", methods=["PUT"])
@login_required
def update_campaign(campaign_id: int):
    db = get_db()
    existing = db.execute("SELECT * FROM campaigns WHERE id = ?", (campaign_id,)).fetchone()
    if not existing:
        return jsonify({"error": "Campaign not found."}), 404

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or existing["name"]).strip()
    description = (data.get("description") if "description" in data else existing["description"]).strip()
    status = (data.get("status") or existing["status"]).strip()
    segment_id = data.get("segment_id", existing["segment_id"])

    if not name:
        return jsonify({"error": "Campaign name is required."}), 400
    if status not in VALID_STATUSES:
        return jsonify({"error": "Invalid campaign status."}), 400

    # Enforce draft-only editing for core fields if desired, while allowing status/metrics updates
    target_audience = existing["target_audience"]
    total_recipients = existing["total_recipients"]
    warning = None
    if segment_id != existing["segment_id"] and existing["status"] == "Draft":
        if segment_id:
            seg = db.execute("SELECT * FROM segments WHERE id = ?", (segment_id,)).fetchone()
            if not seg:
                return jsonify({"error": "Selected segment does not exist."}), 400
            target_audience = seg["name"]
            eval_res = evaluate_segment(db, json.loads(seg["conditions_json"]), eligible_only=False)
            total_recipients = eval_res["eligible_count"]
            if eval_res["ineligible_count"] > 0:
                warning = f"{eval_res['ineligible_count']} ineligible customer(s) excluded from recipient count."

    db.execute(
        """
        UPDATE campaigns
        SET name = ?, description = ?, segment_id = ?, target_audience = ?,
            status = ?, total_recipients = ?, updated_at = datetime('now')
        WHERE id = ?
        """,
        (name, description, segment_id or None, target_audience, status, total_recipients, campaign_id),
    )

    if any(k in data for k in ("sent", "delivered", "bounced", "opened", "clicked", "conversions")):
        m = db.execute("SELECT * FROM campaign_metrics WHERE campaign_id = ?", (campaign_id,)).fetchone()
        sent = int(data.get("sent", m["sent"] if m else 0))
        delivered = int(data.get("delivered", m["delivered"] if m else 0))
        bounced = int(data.get("bounced", m["bounced"] if m else 0))
        opened = int(data.get("opened", m["opened"] if m else 0))
        clicked = int(data.get("clicked", m["clicked"] if m else 0))
        conversions = int(data.get("conversions", m["conversions"] if m else 0))
        metric_date = (data.get("metric_date") or (m["metric_date"] if m else date.today().isoformat())).strip()

        metric_errors = validate_campaign_metrics(sent, delivered, bounced, opened, clicked, conversions)
        if metric_errors:
            return jsonify({"error": " ".join(metric_errors), "errors": metric_errors}), 400

        if m:
            db.execute(
                """
                UPDATE campaign_metrics
                SET sent=?, delivered=?, bounced=?, opened=?, clicked=?, conversions=?, metric_date=?, updated_at=datetime('now')
                WHERE campaign_id=?
                """,
                (sent, delivered, bounced, opened, clicked, conversions, metric_date, campaign_id),
            )
        else:
            db.execute(
                """
                INSERT INTO campaign_metrics (campaign_id, sent, delivered, bounced, opened, clicked, conversions, is_simulated, metric_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (campaign_id, sent, delivered, bounced, opened, clicked, conversions, metric_date),
            )

    log_audit(db, current_user_id(), "campaign", campaign_id, "update", f"Updated campaign '{name}' (status={status}).")
    db.commit()
    return jsonify({"message": "Campaign updated successfully.", "warning": warning})


@campaigns_bp.route("/<int:campaign_id>", methods=["DELETE"])
@login_required
def delete_campaign(campaign_id: int):
    db = get_db()
    existing = db.execute("SELECT id, name, status FROM campaigns WHERE id = ?", (campaign_id,)).fetchone()
    if not existing:
        return jsonify({"error": "Campaign not found."}), 404
    if existing["status"] != "Draft":
        return jsonify({"error": "Only Draft campaigns can be deleted. Cancel or archive other campaigns instead."}), 400

    db.execute("DELETE FROM campaigns WHERE id = ?", (campaign_id,))
    log_audit(db, current_user_id(), "campaign", campaign_id, "delete", f"Deleted draft campaign '{existing['name']}'.")
    db.commit()
    return jsonify({"message": "Draft campaign deleted successfully."})
