"""Verify an actual BulutLink instance over HTTP and print presentation evidence."""

import argparse
import base64
from datetime import datetime, timezone
from getpass import getpass
from http.cookies import SimpleCookie
import json
import secrets
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


TARGET_URL = "https://www.ankara.edu.tr"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(origin, path, expected, *, method="GET", payload=None, authorization=None, cookie=None):
    headers = {"User-Agent": "BulutLink-Demo/1.0"}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    if authorization:
        headers["Authorization"] = authorization
    if cookie:
        headers["Cookie"] = cookie
    req = Request(origin + path, data=body, headers=headers, method=method)
    try:
        response = build_opener(NoRedirect()).open(req, timeout=90)
    except HTTPError as exc:
        response = exc
    with response:
        if response.code != expected:
            raise ValueError(f"{method} {origin}{path}: beklenen {expected}, gelen {response.code}")
        return response.headers, response.read(2_000_000)


def origin_url(value):
    url = urlsplit(value)
    if (
        url.scheme not in {"http", "https"}
        or not url.hostname
        or url.username is not None
        or url.path not in {"", "/"}
        or url.query
        or url.fragment
    ):
        raise argparse.ArgumentTypeError("Yalnızca http(s)://sunucu[:port] biçimini kullanın.")
    return value.rstrip("/")


def verify(args):
    origin = args.url
    admin_origin = args.admin_url or origin
    authorization = None
    invite_cookie = None
    if args.mode != "Local" or args.invite:
        admin_url = urlsplit(admin_origin)
        if admin_url.scheme != "https" and admin_url.hostname not in LOOPBACK_HOSTS:
            raise ValueError("Davet anahtarı ve yönetim parolası için HTTPS ya da yerel SSH tüneli kullanın.")
        request(admin_origin, "/", 404)
        invite_token = getpass("BulutLink davet anahtarı: ")
        headers, _ = request(
            admin_origin, "/api/invite", 204, method="POST", authorization=f"Bearer {invite_token}"
        )
        cookie = SimpleCookie(headers["Set-Cookie"])
        invite_cookie = cookie["bulutlink_invite"].OutputString(attrs=[])
    if args.mode != "Local":
        password = getpass("BulutLink yönetim parolası: ")
        authorization = "Basic " + base64.b64encode(f"bulutlink:{password}".encode()).decode()

    _, content = request(origin, "/api/ready", 200)
    readiness = json.loads(content)
    if readiness != {"status": "ok", "deployment_mode": args.mode}:
        raise ValueError(f"Beklenen ortam {args.mode}, gelen yanıt {readiness}")

    admin = {"authorization": authorization, "cookie": invite_cookie}
    if authorization:
        request(admin_origin, "/api/health", 401, cookie=invite_cookie)
    _, content = request(admin_origin, "/api/health", 200, **admin)
    health = json.loads(content)
    if args.mode != "Local" and health["database_engine"] != "PostgreSQL":
        raise ValueError("Bulut demosu için PostgreSQL yanıtı bekleniyor.")
    request(admin_origin, "/", 200, **admin)

    alias = f"ymh437-{secrets.token_hex(5)}"
    path = f"/api/links/{alias}"
    _, content = request(
        admin_origin,
        "/api/links",
        201,
        method="POST",
        payload={"original_url": TARGET_URL, "custom_alias": alias, "title": "YMH437 BulutLink demosu"},
        **admin,
    )
    completed = False
    try:
        link = json.loads(content)
        short_path = f"/{alias}"
        qr_path = f"/qr/{alias}.png"
        if link["short_url"] != origin + short_path or link["qr_url"] != origin + qr_path:
            raise ValueError("API'nin ürettiği kısa link ve QR adresi genel erişim adresiyle eşleşmiyor.")
        demo_origin = admin_origin if invite_cookie else origin
        if invite_cookie:
            request(origin, qr_path, 404)
            request(origin, short_path, 404)
        headers, png = request(demo_origin, qr_path, 200, cookie=invite_cookie)
        if headers.get_content_type() != "image/png" or not png.startswith(PNG_SIGNATURE):
            raise ValueError("QR ucu geçerli bir PNG yanıtı vermedi.")
        headers, _ = request(demo_origin, short_path, 302, cookie=invite_cookie)
        if headers.get("Location") != TARGET_URL:
            raise ValueError("Yönlendirme yanlış hedefe gidiyor.")
        _, content = request(admin_origin, path, 200, **admin)
        analytics = json.loads(content)
        if analytics["total_clicks"] < 1 or analytics["link"]["click_count"] != analytics["total_clicks"]:
            raise ValueError("Yönlendirme tıklama analitiğinde görülmedi.")
        completed = True
    finally:
        if not completed or not args.keep:
            try:
                request(admin_origin, path, 204, method="DELETE", **admin)
            except (URLError, ValueError) as error:
                if completed:
                    raise
                print(f"Deneme bağlantısı temizlenemedi: {error}", file=sys.stderr)

    return {
        "verified_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "public_url": origin,
        "deployment_mode": readiness["deployment_mode"],
        "cloud_provider": health["cloud_provider"],
        "instance_spec": health["instance_spec"],
        "python_version": health["python_version"],
        "database_engine": health["database_engine"],
        "storage_dir": health["storage_dir"],
        "observed": {
            "GET /api/ready": {"status_code": 200, "body": readiness},
            "POST /api/links": {"status_code": 201, "short_url": origin + short_path},
            f"GET {qr_path}": {"status_code": 200, "content_type": "image/png", "bytes": len(png)},
            f"GET {short_path}": {"status_code": 302, "location": TARGET_URL},
            f"GET {path}": {"status_code": 200, "total_clicks": analytics["total_clicks"]},
        },
        "demo_requires_invite": bool(invite_cookie),
        "public_demo_url": origin + short_path if args.keep else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", type=origin_url, help="Uygulamanın genel erişim adresi")
    parser.add_argument("--mode", required=True, choices=("Local", "IaaS", "PaaS"))
    parser.add_argument("--admin-url", type=origin_url, help="Gerekirse yerel SSH tüneli adresi")
    parser.add_argument("--invite", action="store_true", help="Yerel kurulumda davet korumasını kullan")
    parser.add_argument("--keep", action="store_true", help="Sunumda kullanılacak örnek bağlantıyı sakla")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args), indent=2, ensure_ascii=False))
    except (OSError, KeyError, URLError, ValueError) as error:
        parser.exit(1, f"Doğrulama başarısız: {error}\n")


if __name__ == "__main__":
    main()
