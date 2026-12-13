#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_DIR=/opt/bulutlink
CONFIG_DIR=/etc/bulutlink
STORAGE_MOUNT=/mnt/storage
PG_SOCKET_DIR=/var/run/postgresql
NGINX_SITE=/etc/nginx/sites-available/bulutlink
export DEBIAN_FRONTEND=noninteractive

# --- Ön kontroller ---
if (( EUID != 0 )); then
  echo "Kurulum betiğini sudo ile çalıştırın." >&2
  exit 1
fi
if [[ ${BASE_URL:-} =~ ^https?://[a-zA-Z0-9.-]+/?$ ]]; then
  BASE_URL="${BASE_URL%/}"
else
  echo "BASE_URL, VM'nin genel HTTP veya HTTPS adresi olmalıdır." >&2
  exit 1
fi
public_host="${BASE_URL#*://}"
if [[ "$BASE_URL" == https://* && ! "$public_host" =~ [a-zA-Z] ]]; then
  echo "HTTPS için BASE_URL değerini IP ile değil, VM'nin alan adıyla ayarlayın." >&2
  exit 1
fi
if ! mountpoint -q "$STORAGE_MOUNT"; then
  echo "Önce ek Azure Managed Disk'i $STORAGE_MOUNT dizinine bağlayın." >&2
  exit 1
fi

# --- 1. Yazılım yığını: Python, Nginx, PostgreSQL ---
apt-get update
apt-get install -y --no-install-recommends python3 python3-venv nginx postgresql curl openssl
if [[ "$BASE_URL" == https://* ]]; then
  apt-get install -y --no-install-recommends certbot python3-certbot-nginx
fi

# --- 2. Uygulama kullanıcısı, QR klasörü ve veritabanı ---
if ! id bulutlink >/dev/null 2>&1; then
  useradd --system --no-create-home --shell /usr/sbin/nologin --user-group bulutlink
fi
install -d -m 0750 -o bulutlink -g bulutlink "$STORAGE_MOUNT/qr"
systemctl enable --now postgresql
runuser -u postgres -- psql -X -h "$PG_SOCKET_DIR" -v ON_ERROR_STOP=1 -d postgres <<'SQL'
SELECT 'CREATE ROLE bulutlink LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'bulutlink')
\gexec
SELECT 'CREATE DATABASE bulutlink OWNER bulutlink'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'bulutlink')
\gexec
SQL
runuser -u bulutlink -- psql -X -h "$PG_SOCKET_DIR" -v ON_ERROR_STOP=1 -d bulutlink -c 'SELECT 1;'

# --- 3. Uygulama kodu ve Python paketleri ---
install -d -m 0755 "$APP_DIR" "$APP_DIR/app" "$APP_DIR/static"
install -m 0644 "$SOURCE_DIR"/app/*.py "$APP_DIR/app/"
install -m 0644 "$SOURCE_DIR"/static/* "$APP_DIR/static/"
install -m 0644 "$SOURCE_DIR/requirements.txt" "$APP_DIR/requirements.txt"
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/python" -m pip install -r "$APP_DIR/requirements.txt"

# --- 4. Ayarlar (yönetim parolası yalnızca ilk kurulumda üretilir) ---
install -d -m 0700 "$CONFIG_DIR"
umask 077
if [[ ! -s "$CONFIG_DIR/admin-password" ]]; then
  openssl rand -hex 24 > "$CONFIG_DIR/admin-password"
fi
cat > "$CONFIG_DIR/bulutlink.env" <<EOF
DEPLOYMENT_MODE=IaaS
CLOUD_PROVIDER="Microsoft Azure VM"
INSTANCE_SPEC="${INSTANCE_SPEC:-Ubuntu 24.04 LTS / Azure VM / Managed Disk}"
BASE_URL=$BASE_URL
STORAGE_DIR=$STORAGE_MOUNT/qr
DATABASE_URL=postgresql:///bulutlink?host=$PG_SOCKET_DIR
ADMIN_PASSWORD=$(cat "$CONFIG_DIR/admin-password")
EOF
umask 022

# --- 5. systemd servisi ---
install -m 0644 "$SOURCE_DIR/deploy/iaas/bulutlink.service" /etc/systemd/system/bulutlink.service
systemctl daemon-reload
systemctl enable bulutlink
systemctl restart bulutlink

# --- 6. Nginx ve HTTPS ---
# Aynı alan adıyla tekrar çalıştırılırsa Certbot'un eklediği HTTPS ayarları korunur.
if ! grep -qsF "server_name $public_host;" "$NGINX_SITE"; then
  sed "s/server_name _;/server_name $public_host;/" "$SOURCE_DIR/deploy/iaas/nginx.conf" > "$NGINX_SITE"
fi
ln -sfn "$NGINX_SITE" /etc/nginx/sites-enabled/bulutlink
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl enable --now nginx
systemctl reload nginx
curl --fail --silent --show-error --retry 8 --retry-delay 1 --retry-connrefused http://127.0.0.1:8000/api/ready
echo
if [[ "$BASE_URL" == https://* ]]; then
  if [[ -n ${CERTBOT_EMAIL:-} ]]; then
    account=(--email "$CERTBOT_EMAIL")
  else
    account=(--register-unsafely-without-email)
  fi
  certbot --nginx --non-interactive --agree-tos "${account[@]}" --redirect --keep-until-expiring -d "$public_host"
  curl --fail --silent --show-error --max-time 20 --noproxy '*' \
    --resolve "$public_host:443:127.0.0.1" "$BASE_URL/api/ready"
  echo
fi

echo "Uygulama: $BASE_URL"
echo "Panel:    $BASE_URL/panel (kullanıcı: bulutlink)"
echo "Parola:   sudo cat $CONFIG_DIR/admin-password"
