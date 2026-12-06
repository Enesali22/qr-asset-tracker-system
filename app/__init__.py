"""Application factory."""
import os
import secrets
from pathlib import Path

from flask import Flask, g, render_template

from . import auth, db, views


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.update(
        DATABASE=str(Path(app.instance_path) / "inventory.db"),
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        PUBLIC_BASE_URL=os.environ.get("PUBLIC_BASE_URL", "https://localhost:5000"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if config:
        app.config.update(config)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    if not Path(app.config["DATABASE"]).exists():
        db.init_db(app.config["DATABASE"])

    app.teardown_appcontext(db.close_db)
    app.before_request(auth.load_user)
    app.before_request(auth.check_csrf)
    app.jinja_env.globals["csrf_token"] = auth.csrf_token

    @app.context_processor
    def inject_user():
        return {"current_user": g.get("user")}

    @app.errorhandler(403)
    def forbidden(_e):
        return render_template("error.html", code=403, title="Access denied",
                               text="Your role does not allow this page. The attempt has been recorded."), 403

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("error.html", code=404, title="Not found",
                               text="The requested page or asset does not exist."), 404

    app.register_blueprint(auth.bp)
    app.register_blueprint(views.bp)
    return app
