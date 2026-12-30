import io
import json
from datetime import datetime

import pandas as pd
from flask import Blueprint, jsonify, request, send_file

from backend.auth import current_user_id, login_required
from backend.validation import is_customer_eligible
from database import get_db, log_audit

segmentation_bp = Blueprint("segmentation", __name__, url_prefix="/api/segments")

AGE_GROUPS = {
    "18-24": (18, 24),
    "25-34": (25, 34),
    "35-44": (35, 44),
    "45-54": (45, 54),
    "55+": (55, 110),
}


def _match_rule(customer: dict, rule: dict) -> bool:
    field = (rule.get("field") or "").strip().lower()
    operator = (rule.get("operator") or "equals").strip().lower()
    value = rule.get("value")

    if value is None or str(value).strip() == "":
        return True

    target = str(value).strip().lower()

    if field == "age_group":
        age = customer.get("age")
        if age is None:
            return False
        bounds = AGE_GROUPS.get(str(value).strip())
        if not bounds:
            return False
        return bounds[0] <= int(age) <= bounds[1]

    if field == "age_min":
        age = customer.get("age")
        return age is not None and int(age) >= int(value)

    if field == "age_max":
        age = customer.get("age")
        return age is not None and int(age) <= int(value)

    actual = str(customer.get(field) or "").strip().lower()
    if operator == "equals":
        return actual == target
    if operator == "not_equals":
        return actual != target
    if operator == "contains":
        return target in actual
    return actual == target


def evaluate_segment(db, conditions: dict, eligible_only: bool = False) -> dict:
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

    logic = (conditions.get("logic") or "AND").upper()
    rules = conditions.get("rules") or []

    matched = []
    eligible_members = []
    ineligible_members = []

    for r in rows:
        item = dict(r)
        if not rules:
            is_match = True
        elif logic == "OR":
            is_match = any(_match_rule(item, rule) for rule in rules)
        else:
            is_match = all(_match_rule(item, rule) for rule in rules)

        if not is_match:
            continue

        eligible, reasons = is_customer_eligible(item)
        item["marketing_eligible"] = eligible
        item["eligibility_reasons"] = reasons

        if eligible:
            eligible_members.append(item)
        else:
            ineligible_members.append(item)

        if eligible_only and not eligible:
            continue
        matched.append(item)

    return {
        "total_matched": len(eligible_members) + len(ineligible_members),
        "eligible_count": len(eligible_members),
        "ineligible_count": len(ineligible_members),
        "members": matched,
    }


def conditions_to_text(conditions: dict) -> str:
    logic = (conditions.get("logic") or "AND").upper()
    rules = conditions.get("rules") or []
    if not rules:
        return "All Customers"
    parts = []
    for r in rules:
        field = (r.get("field") or "").replace("_", " ").title()
        op = (r.get("operator") or "equals").replace("_", " ")
        val = r.get("value", "")
        symbol = "=" if op == "equals" else ("!=" if op == "not equals" else op)
        parts.append(f"{field} {symbol} {val}")
    return f" {logic} ".join(parts)


@segmentation_bp.route("", methods=["GET"])
@login_required
def list_segments():
    db = get_db()
    rows = db.execute("SELECT * FROM segments ORDER BY is_predefined DESC, name ASC").fetchall()

    segments = []
    for r in rows:
        seg = dict(r)
        try:
            conditions = json.loads(seg["conditions_json"])
        except (ValueError, TypeError):
            conditions = {"logic": "AND", "rules": []}
        eval_res = evaluate_segment(db, conditions, eligible_only=False)
        seg["conditions"] = conditions
        seg["conditions_text"] = conditions_to_text(conditions)
        seg["total_matched"] = eval_res["total_matched"]
        seg["eligible_count"] = eval_res["eligible_count"]
        seg["ineligible_count"] = eval_res["ineligible_count"]
        segments.append(seg)

    return jsonify({"segments": segments})


@segmentation_bp.route("/preview", methods=["POST"])
@login_required
def preview_segment():
    data = request.get_json(silent=True) or {}
    conditions = data.get("conditions") or {"logic": "AND", "rules": []}
    eligible_only = bool(data.get("eligible_only", False))

    db = get_db()
    eval_res = evaluate_segment(db, conditions, eligible_only=eligible_only)
    eval_res["conditions_text"] = conditions_to_text(conditions)
    return jsonify(eval_res)


@segmentation_bp.route("/<int:segment_id>", methods=["GET"])
@login_required
def get_segment(segment_id: int):
    eligible_only = request.args.get("eligible_only", "false").lower() == "true"
    db = get_db()
    row = db.execute("SELECT * FROM segments WHERE id = ?", (segment_id,)).fetchone()
    if not row:
        return jsonify({"error": "Segment not found."}), 404

    seg = dict(row)
    conditions = json.loads(seg["conditions_json"])
    eval_res = evaluate_segment(db, conditions, eligible_only=eligible_only)
    seg["conditions"] = conditions
    seg["conditions_text"] = conditions_to_text(conditions)
    seg.update(eval_res)
    return jsonify(seg)


