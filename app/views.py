"""Pages and JSON API for assets, scanning and check-in / check-out."""
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from flask import (Blueprint, abort, current_app, g, jsonify, redirect, render_template,
                   request, send_file, url_for)

from . import qr
from .auth import login_required, role_required
from .db import audit, get_db

bp = Blueprint("main", __name__)

CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,31}$")
MAX_LOAN_DAYS = 30


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _asset_by_code(code):
    return get_db().execute("SELECT * FROM assets WHERE asset_code = ?", (code,)).fetchone()


def _open_assignment(asset_id):
    return get_db().execute(
        """SELECT a.*, u.school_no, u.full_name
             FROM assignments a JOIN users u ON u.id = a.borrower_id
            WHERE a.asset_id = ? AND a.returned_at IS NULL""",
        (asset_id,),
    ).fetchone()


def asset_json(row, include_holder=True):
    data = {
        "asset_code": row["asset_code"],
        "name": row["name"],
        "category": row["category"],
        "location": row["location"],
        "status": row["status"],
        "qr_url": url_for("main.qr_png", code=row["asset_code"]),
    }
    if include_holder and row["status"] == "loaned":
        open_a = _open_assignment(row["id"])
        if open_a is not None:
            data["holder"] = {"school_no": open_a["school_no"], "full_name": open_a["full_name"]}
            data["due_at"] = open_a["due_at"]
    return data


# ================================================================ pages
@bp.route("/")
@login_required
def index():
    db = get_db()
    if g.user["role"] == "admin":
        counts = {r["status"]: r["n"] for r in db.execute(
            "SELECT status, COUNT(*) AS n FROM assets GROUP BY status")}
        open_loans = db.execute(
            """SELECT s.asset_code, s.name, u.school_no, u.full_name, a.checked_out_at, a.due_at,
                      (a.due_at < datetime('now')) AS overdue
                 FROM assignments a
                 JOIN assets s ON s.id = a.asset_id
                 JOIN users  u ON u.id = a.borrower_id
                WHERE a.returned_at IS NULL
                ORDER BY a.due_at""").fetchall()
        return render_template("dashboard.html", counts=counts, open_loans=open_loans)
    return redirect(url_for("main.my_loans"))


@bp.route("/assets")
@role_required("admin")
def assets_page():
    rows = get_db().execute("SELECT * FROM assets ORDER BY asset_code").fetchall()
    return render_template("assets.html", assets=rows)


@bp.route("/assets/<code>/label")
@role_required("admin")
def label(code):
    row = _asset_by_code(code)
    if row is None:
        abort(404)
    payload = qr.payload_for(current_app.config["PUBLIC_BASE_URL"], row["qr_token"])
    return render_template("label.html", asset=row, payload=payload)


@bp.route("/scan")
@login_required
def scan_page():
    return render_template("scan.html")


@bp.route("/a/<token>")
@login_required
def asset_by_token(token):
    """Target of the URL printed in every QR label (phone camera path)."""
    row = get_db().execute("SELECT * FROM assets WHERE qr_token = ?", (token,)).fetchone()
    if row is None:
        audit("SCAN_INVALID", actor_id=g.user["id"], detail=f"token={token[:40]}",
              ip=request.remote_addr)
        return render_template("asset.html", asset=None), 404
    audit("SCAN", actor_id=g.user["id"], asset_id=row["id"], ip=request.remote_addr)
    return render_template("asset.html", asset=asset_json(row))


@bp.route("/my")
@login_required
def my_loans():
    rows = get_db().execute(
        """SELECT s.asset_code, s.name, a.checked_out_at, a.due_at, a.returned_at
             FROM assignments a JOIN assets s ON s.id = a.asset_id
            WHERE a.borrower_id = ? ORDER BY a.checked_out_at DESC""",
        (g.user["id"],)).fetchall()
    return render_template("my.html", loans=rows)


