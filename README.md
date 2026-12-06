# QR Code-Enabled Smart Asset and Assignment Tracking System

CEN 401 Graduation Project I – Maltepe University
Student: Enes Ali Gundogdu (220704039) · Advisor: Prof. Dr. Asaf Varol

A web application for lab equipment loans. Every asset gets its own QR label;
a lab coordinator scans the label with a laptop or phone camera in the browser
and checks the item out to (or back in from) a student. Every scan, loan,
return and refused action is written to an audit log.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
brew install zbar            # macOS, only needed for the tests (pyzbar)
python seed.py               # demo users + 6 lab assets
python run.py                # http://127.0.0.1:5000  (laptop webcam works on localhost)
python run.py --lan          # https://<LAN-IP>:5000  (phones on the same Wi-Fi)
```

Demo accounts (development only):

| role    | school no | password   |
|---------|-----------|------------|
| admin   | ADMIN01   | admin123   |
| student | 220700001 | student123 |
| student | 220700002 | student123 |

## Tests and evidence

```bash
pytest -v                                  # T01–T15 (30 test cases)
python scripts/capture_evidence.py         # T16 end-to-end browser test + screenshots
python scripts/qr_decode_experiment.py     # Experiment E1 (label decode reliability)
python scripts/make_figures.py             # ERD, architecture, flow, E1 chart, data dictionary
```

Outputs go to `evidence/` and `docs/`.

## Layout

```
app/
  schema.sql     database schema v3 (foreign keys, one-open-loan index)
  db.py          connection setup (FK on, WAL, busy_timeout), audit()
  auth.py        login/logout, @login_required, @role_required, CSRF
  qr.py          token generation, payload format, PNG rendering
  views.py       pages + JSON API (assets, scan, checkout, checkin, history)
  templates/     Jinja2 pages
  static/        scan.js, app.js, style.css, vendor/html5-qrcode.min.js
tests/           pytest suite
scripts/         evidence capture, experiment, figure generation
docs/            diagrams and data dictionary
```

## API

| method | path | role | purpose |
|---|---|---|---|
| GET  | /api/assets | any | list assets |
| POST | /api/assets | admin | register asset (gets a new random QR token) |
| GET  | /api/assets/&lt;code&gt; | any | one asset |
| GET  | /api/qr/&lt;code&gt; | admin | label PNG |
| GET  | /api/scan?data=… | any | resolve scanned text → asset (400 foreign QR, 404 unknown token) |
| POST | /api/assets/&lt;code&gt;/checkout | admin | {school_no, days} → 201 / 409 if not available |
| POST | /api/assets/&lt;code&gt;/checkin | admin | close open loan → 200 / 409 |
| GET  | /api/assets/&lt;code&gt;/history | admin | loan history with users |
| GET  | /api/me/assignments | any | own loans |

All POST requests need the `X-CSRF-Token` header (value from the page's meta tag).
