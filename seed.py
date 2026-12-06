"""Create demo users and lab assets.

    python seed.py            (re-creates instance/inventory.db)

Demo accounts (development only, change before any real use):
    admin    school_no=ADMIN01    password=admin123
    student  school_no=220700001  password=student123
    student  school_no=220700002  password=student123
    student  school_no=220700003  password=student123
"""
import sqlite3
import sys
from pathlib import Path

from werkzeug.security import generate_password_hash

from app import create_app
from app.qr import new_token

USERS = [
    ("ADMIN01",   "Lab Coordinator", "admin",   "admin123"),
    ("220700001", "Test Student A",  "student", "student123"),
    ("220700002", "Test Student B",  "student", "student123"),
    ("220700003", "Test Student C",  "student", "student123"),
]
ASSETS = [
    ("LAB-OSC-01", "Digital Oscilloscope",       "Measurement",    "Electronics Lab, Cabinet A"),
    ("LAB-MCU-02", "Arduino Uno R3 Kit",          "Microcontroller", "Embedded Lab, Shelf 2"),
    ("LAB-PSU-03", "DC Bench Power Supply",       "Power",          "Electronics Lab, Bench 4"),
    ("LAB-DMM-04", "Digital Multimeter",          "Measurement",    "Electronics Lab, Cabinet A"),
    ("LAB-RPI-05", "Raspberry Pi 4 Model B",      "Single-board PC", "Embedded Lab, Shelf 1"),
    ("LAB-CAM-06", "USB Document Camera",         "Peripheral",     "Room B-204"),
]


def seed(app, fresh=True):
    path = Path(app.config["DATABASE"])
    if fresh and path.exists():
        for suffix in ("", "-wal", "-shm"):
            Path(str(path) + suffix).unlink(missing_ok=True)
        from app.db import init_db
        init_db(str(path))
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    for school_no, name, role, pw in USERS:
        conn.execute("INSERT INTO users (school_no, full_name, role, password_hash) VALUES (?,?,?,?)",
                     (school_no, name, role, generate_password_hash(pw)))
    admin_id = conn.execute("SELECT id FROM users WHERE role='admin'").fetchone()[0]
    for code, name, cat, loc in ASSETS:
        conn.execute("""INSERT INTO assets (asset_code, name, category, location, qr_token, created_by)
                        VALUES (?,?,?,?,?,?)""", (code, name, cat, loc, new_token(), admin_id))
    conn.commit()
    conn.close()


if __name__ == "__main__":
    application = create_app()
    seed(application)
    print(f"Seeded {len(USERS)} users and {len(ASSETS)} assets into {application.config['DATABASE']}")
    sys.exit(0)