@segmentation_bp.route("", methods=["POST"])
@login_required
def create_segment():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    description = (data.get("description") or "").strip()
    conditions = data.get("conditions") or {"logic": "AND", "rules": []}

    if not name:
        return jsonify({"error": "Segment name is required."}), 400
    if not conditions.get("rules"):
        return jsonify({"error": "At least one filter condition is required."}), 400

    db = get_db()
    exists = db.execute("SELECT id FROM segments WHERE lower(name) = lower(?)", (name,)).fetchone()
    if exists:
        return jsonify({"error": f"A segment named '{name}' already exists."}), 409

    cur = db.execute(
        """
        INSERT INTO segments (name, description, conditions_json, is_predefined, created_by)
        VALUES (?, ?, ?, 0, ?)
        """,
        (name, description, json.dumps(conditions), current_user_id()),
    )
    seg_id = cur.lastrowid
    log_audit(db, current_user_id(), "segment", seg_id, "create", f"Created custom segment '{name}'.")
    db.commit()
    return jsonify({"message": "Segment created successfully.", "id": seg_id}), 201


@segmentation_bp.route("/<int:segment_id>", methods=["PUT"])
@login_required
def update_segment(segment_id: int):
    db = get_db()
    row = db.execute("SELECT * FROM segments WHERE id = ?", (segment_id,)).fetchone()
    if not row:
        return jsonify({"error": "Segment not found."}), 404
    if row["is_predefined"]:
        return jsonify({"error": "Predefined segments cannot be edited."}), 400

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or row["name"]).strip()
    description = (data.get("description") if "description" in data else row["description"]).strip()
    conditions = data.get("conditions") or json.loads(row["conditions_json"])

    if not name:
        return jsonify({"error": "Segment name is required."}), 400
    if not conditions.get("rules"):
        return jsonify({"error": "At least one filter condition is required."}), 400

    dup = db.execute("SELECT id FROM segments WHERE lower(name) = lower(?) AND id != ?", (name, segment_id)).fetchone()
    if dup:
        return jsonify({"error": f"Another segment named '{name}' already exists."}), 409

    db.execute(
        """
        UPDATE segments
        SET name = ?, description = ?, conditions_json = ?, updated_at = datetime('now')
        WHERE id = ?
        """,
        (name, description, json.dumps(conditions), segment_id),
    )
    log_audit(db, current_user_id(), "segment", segment_id, "update", f"Updated custom segment '{name}'.")
    db.commit()
    return jsonify({"message": "Segment updated successfully."})


@segmentation_bp.route("/<int:segment_id>", methods=["DELETE"])
@login_required
def delete_segment(segment_id: int):
    db = get_db()
    row = db.execute("SELECT * FROM segments WHERE id = ?", (segment_id,)).fetchone()
    if not row:
        return jsonify({"error": "Segment not found."}), 404
    if row["is_predefined"]:
        return jsonify({"error": "Predefined segments cannot be deleted."}), 400

    db.execute("DELETE FROM segments WHERE id = ?", (segment_id,))
    log_audit(db, current_user_id(), "segment", segment_id, "delete", f"Deleted custom segment '{row['name']}'.")
    db.commit()
    return jsonify({"message": "Segment deleted successfully."})


@segmentation_bp.route("/<int:segment_id>/export", methods=["GET"])
@login_required
def export_segment(segment_id: int):
    eligible_only = request.args.get("eligible_only", "true").lower() == "true"
    db = get_db()
    row = db.execute("SELECT * FROM segments WHERE id = ?", (segment_id,)).fetchone()
    if not row:
        return jsonify({"error": "Segment not found."}), 404

    conditions = json.loads(row["conditions_json"])
    eval_res = evaluate_segment(db, conditions, eligible_only=eligible_only)

    export_rows = [
        {
            "customer_id": m["id"],
            "full_name": m["full_name"],
            "email": m["email"],
            "age": m["age"],
            "city": m["city"],
            "interest": m["interest"],
            "subscription_status": m["subscription_status"],
            "activity_status": m["activity_status"],
            "consent_status": m["consent_status"],
            "marketing_eligible": "Yes" if m["marketing_eligible"] else "No",
            "exclusion_reasons": "; ".join(m["eligibility_reasons"]),
        }
        for m in eval_res["members"]
    ]
    df = pd.DataFrame(export_rows)
    slug = "".join(ch if ch.isalnum() else "_" for ch in row["name"].lower()).strip("_")
    filename = f"segment_{slug}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

    buf = io.BytesIO()
    buf.write(df.to_csv(index=False).encode("utf-8"))
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=filename, mimetype="text/csv")
