"""Cycle 3 tests T05-T15 (numbering matches Report #3, Section 08)."""
import sqlite3

import pytest
from werkzeug.security import check_password_hash

from conftest import BASE, decode_png, token_of

CODES = ["LAB-OSC-01", "LAB-MCU-02", "LAB-PSU-03", "LAB-DMM-04", "LAB-RPI-05", "LAB-CAM-06"]


# ---------------------------------------------------------------- T05 unique QR per asset
def test_T05_every_asset_has_a_unique_qr(admin, app):
    decoded = {}
    for code in CODES:
        png = admin.get(f"/api/qr/{code}").data
        text = decode_png(png)
        decoded[code] = text
        # the decoded label must resolve back to the same asset
        r = admin.get("/api/scan", query_string={"data": text})
        assert r.status_code == 200 and r.get_json()["asset_code"] == code
    assert len(set(decoded.values())) == len(CODES)            # no two labels alike
    assert all(t.startswith(f"{BASE}/a/") for t in decoded.values())
    assert not any(c in t for c, t in decoded.items())          # code is not guessable from label


# ---------------------------------------------------------------- T06 valid scan
def test_T06_scan_resolves_asset(student, app):
    url = f"{BASE}/a/{token_of(app, 'LAB-MCU-02')}"
    r = student.get("/api/scan", query_string={"data": url})
    assert r.status_code == 200
    body = r.get_json()
    assert body["asset_code"] == "LAB-MCU-02" and body["can_manage"] is False


# ---------------------------------------------------------------- T07 invalid QR codes
@pytest.mark.parametrize("payload, expected", [
    ("https://example.com/promo", 400),                     # foreign QR code
    ("LAB-OSC-01", 400),                                    # plain asset code, not a label
    ("", 400),                                              # empty decode
    ("'; DROP TABLE assets; --", 400),                      # injection attempt
    (f"{BASE}/a/AAAAAAAAAAAAAAAAAAAAAA", 404),              # well-formed but unknown token
])
def test_T07_invalid_qr_rejected_and_logged(admin, app, payload, expected):
    r = admin.get("/api/scan", query_string={"data": payload})
    assert r.status_code == expected
    conn = sqlite3.connect(app.config["DATABASE"])
    n = conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='SCAN_INVALID'").fetchone()[0]
    assets = conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
    conn.close()
    assert n == 1 and assets == 6


# ---------------------------------------------------------------- T08 / T09 check-out and check-in
def test_T08_checkout_links_asset_to_user(admin, app):
    r = admin.post("/api/assets/LAB-OSC-01/checkout", json={"school_no": "220700001", "days": 7})
    assert r.status_code == 201
    assert admin.get("/api/assets/LAB-OSC-01").get_json()["status"] == "loaned"
    conn = sqlite3.connect(app.config["DATABASE"])
    row = conn.execute("""SELECT u.school_no, i.school_no FROM assignments a
                          JOIN users u ON u.id=a.borrower_id JOIN users i ON i.id=a.issued_by
                          JOIN assets s ON s.id=a.asset_id
                          WHERE s.asset_code='LAB-OSC-01' AND a.returned_at IS NULL""").fetchone()
    conn.close()
    assert row == ("220700001", "ADMIN01")


def test_T09_checkin_closes_assignment(admin, student):
    admin.post("/api/assets/LAB-OSC-01/checkout", json={"school_no": "220700001", "days": 3})
    r = admin.post("/api/assets/LAB-OSC-01/checkin")
    assert r.status_code == 200
    assert admin.get("/api/assets/LAB-OSC-01").get_json()["status"] == "available"
    hist = admin.get("/api/assets/LAB-OSC-01/history").get_json()
    assert hist[0]["returned_at"] and hist[0]["received_by"] == "ADMIN01"
    mine = student.get("/api/me/assignments").get_json()
    assert mine[0]["asset_code"] == "LAB-OSC-01" and mine[0]["returned_at"]


