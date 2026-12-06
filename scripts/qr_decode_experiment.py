"""Experiment E1: how reliably can generated asset labels be decoded?

For N freshly generated labels (random tokens, the real payload format) the
PNG is degraded the way a camera image would be - downscaled, blurred and
noised - and then decoded with two independent open-source decoders:
OpenCV QRCodeDetector and ZBar (pyzbar). A decode counts as a success only
if the decoded text equals the original payload exactly.

    python scripts/qr_decode_experiment.py  -> evidence/qr_decode_experiment.csv
"""
import csv
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from pyzbar.pyzbar import decode as zbar_decode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import qr  # noqa: E402

N = 200
rng = np.random.default_rng(42)
SCALES = [1.0, 0.5, 0.35, 0.25, 0.18]          # 10 px/module -> 1.8 px/module
CONDITIONS = [("clean", 0, 0), ("blur", 3, 0), ("blur+noise", 3, 12)]


def degrade(img, scale, blur, noise):
    out = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale != 1 else img.copy()
    if blur:
        out = cv2.GaussianBlur(out, (blur, blur), 0)
    if noise:
        out = np.clip(out.astype(np.int16) + rng.normal(0, noise, out.shape), 0, 255).astype(np.uint8)
    return out


def opencv_ok(img, payload):
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    return text == payload


def zbar_ok(img, payload):
    res = zbar_decode(img)
    return any(r.data.decode() == payload for r in res)


def main():
    payloads = [qr.payload_for("https://192.168.1.110:5000", qr.new_token()) for _ in range(N)]
    images = [cv2.imdecode(np.frombuffer(qr.png_bytes(p).getvalue(), np.uint8), cv2.IMREAD_GRAYSCALE)
              for p in payloads]
    out = Path(__file__).resolve().parents[1] / "evidence" / "qr_decode_experiment.csv"
    out.parent.mkdir(exist_ok=True)
    rows = []
    for cond, blur, noise in CONDITIONS:
        for s in SCALES:
            ok_cv = ok_zb = 0
            t_cv = t_zb = 0.0
            for p, img in zip(payloads, images):
                d = degrade(img, s, blur, noise)
                t = time.perf_counter(); ok_cv += opencv_ok(d, p); t_cv += time.perf_counter() - t
                t = time.perf_counter(); ok_zb += zbar_ok(d, p);   t_zb += time.perf_counter() - t
            row = dict(condition=cond, px_per_module=round(10 * s, 1), n=N,
                       opencv_success=ok_cv, zbar_success=ok_zb,
                       opencv_rate=round(100 * ok_cv / N, 1), zbar_rate=round(100 * ok_zb / N, 1),
                       opencv_ms=round(1000 * t_cv / N, 2), zbar_ms=round(1000 * t_zb / N, 2))
            rows.append(row)
            print(row)
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    print("written", out)


if __name__ == "__main__":
    main()