@bp.route("/audit")
@role_required("admin")
def audit_page():
    rows = get_db().execute(
        """SELECT l.created_at, l.action, l.detail, l.ip, u.school_no AS actor, s.asset_code
             FROM audit_log l
             LEFT JOIN users  u ON u.id = l.actor_id
             LEFT JOIN assets s ON s.id = l.asset_id
            ORDER BY l.id DESC LIMIT 200""").fetchall()
    return render_template("audit.html", rows=rows)


# ================================================================ API
@bp.route("/api/assets", methods=["GET"])
@login_required
def api_list_assets():
    rows = get_db().execute("SELECT * FROM assets ORDER BY asset_code").fetchall()
    return jsonify([asset_json(r) for r in rows])


@bp.route("/api/assets", methods=["POST"])
@role_required("admin")
def api_create_asset():
    body = request.get_json(silent=True) or {}
    code = str(body.get("asset_code", "")).strip().upper()
    name = str(body.get("name", "")).strip()
    category = str(body.get("category", "")).strip() or "General"
    location = str(body.get("location", "")).strip() or "Unassigned"
    if not CODE_RE.match(code) or not name:
        return jsonify(error="asset_code (A-Z, 0-9, '-') and name are required"), 422
    db = get_db()
    try:
        db.execute(
            """INSERT INTO assets (asset_code, name, category, location, qr_token, created_by)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (code, name, category, location, qr.new_token(), g.user["id"]))
    except sqlite3.IntegrityError:
        return jsonify(error=f"asset_code {code} already exists"), 409
    row = _asset_by_code(code)
    audit("ASSET_CREATED", actor_id=g.user["id"], asset_id=row["id"], ip=request.remote_addr)
    return jsonify(asset_json(row)), 201


@bp.route("/api/assets/<code>", methods=["GET"])
@login_required
def api_get_asset(code):
    row = _asset_by_code(code)
    if row is None:
        return jsonify(error="asset not found"), 404
    return jsonify(asset_json(row))


@bp.route("/api/qr/<code>", methods=["GET"])
@role_required("admin")
def qr_png(code):
    row = _asset_by_code(code)
    if row is None:
        return jsonify(error="asset not found"), 404
    payload = qr.payload_for(current_app.config["PUBLIC_BASE_URL"], row["qr_token"])
    return send_file(qr.png_bytes(payload), mimetype="image/png",
                     download_name=f"{code}.png")


@bp.route("/api/scan", methods=["GET"])
@login_required
def api_scan():
    """Resolve whatever the browser scanner decoded into an asset."""
    raw = request.args.get("data", "")
    token = qr.extract_token(raw)
    if token is None:
        audit("SCAN_INVALID", actor_id=g.user["id"], detail=f"payload={raw[:80]!r}",
              ip=request.remote_addr)
        return jsonify(error="not a valid asset QR code"), 400
    row = get_db().execute("SELECT * FROM assets WHERE qr_token = ?", (token,)).fetchone()
    if row is None:
        audit("SCAN_INVALID", actor_id=g.user["id"], detail=f"unknown token {token}",
              ip=request.remote_addr)
        return jsonify(error="unknown asset QR code"), 404
    audit("SCAN", actor_id=g.user["id"], asset_id=row["id"], ip=request.remote_addr)
    data = asset_json(row)
    data["can_manage"] = g.user["role"] == "admin"
    return jsonify(data)


@bp.route("/api/assets/<code>/checkout", methods=["POST"])
@role_required("admin")
def api_checkout(code):
    body = request.get_json(silent=True) or {}
    school_no = str(body.get("school_no", "")).strip()
    try:
        days = int(body.get("days", 7))
    except (TypeError, ValueError):
        days = -1
    if not school_no or not 1 <= days <= MAX_LOAN_DAYS:
        return jsonify(error=f"school_no and days (1-{MAX_LOAN_DAYS}) are required"), 422

    db = get_db()
    borrower = db.execute("SELECT id FROM users WHERE school_no = ? AND is_active = 1",
                          (school_no,)).fetchone()
    if borrower is None:
        return jsonify(error="borrower not found"), 404

    due = (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    # BEGIN IMMEDIATE takes the write lock up front, so two admins scanning
    # the same asset at the same moment are serialised here.
    db.execute("BEGIN IMMEDIATE")
    try:
        asset = db.execute("SELECT id, status FROM assets WHERE asset_code = ?", (code,)).fetchone()
        if asset is None:
            db.execute("ROLLBACK")
            return jsonify(error="asset not found"), 404
        cur = db.execute(
            "UPDATE assets SET status = 'loaned' WHERE id = ? AND status = 'available'",
            (asset["id"],))
        if cur.rowcount != 1:
            db.execute("ROLLBACK")
            audit("CHECKOUT_REJECTED", actor_id=g.user["id"], asset_id=asset["id"],
                  detail=f"status={asset['status']}", ip=request.remote_addr)
            return jsonify(error=f"asset is not available (status: {asset['status']})"), 409
        cur = db.execute(
            "INSERT INTO assignments (asset_id, borrower_id, issued_by, due_at) VALUES (?, ?, ?, ?)",
            (asset["id"], borrower["id"], g.user["id"], due))
        assignment_id = cur.lastrowid
        audit("CHECKOUT", actor_id=g.user["id"], asset_id=asset["id"],
              detail=f"to={school_no} due={due} assignment={assignment_id}", ip=request.remote_addr)
        db.execute("COMMIT")
    except sqlite3.IntegrityError:
        db.execute("ROLLBACK")
        return jsonify(error="asset already has an open assignment"), 409
    return jsonify(assignment_id=assignment_id, asset_code=code, borrower=school_no,
                   due_at=due, status="loaned"), 201


@bp.route("/api/assets/<code>/checkin", methods=["POST"])
@role_required("admin")
def api_checkin(code):
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    asset = db.execute("SELECT id, status FROM assets WHERE asset_code = ?", (code,)).fetchone()
    if asset is None:
        db.execute("ROLLBACK")
        return jsonify(error="asset not found"), 404
    open_a = db.execute(
        "SELECT id FROM assignments WHERE asset_id = ? AND returned_at IS NULL",
        (asset["id"],)).fetchone()
    if open_a is None:
        db.execute("ROLLBACK")
        return jsonify(error="asset is not checked out"), 409
    db.execute("UPDATE assignments SET returned_at = ?, received_by = ? WHERE id = ?",
               (_now(), g.user["id"], open_a["id"]))
    db.execute("UPDATE assets SET status = 'available' WHERE id = ?", (asset["id"],))
    audit("CHECKIN", actor_id=g.user["id"], asset_id=asset["id"],
          detail=f"assignment={open_a['id']}", ip=request.remote_addr)
    db.execute("COMMIT")
    return jsonify(assignment_id=open_a["id"], asset_code=code, status="available")


@bp.route("/api/assets/<code>/history", methods=["GET"])
@role_required("admin")
def api_history(code):
    asset = _asset_by_code(code)
    if asset is None:
        return jsonify(error="asset not found"), 404
    rows = get_db().execute(
        """SELECT a.id, u.school_no, u.full_name, i.school_no AS issued_by,
                  a.checked_out_at, a.due_at, a.returned_at, r.school_no AS received_by
             FROM assignments a
             JOIN users u ON u.id = a.borrower_id
             JOIN users i ON i.id = a.issued_by
             LEFT JOIN users r ON r.id = a.received_by
            WHERE a.asset_id = ? ORDER BY a.id""", (asset["id"],)).fetchall()
    return jsonify([dict(r) for r in rows])


@bp.route("/api/me/assignments", methods=["GET"])
@login_required
def api_my_assignments():
    rows = get_db().execute(
        """SELECT s.asset_code, s.name, a.checked_out_at, a.due_at, a.returned_at
             FROM assignments a JOIN assets s ON s.id = a.asset_id
            WHERE a.borrower_id = ? ORDER BY a.id DESC""", (g.user["id"],)).fetchall()
    return jsonify([dict(r) for r in rows])
