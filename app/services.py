from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets
import string
import re
from tempfile import NamedTemporaryFile
from urllib.parse import urlparse

import qrcode
from sqlalchemy.orm import Session

from app.config import settings
from app.models import ClickEvent, ShortURL

ALPHABET = string.ascii_letters + string.digits
RESERVED_CODES = {
    "api",
    "docs",
    "redoc",
    "openapi.json",
    "qr",
    "static",
    "health",
    "panel",
    "favicon.ico",
}

# Public example shown on the welcome page
EXAMPLE_CODE = "ankara"
EXAMPLE_URL = "https://www.ankara.edu.tr"
EXAMPLE_TITLE = "Ankara Üniversitesi"


def normalize_url(raw_url: str) -> str:
    url = raw_url.strip()
    first_segment = re.split(r"[/?#]", url, maxsplit=1)[0]
    host, colon, port = first_segment.partition(":")
    if not colon or ("." in host and port.isdecimal()):
        url = "https://" + url
    parsed = urlparse(url)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or "." not in parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or "\\" in url
        or any(character.isspace() or ord(character) < 32 for character in url)
    ):
        raise ValueError("Geçerli bir URL giriniz (ör. https://ankara.edu.tr).")
    _ = parsed.port  # Reject malformed and out-of-range ports.
    return url


def generate_short_code(db: Session, length: int = 6) -> str:
    for _ in range(15):
        code = "".join(secrets.choice(ALPHABET) for _ in range(length))
        if code.lower() in RESERVED_CODES:
            continue
        exists = db.query(ShortURL).filter(ShortURL.short_code == code).first()
        if not exists:
            return code
    raise RuntimeError("Benzersiz kısa kod üretilemedi.")


def generate_qr_image(short_url: str, filename: str) -> Path:
    """Generate a high-contrast QR PNG and persist it to STORAGE_DIR."""
    settings.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    target = settings.STORAGE_DIR / filename

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=3,
    )
    qr.add_data(short_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="#ffffff")
    with NamedTemporaryFile(dir=settings.STORAGE_DIR, suffix=".tmp", delete=False) as temporary:
        staged = Path(temporary.name)
        try:
            img.save(temporary, format="PNG")
            temporary.close()
            staged.replace(target)
        finally:
            temporary.close()
            staged.unlink(missing_ok=True)
    return target


def ensure_example_link(db: Session) -> None:
    """Keep the welcome page example ready at startup without touching an existing link."""
    item = db.query(ShortURL).filter(ShortURL.short_code == EXAMPLE_CODE).first()
    if item is None:
        item = ShortURL(
            short_code=EXAMPLE_CODE,
            original_url=EXAMPLE_URL,
            title=EXAMPLE_TITLE,
            qr_filename=f"{EXAMPLE_CODE}.png",
        )
        db.add(item)
        db.commit()
    if settings.BASE_URL:
        # The public address may have changed since the PNG was written (http -> https).
        generate_qr_image(f"{settings.BASE_URL}/{EXAMPLE_CODE}", item.qr_filename)


def classify_device(user_agent: str | None) -> str:
    if not user_agent:
        return "Bilinmiyor"
    ua = user_agent.lower()
    if any(token in ua for token in ("bot", "crawler", "spider", "curl", "python", "postman", "httpie")):
        return "API / Bot"
    if any(token in ua for token in ("ipad", "tablet")):
        return "Tablet"
    if any(token in ua for token in ("mobile", "android", "iphone")):
        return "Mobil"
    return "Masaüstü"


def get_storage_metrics() -> tuple[int, float]:
    if not settings.STORAGE_DIR.exists():
        return 0, 0.0
    files = [f for f in settings.STORAGE_DIR.iterdir() if f.is_file() and f.suffix.lower() == ".png"]
    file_sizes = []
    for file in files:
        try:
            file_sizes.append(file.stat().st_size)
        except FileNotFoundError:
            continue
    return len(file_sizes), round(sum(file_sizes) / 1024, 2)


def build_analytics(clicks: list[ClickEvent]) -> dict:
    unique_ips = {c.ip_address for c in clicks if c.ip_address}

    today = datetime.now(timezone.utc).date()
    last_7_days = [(today - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    day_counts = Counter()
    for click in clicks:
        dt = click.clicked_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        day_str = dt.astimezone(timezone.utc).date().isoformat()
        day_counts[day_str] += 1

    daily_clicks = [{"date": d, "clicks": day_counts.get(d, 0)} for d in last_7_days]

    device_counts = Counter(c.device_type for c in clicks)
    device_breakdown = [
        {"device": device, "count": count}
        for device, count in device_counts.most_common()
    ]

    return {
        "total_clicks": len(clicks),
        "unique_visitors": len(unique_ips),
        "daily_clicks": daily_clicks,
        "device_breakdown": device_breakdown,
    }
