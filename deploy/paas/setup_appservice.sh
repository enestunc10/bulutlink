#!/usr/bin/env bash
# BulutLink'i Azure App Service'te yayınlar. Azure CLI ile oturum açılmış bir bilgisayarda çalıştırılır.
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash /home/qr yolunu Windows yoluna çevirmesin

APP_NAME="${APP_NAME:?APP_NAME verin. Adres https://APP_NAME.azurewebsites.net olur.}"
LOCATION="${LOCATION:-polandcentral}"
GROUP=bulutlink-paas-rg
REPO_URL=https://github.com/enestunc10/bulutlink
DB_SERVER="$APP_NAME-pg"

random_secret() { openssl rand -hex 24 | tr -d '\r\n'; }

# --- 1. Yönetilen PostgreSQL: kurulum, yama ve yedekleme Azure'da ---
az group create --name "$GROUP" --location "$LOCATION" --output none
db_password="$(random_secret)"
az postgres flexible-server create --resource-group "$GROUP" --name "$DB_SERVER" --location "$LOCATION" \
  --version 16 --tier Burstable --sku-name Standard_B1ms --storage-size 32 \
  --admin-user bulutlink --admin-password "$db_password" \
  --public-access 0.0.0.0 --yes --output none
az postgres flexible-server wait --resource-group "$GROUP" --name "$DB_SERVER" --custom "state=='Ready'"
az postgres flexible-server db create --resource-group "$GROUP" --server-name "$DB_SERVER" \
  --name bulutlink --output none

# --- 2. Hazır Python ortamı ---
az appservice plan create --resource-group "$GROUP" --name "$APP_NAME-plan" --location "$LOCATION" \
  --is-linux --sku F1 --output none
az webapp create --resource-group "$GROUP" --plan "$APP_NAME-plan" --name "$APP_NAME" \
  --runtime "PYTHON:3.12" --https-only true --output none \
  --startup-file 'python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --forwarded-allow-ips "*"'

# --- 3. Uygulama ayarları (yönetim parolası burada üretilir, ekrana yazılmaz) ---
az webapp config appsettings set --resource-group "$GROUP" --name "$APP_NAME" --output none --settings \
  DEPLOYMENT_MODE=PaaS \
  CLOUD_PROVIDER="Azure App Service" \
  INSTANCE_SPEC="F1 planı / yönetilen Python 3.12" \
  BASE_URL="https://$APP_NAME.azurewebsites.net" \
  STORAGE_DIR=/home/qr \
  DATABASE_URL="postgresql://bulutlink:$db_password@$DB_SERVER.postgres.database.azure.com:5432/bulutlink?sslmode=require" \
  ADMIN_PASSWORD="$(random_secret)"

# --- 4. Kod: platform depoyu GitHub'dan alır, paketleri kurar ve başlatır ---
az webapp deployment source config --resource-group "$GROUP" --name "$APP_NAME" \
  --repo-url "$REPO_URL" --branch main --manual-integration --output none

echo "Uygulama: https://$APP_NAME.azurewebsites.net"
echo "Panel:    https://$APP_NAME.azurewebsites.net/panel (kullanıcı: bulutlink)"
echo "Parola:   Azure Portal > $APP_NAME > Environment variables > ADMIN_PASSWORD"
