import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent


def _resolve_storage_dir() -> Path:
    raw = os.getenv("STORAGE_DIR", str(BASE_DIR / "storage" / "qr")).strip()
    path = Path(raw)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _normalize_database_url(url: str) -> str:
    """Normalize PostgreSQL URLs from PaaS providers (Render/Railway/Heroku) for psycopg v3."""
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


class Settings:
    APP_NAME: str = os.getenv("APP_NAME", "BulutLink")
    DEPLOYMENT_MODE: str = os.getenv("DEPLOYMENT_MODE", "Local")  # IaaS | PaaS | Local
    CLOUD_PROVIDER: str = os.getenv("CLOUD_PROVIDER", "Yerel Geliştirme")
    INSTANCE_SPEC: str = os.getenv("INSTANCE_SPEC", "Yerel Makine")
    BASE_URL: str = (os.getenv("BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "")
    INVITE_TOKEN: str = os.getenv("INVITE_TOKEN", "")
    ON_RENDER: bool = os.getenv("RENDER") == "true"
    STORAGE_DIR: Path = _resolve_storage_dir()

    _raw_db_url: str = os.getenv("DATABASE_URL", "").strip()
    if _raw_db_url:
        DATABASE_URL: str = _normalize_database_url(_raw_db_url)
        DATABASE_ENGINE: str = (
            "PostgreSQL" if DATABASE_URL.startswith(("postgresql://", "postgresql+"))
            else "SQLite" if DATABASE_URL.startswith(("sqlite:", "sqlite+"))
            else "Özel SQL"
        )
    else:
        _sqlite_path = BASE_DIR / "storage" / "bulutlink.db"
        _sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        DATABASE_URL: str = f"sqlite:///{_sqlite_path.as_posix()}"
        DATABASE_ENGINE: str = "SQLite"

    def validate_deployment(self) -> None:
        if (self.INVITE_TOKEN or self.DEPLOYMENT_MODE in {"IaaS", "PaaS"}) and not re.fullmatch(
            r"[A-Za-z0-9_+/-]{32,128}={0,2}", self.INVITE_TOKEN
        ):
            raise RuntimeError("INVITE_TOKEN sunucuda üretilmiş en az 32 karakterlik bir anahtar olmalıdır.")
        if self.DEPLOYMENT_MODE not in {"IaaS", "PaaS"}:
            return
        url = urlsplit(self.BASE_URL)
        if url.scheme not in {"http", "https"} or not url.hostname or (
            url.username or url.password or url.path or url.query or url.fragment
        ):
            raise RuntimeError("Bulut dağıtımında BASE_URL geçerli bir erişim adresi olmalıdır.")
        if self.DATABASE_ENGINE != "PostgreSQL":
            raise RuntimeError("Bulut dağıtımında PostgreSQL DATABASE_URL ayarlanmalıdır.")
        if len(self.ADMIN_PASSWORD) < 24 or not self.ADMIN_PASSWORD.isascii():
            raise RuntimeError("Bulut dağıtımında ADMIN_PASSWORD en az 24 ASCII karakter olmalıdır.")


settings = Settings()
