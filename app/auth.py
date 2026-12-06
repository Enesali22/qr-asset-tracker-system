"""Login, logout, role checks and CSRF protection."""
import functools
import secrets

from flask import (Blueprint, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash

from .db import audit, get_db

bp = Blueprint("auth", __name__)


def load_user():
    g.user = None
    uid = session.get("user_id")
    if uid is not None:
        g.user = get_db().execute(
            "SELECT id, school_no, full_name, role FROM users WHERE id = ? AND is_active = 1",
            (uid,),
        ).fetchone()
        if g.user is None:
            session.clear()


def _wants_json():
    return request.path.startswith("/api/")


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            if _wants_json():
                return jsonify(error="authentication required"), 401
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view):
        @functools.wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user["role"] not in roles:
                audit("ACCESS_DENIED", actor_id=g.user["id"],
                      detail=f"{request.method} {request.path}", ip=request.remote_addr)
                if _wants_json():
                    return jsonify(error="insufficient role"), 403
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


# ---------------------------------------------------------------- CSRF
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def check_csrf():
    """Reject state-changing requests that do not echo the session token."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    if request.endpoint == "auth.login":          # no session yet
        return None
    sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
    if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
        if _wants_json():
            return jsonify(error="missing or invalid CSRF token"), 403
        abort(403)
    return None


# ---------------------------------------------------------------- views
@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        school_no = request.form.get("school_no", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT * FROM users WHERE school_no = ? AND is_active = 1", (school_no,)
        ).fetchone()
        if user is None or not check_password_hash(user["password_hash"], password):
            audit("LOGIN_FAILED", detail=f"school_no={school_no}", ip=request.remote_addr)
            flash("Invalid school number or password.", "error")
            return render_template("login.html"), 401
        session.clear()
        session["user_id"] = user["id"]
        audit("LOGIN", actor_id=user["id"], ip=request.remote_addr)
        nxt = request.args.get("next", "")
        return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("main.index"))
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    audit("LOGOUT", actor_id=g.user["id"], ip=request.remote_addr)
    session.clear()
    return redirect(url_for("auth.login"))