def test_T10_invalid_state_transitions(admin):
    assert admin.post("/api/assets/LAB-PSU-03/checkin").status_code == 409          # not on loan
    admin.post("/api/assets/LAB-PSU-03/checkout", json={"school_no": "220700001", "days": 1})
    r = admin.post("/api/assets/LAB-PSU-03/checkout", json={"school_no": "220700002", "days": 1})
    assert r.status_code == 409                                                      # already loaned
    assert admin.post("/api/assets/NOPE-00/checkout",
                      json={"school_no": "220700001"}).status_code == 404
    assert admin.post("/api/assets/LAB-DMM-04/checkout",
                      json={"school_no": "999999999"}).status_code == 404            # unknown borrower
    assert admin.post("/api/assets/LAB-DMM-04/checkout",
                      json={"school_no": "220700001", "days": 365}).status_code == 422


# ---------------------------------------------------------------- T11 unauthorised access
@pytest.mark.parametrize("method, url, body", [
    ("GET",  "/api/assets", None),
    ("GET",  "/api/scan?data=x", None),
    ("POST", "/api/assets", {"asset_code": "LAB-X-01", "name": "x"}),
    ("POST", "/api/assets/LAB-OSC-01/checkout", {"school_no": "220700001"}),
])
def test_T11a_anonymous_gets_401(anon, method, url, body):
    r = anon.get(url) if method == "GET" else anon.post(url, json=body, csrf=False)
    assert r.status_code in (401, 403)
    if method == "GET":
        assert r.status_code == 401


@pytest.mark.parametrize("method, url, body", [
    ("POST", "/api/assets", {"asset_code": "LAB-X-01", "name": "x"}),
    ("POST", "/api/assets/LAB-OSC-01/checkout", {"school_no": "220700001"}),
    ("POST", "/api/assets/LAB-OSC-01/checkin", None),
    ("GET",  "/api/qr/LAB-OSC-01", None),
    ("GET",  "/api/assets/LAB-OSC-01/history", None),
    ("GET",  "/audit", None),
])
def test_T11b_student_gets_403_and_is_logged(student, app, method, url, body):
    r = student.get(url) if method == "GET" else student.post(url, json=body)
    assert r.status_code == 403
    conn = sqlite3.connect(app.config["DATABASE"])
    n = conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='ACCESS_DENIED'").fetchone()[0]
    st = conn.execute("SELECT status FROM assets WHERE asset_code='LAB-OSC-01'").fetchone()[0]
    conn.close()
    assert n == 1 and st == "available"


# ---------------------------------------------------------------- T12 authentication
def test_T12_login_and_password_storage(anon, app):
    assert anon.login("ADMIN01", "wrong-password").status_code == 401
    assert anon.login("ADMIN01", "admin123").status_code == 302
    conn = sqlite3.connect(app.config["DATABASE"])
    h = conn.execute("SELECT password_hash FROM users WHERE school_no='ADMIN01'").fetchone()[0]
    failed = conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='LOGIN_FAILED'").fetchone()[0]
    conn.close()
    assert h != "admin123" and h.startswith(("scrypt:", "pbkdf2:"))
    assert check_password_hash(h, "admin123") and failed == 1


# ---------------------------------------------------------------- T13 CSRF
def test_T13_post_without_csrf_token_is_refused(admin):
    r = admin.post("/api/assets/LAB-OSC-01/checkout", json={"school_no": "220700001"}, csrf=False)
    assert r.status_code == 403
    assert admin.get("/api/assets/LAB-OSC-01").get_json()["status"] == "available"


# ---------------------------------------------------------------- T14 foreign keys
def test_T14_foreign_keys_enforced(app):
    from app.db import connect
    conn = connect(app.config["DATABASE"])
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO assignments (asset_id, borrower_id, issued_by, due_at) "
                     "VALUES (1, 9999, 1, '2030-01-01')")                 # no such user
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM users WHERE school_no='ADMIN01'")       # referenced by assets
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()
