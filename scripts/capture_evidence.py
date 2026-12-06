"""End-to-end browser test (T16) + screenshots for the progress report.

Starts the real Flask app on 127.0.0.1, then drives headless Chromium.
The camera is replaced by Chromium's fake video device, fed with a .y4m clip
of a printed label, so html5-qrcode decodes a real video stream exactly as
it would from a webcam.

    python scripts/capture_evidence.py   -> evidence/screens/*.png, evidence/e2e_log.txt
"""
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app, qr  # noqa: E402
from seed import seed           # noqa: E402

OUT = ROOT / "evidence" / "screens"
OUT.mkdir(parents=True, exist_ok=True)
LOG = []


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line)
    LOG.append(line)


def camera_clip(payload, path, caption):
    """Make a 3 s 640x480 y4m clip showing a label lying on a desk."""
    frame = Image.new("RGB", (640, 480), (118, 112, 104))
    label = Image.new("RGB", (330, 250), "white")
    qr_img = Image.open(qr.png_bytes(payload, box_size=6)).convert("RGB").resize((200, 200))
    label.paste(qr_img, (10, 25))
    d = ImageDraw.Draw(label)
    d.text((218, 100), caption, fill="black")
    label = label.rotate(4, expand=True, fillcolor=(118, 112, 104))
    frame.paste(label, ((640 - label.width) // 2, (480 - label.height) // 2))
    png = Path(str(path) + ".png")
    frame.save(png)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-loop", "1", "-i", str(png), "-t", "3",
                    "-r", "15", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def login(page, base, school_no, pw):
    page.goto(f"{base}/login")
    page.fill("input[name=school_no]", school_no)
    page.fill("input[name=password]", pw)
    page.click("button.primary")
    page.wait_for_load_state("networkidle")


def main():
    tmp = Path(tempfile.mkdtemp())
    srv = make_server("127.0.0.1", 0, None, threaded=True)  # placeholder to get a port
    port = srv.server_port
    srv.server_close()
    base = f"http://127.0.0.1:{port}"
    app = create_app({"DATABASE": str(tmp / "e2e.db"), "SECRET_KEY": "e2e", "PUBLIC_BASE_URL": base})
    seed(app, fresh=True)
    server = make_server("127.0.0.1", port, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log(f"Flask app started at {base} (db={tmp/'e2e.db'})")

    conn = sqlite3.connect(tmp / "e2e.db")
    tok = dict(conn.execute("SELECT asset_code, qr_token FROM assets").fetchall())
    conn.close()

    valid_clip = camera_clip(qr.payload_for(base, tok["LAB-OSC-01"]), tmp / "valid.y4m", "LAB-OSC-01")
    foreign_clip = camera_clip("https://example.com/coupon?id=8812", tmp / "foreign.y4m", "unknown sticker")
    forged_clip = camera_clip(qr.payload_for(base, "Zz" * 11), tmp / "forged.y4m", "LAB-OSC-01 (copy)")
    for c in (valid_clip, foreign_clip, forged_clip):
        Path(str(c) + ".png").replace(OUT / f"camera_input_{c.stem}.png")

    results = {}
    with sync_playwright() as p:
        def browser(clip):
            return p.chromium.launch(args=[
                "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-video-capture={clip}"])

        # ---------------- admin: scan valid label, check out, check in
        b = browser(valid_clip)
        ctx = b.new_context(viewport={"width": 1280, "height": 760}, device_scale_factor=2)
        pg = ctx.new_page()
        pg.goto(f"{base}/login")
        pg.screenshot(path=OUT / "01_login.png")
        login(pg, base, "ADMIN01", "admin123")
        pg.goto(f"{base}/assets")
        pg.screenshot(path=OUT / "02_assets.png", full_page=True)
        pg.goto(f"{base}/assets/LAB-OSC-01/label")
        pg.wait_for_load_state("networkidle")
        pg.screenshot(path=OUT / "03_label.png")

        pg.goto(f"{base}/scan")
        t0 = time.perf_counter()
        pg.click("#start")
        expect(pg.locator("#r-code")).to_have_text("LAB-OSC-01", timeout=15000)
        scan_ms = (time.perf_counter() - t0) * 1000
        log(f"T16a admin camera scan decoded LAB-OSC-01 in {scan_ms:.0f} ms (click -> result shown)")
        pg.fill("#checkout input[name=school_no]", "220700001")
        pg.screenshot(path=OUT / "04_scan_admin_before_checkout.png")
        pg.click("#checkout button")
        expect(pg.locator("#r-msg")).to_contain_text("Checked out to 220700001", timeout=5000)
        expect(pg.locator("#r-status")).to_have_text("loaned")
        pg.screenshot(path=OUT / "05_scan_admin_after_checkout.png")
        log("T16b check-out through the scanner UI -> status 'loaned', holder shown")
        results["T16a"] = scan_ms
        pg.goto(f"{base}/")
        pg.screenshot(path=OUT / "06_dashboard_open_loan.png")
        ctx.close(); b.close()

        # ---------------- student: same label, no management actions, blocked pages
        b = browser(valid_clip)
        ctx = b.new_context(viewport={"width": 1280, "height": 760}, device_scale_factor=2)
        pg = ctx.new_page()
        login(pg, base, "220700001", "student123")
        pg.screenshot(path=OUT / "07_student_my_loans.png")
        pg.goto(f"{base}/scan"); pg.click("#start")
        expect(pg.locator("#r-code")).to_have_text("LAB-OSC-01", timeout=15000)
        assert pg.locator("#actions").is_hidden()
        pg.screenshot(path=OUT / "08_scan_student_readonly.png")
        r = pg.goto(f"{base}/audit")
        log(f"T16c student opens /audit -> HTTP {r.status}")
        pg.screenshot(path=OUT / "09_student_audit_forbidden.png")
        ctx.close(); b.close()

        # ---------------- invalid labels
        for clip, name in ((foreign_clip, "10_scan_foreign_qr"), (forged_clip, "11_scan_forged_qr")):
            b = browser(clip)
            ctx = b.new_context(viewport={"width": 1280, "height": 760}, device_scale_factor=2)
            pg = ctx.new_page()
            login(pg, base, "ADMIN01", "admin123")
            pg.goto(f"{base}/scan"); pg.click("#start")
            expect(pg.locator("#scan-status")).to_contain_text("Rejected", timeout=15000)
            log(f"T16d {name}: {pg.locator('#scan-status').inner_text()}")
            pg.screenshot(path=OUT / f"{name}.png")
            ctx.close(); b.close()

        # ---------------- check-in from a phone-sized screen
        b = browser(valid_clip)
        ctx = b.new_context(**p.devices["iPhone 13"])
        pg = ctx.new_page()
        login(pg, base, "ADMIN01", "admin123")
        pg.goto(f"{base}/scan"); pg.click("#start")
        expect(pg.locator("#r-status")).to_have_text("loaned", timeout=15000)
        pg.click("#checkin")
        expect(pg.locator("#r-status")).to_have_text("available", timeout=5000)
        pg.screenshot(path=OUT / "12_mobile_checkin.png", full_page=True)
        log("T16e check-in on iPhone 13 viewport -> status back to 'available'")

        # a failed login so it shows up in the audit log
        ctx2 = b.new_context(); pg2 = ctx2.new_page()
        pg2.goto(f"{base}/login"); pg2.fill("input[name=school_no]", "ADMIN01")
        pg2.fill("input[name=password]", "guess"); pg2.click("button.primary")
        ctx2.close(); ctx.close(); b.close()

        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=2)
        pg = ctx.new_page()
        login(pg, base, "ADMIN01", "admin123")
        pg.goto(f"{base}/audit")
        pg.screenshot(path=OUT / "13_audit_log.png", full_page=True)
        b.close()

    conn = sqlite3.connect(tmp / "e2e.db")
    log("audit_log action counts: " + ", ".join(
        f"{a}={n}" for a, n in conn.execute(
            "SELECT action, COUNT(*) FROM audit_log GROUP BY action ORDER BY action")))
    log("assignments: " + str(conn.execute(
        "SELECT asset_id, borrower_id, issued_by, checked_out_at, returned_at, received_by FROM assignments").fetchall()))
    conn.close()
    server.shutdown()
    (ROOT / "evidence" / "e2e_log.txt").write_text("\n".join(LOG) + "\n")
    log("done")


if __name__ == "__main__":
    main()
