"""T01-T04 from Report #2, re-run against the Cycle 3 code (regression)."""
from conftest import decode_png


def test_T01_register_asset(admin):
    r = admin.post("/api/assets", json={"asset_code": "LAB-TST-99", "name": "Test Probe",
                                         "category": "Measurement", "location": "Bench 1"})
    assert r.status_code == 201
    assert r.get_json()["status"] == "available"


def test_T02_list_assets(admin):
    r = admin.get("/api/assets")
    assert r.status_code == 200
    codes = [a["asset_code"] for a in r.get_json()]
    assert "LAB-OSC-01" in codes and len(codes) == 6


def test_T03_qr_png_streamed(admin):
    r = admin.get("/api/qr/LAB-OSC-01")
    assert r.status_code == 200 and r.mimetype == "image/png"
    assert r.data[:8] == b"\x89PNG\r\n\x1a\n"


def test_T04_qr_is_optically_decodable(admin, app):
    from conftest import BASE, token_of
    png = admin.get("/api/qr/LAB-OSC-01").data
    assert decode_png(png) == f"{BASE}/a/{token_of(app, 'LAB-OSC-01')}"
