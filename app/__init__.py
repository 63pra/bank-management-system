from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal

from flask import Flask, jsonify, request
from flask.json.provider import DefaultJSONProvider

from app.config import Config
from app.database import db
from app.utils.errors import AppError, DatabaseError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
)
log = logging.getLogger(__name__)


class BankJSONProvider(DefaultJSONProvider):

    @staticmethod
    def default(obj):
        if isinstance(obj, Decimal):
            return str(obj)
        if isinstance(obj, (datetime, date)):
            return obj.isoformat()
        return DefaultJSONProvider.default(obj)


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__,
                template_folder="templates",
                static_folder="../static",
                static_url_path="/static")
    app.config.from_object(config_class)
    app.json = BankJSONProvider(app)

    db.init_pool(config_class)

    from app.routes.api import api
    from app.routes.web import web
    app.register_blueprint(api)
    app.register_blueprint(web)

    _register_error_handlers(app)

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    return app


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(AppError)
    def handle_app_error(exc: AppError):
        if exc.status >= 500:
            log.error("%s on %s: %s", exc.code, request.path, exc.message)
        return jsonify(exc.to_dict()), exc.status

    @app.errorhandler(404)
    def handle_404(_exc):
        if request.path.startswith("/api/"):
            return jsonify({"error": "NOT_FOUND",
                            "message": "No such endpoint."}), 404
        return jsonify({"error": "NOT_FOUND", "message": "Page not found."}), 404

    @app.errorhandler(405)
    def handle_405(_exc):
        return jsonify({"error": "METHOD_NOT_ALLOWED",
                        "message": f"{request.method} is not allowed here."}), 405

    @app.errorhandler(Exception)
    def handle_unexpected(exc: Exception):
        log.exception("Unhandled error on %s", request.path)
        generic = DatabaseError("An unexpected error occurred.")
        return jsonify(generic.to_dict()), 500
