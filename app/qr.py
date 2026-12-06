"""QR payload format and image generation.

Payload printed on each label:   <PUBLIC_BASE_URL>/a/<qr_token>

* qr_token is 16 random bytes (22 URL-safe characters). It is not derived
  from the asset code or the row id, so labels cannot be guessed or forged
  by counting.
* The scanner only cares about the "/a/<token>" part. If the server IP
  changes (DHCP drift, see Report #2 risk table), the in-app scanner keeps
  working with already printed labels.
"""
import io
import re
import secrets

import qrcode

TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{22}$")
PAYLOAD_RE = re.compile(r"/a/([A-Za-z0-9_-]{22})/?$")


def new_token():
    return secrets.token_urlsafe(16)


def payload_for(base_url, token):
    return f"{base_url.rstrip('/')}/a/{token}"


def extract_token(text):
    """Return the token inside a scanned string, or None if it is not ours."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    if TOKEN_RE.match(text):
        return text
    m = PAYLOAD_RE.search(text)
    return m.group(1) if m else None


def png_bytes(data, box_size=10):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,
                       box_size=box_size, border=4)
    qr.add_data(data)
    qr.make(fit=True)
    buf = io.BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(buf, "PNG")
    buf.seek(0)
    return buf
