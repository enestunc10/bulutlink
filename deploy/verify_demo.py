"""Verify a running BulutLink instance over HTTP and print presentation evidence as JSON."""

import argparse
import base64
from datetime import datetime, timezone
from getpass import getpass
import json
import secrets
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


TARGET_URL = "https://www.ankara.edu.tr"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(origin, path, expected, *, method="GET", payload=None, authorization=None):
    headers = {"User-Agent": "BulutLink-Demo/1.0"}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    if authorization:
        headers["Authorization"] = authorization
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


def example_link(origin):
    _, content = request(origin, "/api/welcome", 200)
    welcome = json.loads(content)
    if not welcome["example"]:
        raise ValueError("Örnek link yok. Panelden 'ankara' koduyla yeni bir link oluşturun.")
    return welcome["cloud_provider"], welcome["example"]


def verify_public(origin, mode):
    """Everything a visitor can do without a password."""
    _, content = request(origin, "/api/ready", 200)
    ready = json.loads(content)
    if ready != {"status": "ok", "deployment_mode": mode}:
        raise ValueError(f"Beklenen ortam {mode}, gelen yanıt {ready}")
    request(origin, "/", 200)
    if mode != "Local":
        request(origin, "/panel", 401)

    provider, example = example_link(origin)
    short_path = f"/{example['short_code']}"
    qr_path = f"/qr{short_path}.png"
    if example["short_url"] != origin + short_path:
        raise ValueError(f"Kısa link {example['short_url']} bu adresi göstermiyor.")
    headers, png = request(origin, qr_path, 200)
    if headers.get_content_type() != "image/png" or not png.startswith(PNG_SIGNATURE):
        raise ValueError("QR ucu geçerli bir PNG yanıtı vermedi.")
    headers, _ = request(origin, short_path, 302)
    if headers.get("Location") != example["original_url"]:
        raise ValueError("Yönlendirme yanlış hedefe gidiyor.")
    _, after = example_link(origin)
    if after["click_count"] <= example["click_count"]:
        raise ValueError("Yönlendirme tıklama sayacında görülmedi.")

    return {
        "cloud_provider": provider,
        "demo_url": example["short_url"],
        "observed": {
            "GET /api/ready": {"status_code": 200, "body": ready},
            f"GET {qr_path}": {"status_code": 200, "content_type": "image/png", "bytes": len(png)},
            f"GET {short_path}": {"status_code": 302, "location": example["original_url"]},
            "click_count": {"before": example["click_count"], "after": after["click_count"]},
        },
    }


def verify_admin(origin, mode):
    """Create, use and delete a temporary link through the password-protected API."""
    if urlsplit(origin).scheme != "https" and urlsplit(origin).hostname not in LOOPBACK_HOSTS:
        raise ValueError("Yönetim parolası yalnızca HTTPS adresine gönderilir.")
    password = getpass("BulutLink yönetim parolası: ")
    admin = {"authorization": "Basic " + base64.b64encode(f"bulutlink:{password}".encode()).decode()}

    _, content = request(origin, "/api/health", 200, **admin)
    health = json.loads(content)
    if mode != "Local" and health["database_engine"] != "PostgreSQL":
        raise ValueError("Bulut demosu için PostgreSQL yanıtı bekleniyor.")
    alias = f"ymh437-{secrets.token_hex(5)}"
    path = f"/api/links/{alias}"
    payload = {"original_url": TARGET_URL, "custom_alias": alias, "title": "YMH437 BulutLink denemesi"}
    request(origin, "/api/links", 201, method="POST", payload=payload, **admin)
    try:
        request(origin, f"/{alias}", 302)
        _, content = request(origin, path, 200, **admin)
        if json.loads(content)["total_clicks"] != 1:
            raise ValueError("Yönlendirme tıklama analitiğinde görülmedi.")
    finally:
        request(origin, path, 204, method="DELETE", **admin)
    return {key: health[key] for key in ("instance_spec", "python_version", "database_engine", "storage_dir")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", type=origin_url, help="Uygulamanın genel erişim adresi")
    parser.add_argument("--mode", required=True, choices=("Local", "IaaS", "PaaS"))
    parser.add_argument("--admin", action="store_true", help="Parolalı paneli de dene (parolayı sorar)")
    args = parser.parse_args()
    try:
        evidence = {
            "verified_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "public_url": args.url,
            "deployment_mode": args.mode,
            **verify_public(args.url, args.mode),
        }
        if args.admin:
            evidence["admin"] = verify_admin(args.url, args.mode)
        print(json.dumps(evidence, indent=2, ensure_ascii=False))
    except (OSError, KeyError, URLError, ValueError) as error:
        parser.exit(1, f"Doğrulama başarısız: {error}\n")


if __name__ == "__main__":
    main()
