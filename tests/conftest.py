import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from seed import seed      # noqa: E402

CSRF_RE = re.compile(r'name="csrf-token" content="([^"]+)"')
BASE = "https://qrat.test"


@pytest.fixture
def app(tmp_path):
    application = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "test.db"),
        "SECRET_KEY": "test",
        "PUBLIC_BASE_URL": BASE,
    })
    seed(application, fresh=True)
    return application


class Session:
    """Test client that remembers the CSRF token after logging in."""

    def __init__(self, client):
        self.c = client
        self.csrf = None

    def login(self, school_no, password):
        r = self.c.post("/login", data={"school_no": school_no, "password": password})
        page = self.c.get("/scan")
        m = CSRF_RE.search(page.get_data(as_text=True))
        self.csrf = m.group(1) if m else None
        return r

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, json=None, csrf=True, **kw):
        headers = kw.pop("headers", {})
        if csrf and self.csrf:
            headers["X-CSRF-Token"] = self.csrf
        return self.c.post(url, json=json, headers=headers, **kw)


@pytest.fixture
def anon(app):
    return Session(app.test_client())


@pytest.fixture
def admin(app):
    s = Session(app.test_client())
    assert s.login("ADMIN01", "admin123").status_code == 302
    return s


@pytest.fixture
def student(app):
    s = Session(app.test_client())
    assert s.login("220700001", "student123").status_code == 302
    return s


def token_of(app, code):
    import sqlite3
    conn = sqlite3.connect(app.config["DATABASE"])
    t = conn.execute("SELECT qr_token FROM assets WHERE asset_code=?", (code,)).fetchone()[0]
    conn.close()
    return t


def decode_png(png_bytes):
    """Decode a QR PNG with ZBar.

    OpenCV's QRCodeDetector was used first but missed about 1 % of clean,
    full-size labels (see evidence/qr_decode_experiment.csv), which made the
    test flaky. ZBar decoded 100 % of the same images, so it is the reference
    decoder for the test-suite.
    """
    import io
    from PIL import Image
    from pyzbar.pyzbar import decode
    res = decode(Image.open(io.BytesIO(png_bytes)))
    return res[0].data.decode() if res else ""
