from contextlib import asynccontextmanager
import hmac
from pathlib import Path
import platform
import secrets
import socket
import time

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, text, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db, init_db
from app.models import ClickEvent, ShortURL
from app.schemas import (
    ClickEventResponse,
    HealthResponse,
    LinkAnalyticsResponse,
    ShortenRequest,
    ShortURLResponse,
)
from app.services import (
    RESERVED_CODES,
    build_analytics,
    classify_device,
    generate_qr_image,
    generate_short_code,
    get_storage_metrics,
    normalize_url,
)

START_TIME = time.time()
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
admin_auth = HTTPBasic(auto_error=False)
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
INVITE_PATH = "/api/invite"
INVITE_COOKIE = "bulutlink_invite"
INVITE_SESSION_SECONDS = 8 * 60 * 60
NO_STORE = {"Cache-Control": "no-store"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.validate_deployment()
    init_db()
    settings.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    title="BulutLink — Kısa Link, QR Kod & Tıklama Analitiği",
    description="YMH437 Bulut Bilişim Dönem Projesi (IaaS & PaaS Karşılaştırmalı Bulut Uygulaması)",
    version="1.0.0",
    lifespan=lifespan,
)

if settings.DEPLOYMENT_MODE not in {"IaaS", "PaaS"}:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _secure_access(request: Request) -> bool:
    return request.url.scheme == "https" or settings.ON_RENDER or (
        request.url.hostname in LOOPBACK_HOSTS
        and request.client is not None
        and request.client.host in LOOPBACK_HOSTS
    )


def _invite_signature(expiry: str) -> str:
    message = f"bulutlink-invite-session:{expiry}".encode()
    return hmac.digest(settings.INVITE_TOKEN.encode(), message, "sha256").hex()


def _has_invite_session(request: Request) -> bool:
    expiry, _, signature = request.cookies.get(INVITE_COOKIE, "").partition(".")
    return (
        len(expiry) <= 12 and expiry.isascii() and expiry.isdecimal()
        and int(expiry) > time.time() and signature.isascii()
        and hmac.compare_digest(signature, _invite_signature(expiry))
    )


@app.middleware("http")
async def restrict_app(request: Request, call_next):
    path = request.scope["path"]
    if not settings.INVITE_TOKEN or path in {INVITE_PATH, "/api/ready"}:
        return await call_next(request)
    if not _secure_access(request) or not _has_invite_session(request):
        return Response(status_code=404, headers=NO_STORE)
    response = await call_next(request)
    response.headers.update(NO_STORE)
    return response


@app.get(INVITE_PATH, include_in_schema=False)
def invite_page(request: Request):
    if not settings.INVITE_TOKEN or not _secure_access(request):
        return Response(status_code=404, headers=NO_STORE)
    return FileResponse(
        STATIC_DIR / "invite.html",
        headers={
            **NO_STORE,
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'unsafe-inline'; connect-src 'self'; "
                "base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
            ),
        },
    )


@app.post(INVITE_PATH, include_in_schema=False)
def accept_invite(request: Request):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if not (
        settings.INVITE_TOKEN and _secure_access(request) and scheme.lower() == "bearer"
        and token.isascii() and hmac.compare_digest(token, settings.INVITE_TOKEN)
    ):
        return Response(status_code=404, headers=NO_STORE)
    expiry = str(int(time.time()) + INVITE_SESSION_SECONDS)
    response = Response(status_code=204, headers=NO_STORE)
    response.set_cookie(
        INVITE_COOKIE, f"{expiry}.{_invite_signature(expiry)}", max_age=INVITE_SESSION_SECONDS,
        secure=request.url.scheme == "https" or settings.ON_RENDER, httponly=True, samesite="lax",
    )
    return response


def require_admin(
    request: Request,
    credentials: HTTPBasicCredentials | None = Depends(admin_auth),
) -> None:
    if not settings.ADMIN_PASSWORD:
        return
    if not _secure_access(request):
        raise HTTPException(status_code=403, detail="Yönetim için HTTPS veya SSH tüneli kullanın.")
    if credentials and (
        secrets.compare_digest(credentials.username, "bulutlink")
        and secrets.compare_digest(credentials.password, settings.ADMIN_PASSWORD)
    ):
        return
    raise HTTPException(
        status_code=401,
        detail="Yönetim hesabıyla oturum açın.",
        headers={"WWW-Authenticate": 'Basic realm="BulutLink"'},
    )


