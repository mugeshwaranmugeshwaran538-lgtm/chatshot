"""Flask application factory for ChatShot."""

from __future__ import annotations

from flask import Flask, render_template

from app.config import Config
from app.db import close_db, init_db
from app.routes.ai_routes import ai_bp
from app.routes.auth_routes import auth_bp
from app.routes.notification_routes import notification_bp
from app.routes.payment_routes import payment_bp
from app.routes.qr_routes import qr_bp
from app.routes.verify_routes import verify_bp


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the Flask app."""
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    init_db(app)
    app.teardown_appcontext(close_db)

    app.register_blueprint(auth_bp)
    app.register_blueprint(payment_bp)
    app.register_blueprint(qr_bp)
    app.register_blueprint(verify_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(notification_bp)

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.route("/health")
    def health():
        return {"status": "ok", "app": app.config.get("APP_NAME", "ChatShot")}, 200

    @app.route("/")
    def index():
        return render_template("index.html")

    return app
