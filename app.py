from pathlib import Path
from flask import Flask, jsonify, redirect, request, send_from_directory, session, url_for

from backend.analytics import analytics_bp
from backend.auth import auth_bp, ensure_csrf_token, verify_csrf_request
from backend.campaigns import campaigns_bp
from backend.compliance import compliance_bp
from backend.customers import customers_bp
from backend.reports import reports_bp
from backend.segmentation import segmentation_bp
from backend.validation import validation_bp
from config import Config
from database import init_app as init_db_app, init_schema


def create_app(config_class=Config) -> Flask:
    app = Flask(
        __name__,
        static_folder=config_class.FRONTEND_FOLDER,
        static_url_path="",
    )
    app.config.from_object(config_class)

    # Ensure required runtime directories exist
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    Path(app.config["EXPORT_FOLDER"]).mkdir(parents=True, exist_ok=True)

    # Non-destructive schema check (never drops or erases existing data)
    init_schema(app.config["DATABASE_PATH"], app.config["SCHEMA_PATH"])
    init_db_app(app)

    # Register blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(customers_bp)
    app.register_blueprint(validation_bp)
    app.register_blueprint(segmentation_bp)
    app.register_blueprint(campaigns_bp)
    app.register_blueprint(analytics_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(compliance_bp)

    # CSRF protection for state-changing API requests (except /api/auth/login which bootstraps session)
    @app.before_request
    def csrf_guard():
        if request.path.startswith("/api/"):
            if request.path in ("/api/auth/login", "/api/auth/logout"):
                return None
            return verify_csrf_request()
        return None

    # Security headers
    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    # Error handlers for API
    @app.errorhandler(413)
    def request_too_large(e):
        return jsonify({"error": "File is too large. Maximum allowed upload size is 10 MB."}), 413

    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"):
            return jsonify({"error": "API endpoint not found."}), 404
        return send_from_directory(app.config["FRONTEND_FOLDER"], "login.html")

    # Health endpoint
    @app.route("/api/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok"})

    # Frontend page routes
    @app.route("/")
    def index():
        if "user_id" not in session:
            return redirect(url_for("login_page"))
        ensure_csrf_token()
        return send_from_directory(app.config["FRONTEND_FOLDER"], "index.html")

    @app.route("/login")
    def login_page():
        if "user_id" in session:
            return redirect(url_for("index"))
        ensure_csrf_token()
        return send_from_directory(app.config["FRONTEND_FOLDER"], "login.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=Config.DEBUG)