def _base_url(request: Request) -> str:
    return settings.BASE_URL or str(request.base_url).rstrip("/")


def _client_ip(request: Request) -> str:
    if request.client:
        return request.client.host[:64]
    return "unknown"


def _to_response(item: ShortURL, base_url: str) -> ShortURLResponse:
    return ShortURLResponse(
        id=item.id,
        short_code=item.short_code,
        short_url=f"{base_url}/{item.short_code}",
        qr_url=f"{base_url}/qr/{item.short_code}.png",
        analytics_url=f"{base_url}/api/links/{item.short_code}",
        original_url=item.original_url,
        title=item.title,
        click_count=item.click_count,
        created_at=item.created_at,
    )


@app.get("/", include_in_schema=False, dependencies=[Depends(require_admin)])
def serve_index():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {"message": "BulutLink API çalışıyor. Dokümantasyon için /docs adresini ziyaret edin."}


@app.get("/api/ready", tags=["Sistem"])
def readiness_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Veritabanı hazır değil.") from exc
    return {"status": "ok", "deployment_mode": settings.DEPLOYMENT_MODE}


@app.get("/api/health", response_model=HealthResponse, tags=["Sistem"], dependencies=[Depends(require_admin)])
def health_check(db: Session = Depends(get_db)):
    total_links = db.query(func.count(ShortURL.id)).scalar() or 0
    total_clicks = db.query(func.count(ClickEvent.id)).scalar() or 0
    qr_count, storage_kb = get_storage_metrics()

    return HealthResponse(
        status="ok",
        app_name=settings.APP_NAME,
        deployment_mode=settings.DEPLOYMENT_MODE,
        cloud_provider=settings.CLOUD_PROVIDER,
        instance_spec=settings.INSTANCE_SPEC,
        database_engine=settings.DATABASE_ENGINE,
        storage_dir=str(settings.STORAGE_DIR),
        qr_files_count=qr_count,
        storage_used_kb=storage_kb,
        total_links=total_links,
        total_clicks=total_clicks,
        hostname=socket.gethostname(),
        python_version=platform.python_version(),
        uptime_seconds=int(time.time() - START_TIME),
    )


