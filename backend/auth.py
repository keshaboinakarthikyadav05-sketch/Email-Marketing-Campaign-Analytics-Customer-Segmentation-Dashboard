import secrets
from functools import wraps
from flask import Blueprint, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_db, log_audit

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def ensure_csrf_token() -> str:
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(24)
    return session["csrf_token"]


def verify_csrf_request():
    """Validate CSRF token on state-changing API requests."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        expected = session.get("csrf_token")
        provided = (
            request.headers.get("X-CSRF-Token")
            or request.form.get("csrf_token")
            or (request.get_json(silent=True) or {}).get("csrf_token")
        )
        if not expected or not provided or not secrets.compare_digest(str(expected), str(provided)):
            return jsonify({"error": "Invalid or missing CSRF token. Please refresh the page and try again."}), 403
    return None


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "Authentication required."}), 401
        return fn(*args, **kwargs)
    return wrapper


def current_user_id() -> int | None:
    return session.get("user_id")


@auth_bp.route("/csrf", methods=["GET"])
def get_csrf():
    return jsonify({"csrf_token": ensure_csrf_token()})


@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or request.form.to_dict() or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    if not username or not password:
        return jsonify({"error": "Username and password are required."}), 400

    db = get_db()
    user = db.execute(
        """
        SELECT id, username, email, password_hash, full_name, role, is_active
        FROM users
        WHERE lower(username) = lower(?) OR lower(email) = lower(?)
        """,
        (username, username),
    ).fetchone()

    if not user or not user["is_active"] or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid username or password."}), 401

    session.clear()
    session.permanent = True
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["role"] = user["role"]
    session["full_name"] = user["full_name"]
    csrf_token = ensure_csrf_token()

    log_audit(db, user["id"], "user", user["id"], "login", f"User '{user['username']}' signed in.")
    db.commit()

    return jsonify({
        "message": "Login successful.",
        "csrf_token": csrf_token,
        "user": {
            "id": user["id"],
            "username": user["username"],
            "email": user["email"],
            "full_name": user["full_name"],
            "role": user["role"],
        },
    })


@auth_bp.route("/logout", methods=["POST"])
def logout():
    uid = session.get("user_id")
    uname = session.get("username")
    if uid:
        db = get_db()
        log_audit(db, uid, "user", uid, "logout", f"User '{uname}' signed out.")
        db.commit()
    session.clear()
    return jsonify({"message": "Logged out successfully."})


@auth_bp.route("/me", methods=["GET"])
def me():
    if "user_id" not in session:
        return jsonify({"authenticated": False, "csrf_token": ensure_csrf_token()}), 401

    db = get_db()
    user = db.execute(
        "SELECT id, username, email, full_name, role, created_at FROM users WHERE id = ? AND is_active = 1",
        (session["user_id"],),
    ).fetchone()
    if not user:
        session.clear()
        return jsonify({"authenticated": False, "csrf_token": ensure_csrf_token()}), 401

    return jsonify({
        "authenticated": True,
        "csrf_token": ensure_csrf_token(),
        "user": dict(user),
    })


@auth_bp.route("/change-password", methods=["POST"])
@login_required
def change_password():
    data = request.get_json(silent=True) or {}
    current_pw = data.get("current_password") or ""
    new_pw = data.get("new_password") or ""

    if not current_pw or not new_pw:
        return jsonify({"error": "Current and new passwords are required."}), 400
    if len(new_pw) < 8:
        return jsonify({"error": "New password must be at least 8 characters long."}), 400

    db = get_db()
    user = db.execute("SELECT id, password_hash FROM users WHERE id = ?", (current_user_id(),)).fetchone()
    if not user or not check_password_hash(user["password_hash"], current_pw):
        return jsonify({"error": "Current password is incorrect."}), 400

    db.execute(
        "UPDATE users SET password_hash = ?, updated_at = datetime('now') WHERE id = ?",
        (generate_password_hash(new_pw), user["id"]),
    )
    log_audit(db, user["id"], "user", user["id"], "change_password", "Administrator password updated.")
    db.commit()
    return jsonify({"message": "Password updated successfully."})
