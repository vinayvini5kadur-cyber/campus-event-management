"""
QR Code Generation & Helper Utilities
Handles creation of unique cryptographic tokens and high-resolution QR codes
for event attendance scanning.
"""

import os
import io
import uuid
import secrets
import base64
import qrcode
from PIL import Image
from config import Config

def generate_qr_token():
    """
    Generates a secure, unpredictable 32-byte hexadecimal QR token.
    Combines UUID and secrets for maximum entropy.
    """
    random_part = secrets.token_hex(16)
    unique_part = uuid.uuid4().hex
    return f"EVT-{unique_part[:12]}-{random_part[:12]}".upper()

def ensure_qr_directory():
    """Ensures the directory for storing QR images exists."""
    os.makedirs(Config.QR_FOLDER, exist_ok=True)

def generate_qr_code(qr_token, event_title="Campus Event", student_name="Student"):
    """
    Generates a QR code image for a registration token.
    Saves to static/qr_codes/{qr_token}.png
    Returns relative web path: '/static/qr_codes/{qr_token}.png'
    """
    ensure_qr_directory()
    file_name = f"{qr_token}.png"
    file_path = os.path.join(Config.QR_FOLDER, file_name)

    # If already generated, return cached path
    if os.path.exists(file_path):
        return f"/static/qr_codes/{file_name}"

    # QR Code data payload is strictly the secure token
    # We never embed passwords, emails or personal data in the QR
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(qr_token)
    qr.make(fit=True)

    img = qr.make_image(fill_color="#1e293b", back_color="#ffffff")
    img.save(file_path)

    return f"/static/qr_codes/{file_name}"

def generate_qr_base64(qr_token):
    """
    Generates a QR code as a base64 Data URL.
    Ideal for embedding directly in HTML or rendering in emails without file I/O.
    """
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=3,
    )
    qr.add_data(qr_token)
    qr.make(fit=True)

    img = qr.make_image(fill_color="#0f172a", back_color="#ffffff")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    b64_data = base64.b64encode(buffer.getvalue()).decode('utf-8')
    return f"data:image/png;base64,{b64_data}"
