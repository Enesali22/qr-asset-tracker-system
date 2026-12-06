"""Start the development server.

    python run.py            -> http://127.0.0.1:5000  (laptop only)
    python run.py --lan      -> https://<LAN-IP>:5000  (phones on the same Wi-Fi)

Mobile browsers only allow camera access (getUserMedia) on HTTPS pages, so
the --lan mode serves a self-signed certificate. The phone shows a warning
once; accept it and the scanner works.
"""
import argparse
import os
import socket

from app import create_app


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--lan", action="store_true", help="serve HTTPS on the local network")
    p.add_argument("--port", type=int, default=5000)
    args = p.parse_args()

    if args.lan:
        ip = lan_ip()
        os.environ.setdefault("PUBLIC_BASE_URL", f"https://{ip}:{args.port}")
        app = create_app()
        print(f" * Open https://{ip}:{args.port} on your phone (same Wi-Fi)")
        app.run(host="0.0.0.0", port=args.port, ssl_context="adhoc")
    else:
        os.environ.setdefault("PUBLIC_BASE_URL", f"http://127.0.0.1:{args.port}")
        app = create_app()
        app.run(host="127.0.0.1", port=args.port)