@app.post(
    "/api/links",
    response_model=ShortURLResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Linkler"],
    dependencies=[Depends(require_admin)],
)
def create_short_link(
    payload: ShortenRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    try:
        normalized = normalize_url(payload.original_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if payload.custom_alias:
        code = payload.custom_alias.strip()
        if code.lower() in RESERVED_CODES:
            raise HTTPException(status_code=400, detail="Bu kısa kod sistem tarafından ayrılmıştır.")
        existing = db.query(ShortURL).filter(ShortURL.short_code == code).first()
        if existing:
            raise HTTPException(status_code=409, detail="Bu kısa kod zaten kullanılıyor.")
    else:
        code = generate_short_code(db)

    base_url = _base_url(request)
    short_url_full = f"{base_url}/{code}"
    qr_filename = f"{code}.png"
    item = ShortURL(
        short_code=code,
        original_url=normalized,
        title=(payload.title or "").strip() or None,
        qr_filename=qr_filename,
        click_count=0,
    )
    db.add(item)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if db.query(ShortURL.id).filter(ShortURL.short_code == code).first():
            raise HTTPException(status_code=409, detail="Bu kısa kod zaten kullanılıyor.") from exc
        raise
    generate_qr_image(short_url_full, qr_filename)
    db.commit()
    db.refresh(item)
    return _to_response(item, base_url)


@app.get("/api/links", response_model=list[ShortURLResponse], tags=["Linkler"], dependencies=[Depends(require_admin)])
def list_short_links(
    request: Request,
    q: str | None = Query(default=None, description="Kısa kod, başlık veya URL içinde ara"),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(ShortURL)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(
            (ShortURL.short_code.ilike(pattern))
            | (ShortURL.original_url.ilike(pattern))
            | (ShortURL.title.ilike(pattern))
        )
    items = query.order_by(ShortURL.created_at.desc()).limit(limit).all()
    base_url = _base_url(request)
    return [_to_response(item, base_url) for item in items]


@app.get("/api/links/{short_code}", response_model=LinkAnalyticsResponse, tags=["Analitik"], dependencies=[Depends(require_admin)])
def get_link_analytics(
    short_code: str,
    request: Request,
    db: Session = Depends(get_db),
):
    item = db.query(ShortURL).filter(ShortURL.short_code == short_code).first()
    if not item:
        raise HTTPException(status_code=404, detail="Kısa link bulunamadı.")

    clicks = (
        db.query(ClickEvent)
        .filter(ClickEvent.short_url_id == item.id)
        .order_by(ClickEvent.clicked_at.desc())
        .all()
    )
    summary = build_analytics(clicks)
    base_url = _base_url(request)

    return LinkAnalyticsResponse(
        link=_to_response(item, base_url),
        total_clicks=summary["total_clicks"],
        unique_visitors=summary["unique_visitors"],
        daily_clicks=summary["daily_clicks"],
        device_breakdown=summary["device_breakdown"],
        recent_clicks=[
            ClickEventResponse(
                id=c.id,
                clicked_at=c.clicked_at,
                ip_address=c.ip_address,
                device_type=c.device_type,
                referer=c.referer,
                user_agent=c.user_agent,
            )
            for c in clicks[:15]
        ],
    )


@app.delete("/api/links/{short_code}", status_code=status.HTTP_204_NO_CONTENT, tags=["Linkler"], dependencies=[Depends(require_admin)])
def delete_short_link(short_code: str, db: Session = Depends(get_db)):
    item = db.query(ShortURL).filter(ShortURL.short_code == short_code).first()
    if not item:
        raise HTTPException(status_code=404, detail="Kısa link bulunamadı.")

    qr_path = settings.STORAGE_DIR / item.qr_filename
    if qr_path.exists():
        qr_path.unlink(missing_ok=True)

    db.delete(item)
    db.commit()
    return None


@app.get("/qr/{short_code}.png", tags=["QR Kod"])
def get_qr_code(
    short_code: str,
    request: Request,
    download: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    item = db.query(ShortURL).filter(ShortURL.short_code == short_code).first()
    if not item:
        raise HTTPException(status_code=404, detail="QR kod bulunamadı.")

    qr_path = settings.STORAGE_DIR / item.qr_filename
    if not qr_path.exists():
        # Ephemeral PaaS dosya sistemlerinde QR dosyası silindiyse otomatik yeniden üret
        base_url = _base_url(request)
        generate_qr_image(f"{base_url}/{item.short_code}", item.qr_filename)

    headers = {}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="bulutlink-{short_code}.png"'

    return FileResponse(qr_path, media_type="image/png", headers=headers)


@app.get("/{short_code}", include_in_schema=False)
def redirect_short_link(short_code: str, request: Request, db: Session = Depends(get_db)):
    item = db.query(ShortURL).filter(ShortURL.short_code == short_code).first()
    if not item:
        raise HTTPException(status_code=404, detail="Kısa link bulunamadı.")

    original_url = item.original_url
    updated = db.execute(
        update(ShortURL)
        .where(ShortURL.id == item.id)
        .values(click_count=ShortURL.click_count + 1)
    )
    if updated.rowcount == 0:
        raise HTTPException(status_code=404, detail="Kısa link bulunamadı.")

    user_agent = (request.headers.get("user-agent") or "").replace("\x00", "")[:300]
    referer = (request.headers.get("referer") or "").replace("\x00", "")[:300] or None
    event = ClickEvent(
        short_url_id=item.id,
        ip_address=_client_ip(request),
        user_agent=user_agent or None,
        referer=referer,
        device_type=classify_device(user_agent),
    )
    db.add(event)
    db.commit()

    return RedirectResponse(url=original_url, status_code=status.HTTP_302_FOUND)
