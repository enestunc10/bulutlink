#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_DIR=/opt/bulutlink
CONFIG_DIR=/etc/bulutlink
STORAGE_MOUNT=/mnt/storage
PG_SOCKET_DIR=/var/run/postgresql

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
if ! mountpoint -q "$STORAGE_MOUNT"; then
  echo "Önce ek Azure Managed Disk'i $STORAGE_MOUNT dizinine bağlayın." >&2
  exit 1
fi

apt-get update
apt-get install -y --no-install-recommends python3 python3-venv nginx postgresql curl openssl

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

install -d -m 0755 "$APP_DIR" "$APP_DIR/app" "$APP_DIR/static"
install -m 0644 "$SOURCE_DIR"/app/*.py "$APP_DIR/app/"
install -m 0644 "$SOURCE_DIR"/static/* "$APP_DIR/static/"
install -m 0644 "$SOURCE_DIR/requirements.txt" "$APP_DIR/requirements.txt"
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/python" -m pip install -r "$APP_DIR/requirements.txt"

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

install -m 0644 "$SOURCE_DIR/deploy/iaas/bulutlink.service" /etc/systemd/system/bulutlink.service
systemctl daemon-reload
systemctl enable bulutlink
systemctl restart bulutlink

NGINX_SITE=/etc/nginx/sites-available/bulutlink
public_host="${BASE_URL#*://}"
if [[ ! -f "$NGINX_SITE" ]]; then
  sed "s/server_name _;/server_name $public_host;/" "$SOURCE_DIR/deploy/iaas/nginx.conf" > "$NGINX_SITE"
fi
ln -sfn "$NGINX_SITE" /etc/nginx/sites-enabled/bulutlink
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl enable --now nginx
systemctl reload nginx

curl --fail --silent --show-error --retry 8 --retry-delay 1 --retry-connrefused http://127.0.0.1:8000/api/ready
echo
echo "VM: $BASE_URL | Yönetim kullanıcısı: bulutlink"
echo "Yönetim parolasını sunucuda sudo cat $CONFIG_DIR/admin-password ile görüntüleyin."
