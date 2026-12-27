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
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(self), microphone=(self), geolocation=(), payment=(self)",
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self' https://checkout.razorpay.com https://unpkg.com; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: blob:; "
            "connect-src 'self' https://api.razorpay.com https://lumberjack.razorpay.com https://ifsc.razorpay.com; "
            "frame-src https://api.razorpay.com https://checkout.razorpay.com; "
            "frame-ancestors 'self'; base-uri 'self'; object-src 'none';",
        )
        if app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=63072000; includeSubDomains"
            )
        return response

    @app.route("/health")
    def health():
        return {"status": "ok", "app": app.config.get("APP_NAME", "ChatShot")}, 200

    @app.route("/")
    def index():
        return render_template("index.html")

    return app
