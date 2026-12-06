"""T15: simultaneous transactions against a real threaded HTTP server.

Each client is a separate requests.Session (own cookie + CSRF token), so this
behaves like several lab coordinators pressing "Check out" at the same moment.
"""
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests
from werkzeug.serving import make_server

CSRF_RE = re.compile(r'name="csrf-token" content="([^"]+)"')
N = 20


@pytest.fixture
def live(app):
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def admin_session(base):
    s = requests.Session()
    s.post(f"{base}/login", data={"school_no": "ADMIN01", "password": "admin123"})
    s.headers["X-CSRF-Token"] = CSRF_RE.search(s.get(f"{base}/scan").text).group(1)
    return s


def test_T15a_same_asset_only_one_checkout_wins(live, app):
    sessions = [admin_session(live) for _ in range(N)]
    barrier = threading.Barrier(N)
    borrowers = ["220700001", "220700002", "220700003"]

    def fire(i):
        barrier.wait()                                      # release all threads together
        t0 = time.perf_counter()
        r = sessions[i].post(f"{live}/api/assets/LAB-OSC-01/checkout",
                             json={"school_no": borrowers[i % 3], "days": 7})
        return r.status_code, (time.perf_counter() - t0) * 1000

    with ThreadPoolExecutor(N) as ex:
        results = list(ex.map(fire, range(N)))
    codes = [c for c, _ in results]
    lat = sorted(ms for _, ms in results)
    print(f"\nT15a statuses: 201x{codes.count(201)} 409x{codes.count(409)} other={[c for c in codes if c not in (201, 409)]}")
    print(f"T15a latency ms: min={lat[0]:.1f} median={lat[len(lat)//2]:.1f} max={lat[-1]:.1f}")
    assert codes.count(201) == 1 and codes.count(409) == N - 1

    import sqlite3
    conn = sqlite3.connect(app.config["DATABASE"])
    open_rows = conn.execute("SELECT COUNT(*) FROM assignments WHERE returned_at IS NULL").fetchone()[0]
    rejected = conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='CHECKOUT_REJECTED'").fetchone()[0]
    conn.close()
    assert open_rows == 1 and rejected == N - 1


def test_T15b_different_assets_in_parallel_all_succeed(live):
    codes = ["LAB-OSC-01", "LAB-MCU-02", "LAB-PSU-03", "LAB-DMM-04", "LAB-RPI-05", "LAB-CAM-06"]
    sessions = [admin_session(live) for _ in codes]
    barrier = threading.Barrier(len(codes))

    def fire(i):
        barrier.wait()
        return sessions[i].post(f"{live}/api/assets/{codes[i]}/checkout",
                                json={"school_no": "220700002", "days": 2}).status_code

    with ThreadPoolExecutor(len(codes)) as ex:
        statuses = list(ex.map(fire, range(len(codes))))
    print(f"\nT15b statuses: {statuses}")
    assert statuses == [201] * len(codes)


def test_T15c_checkout_checkin_race_keeps_state_consistent(live, app):
    """Alternate check-out / check-in from 10 clients for 100 requests;
    the asset status must always agree with the assignments table."""
    sessions = [admin_session(live) for _ in range(10)]

    def fire(i):
        s = sessions[i % 10]
        if i % 2 == 0:
            return s.post(f"{live}/api/assets/LAB-MCU-02/checkout",
                          json={"school_no": "220700003", "days": 1}).status_code
        return s.post(f"{live}/api/assets/LAB-MCU-02/checkin").status_code

    with ThreadPoolExecutor(10) as ex:
        statuses = list(ex.map(fire, range(100)))
    assert set(statuses) <= {200, 201, 409}
    import sqlite3
    conn = sqlite3.connect(app.config["DATABASE"])
    status = conn.execute("SELECT status FROM assets WHERE asset_code='LAB-MCU-02'").fetchone()[0]
    open_n = conn.execute("""SELECT COUNT(*) FROM assignments a JOIN assets s ON s.id=a.asset_id
                             WHERE s.asset_code='LAB-MCU-02' AND a.returned_at IS NULL""").fetchone()[0]
    conn.close()
    print(f"\nT15c: 201x{statuses.count(201)} 200x{statuses.count(200)} 409x{statuses.count(409)}; final={status}, open={open_n}")
    assert (status == "loaned") == (open_n == 1) and open_n in (0, 1)
