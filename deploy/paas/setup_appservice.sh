#!/usr/bin/env bash
# BulutLink'i Azure App Service'te yayınlar. Azure CLI ile oturum açılmış bir bilgisayarda çalıştırılır.
# Yarıda kalırsa yeniden çalıştırılabilir, var olan kaynaklar ve yönetim parolası korunur.
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash /home/qr yolunu Windows yoluna çevirmesin

APP_NAME="${APP_NAME:?APP_NAME verin. Adres https://APP_NAME.azurewebsites.net olur.}"
# Öğrenci aboneliğinde her bölge her hizmete açık değildir. Kota hatası alırsanız bölgeyi değiştirin.
APP_LOCATION="${APP_LOCATION:-austriaeast}"
DB_LOCATION="${DB_LOCATION:-polandcentral}"
# F1 ücretsizdir ama günlük işlemci kotası dolarsa site kapanır. B1 (ayda yaklaşık 13 $) kotasızdır ve uyumaz.
APP_SKU="${APP_SKU:-F1}"
GROUP=bulutlink-paas-rg
REPO_URL=https://github.com/enestunc10/bulutlink
DB_SERVER="$APP_NAME-pg"

random_secret() { openssl rand -hex 24 | tr -d '\r\n'; }
db() { az postgres flexible-server "$@" --resource-group "$GROUP"; }
app() { az webapp "$@" --resource-group "$GROUP" --name "$APP_NAME"; }

# --- 1. Yönetilen PostgreSQL: kurulum, yama ve yedekleme Azure'da ---
az group create --name "$GROUP" --location "$DB_LOCATION" --output none
if ! db show --name "$DB_SERVER" --output none 2>/dev/null; then
  db create --name "$DB_SERVER" --location "$DB_LOCATION" --version 16 \
    --tier Burstable --sku-name Standard_B1ms --storage-size 32 \
    --admin-user bulutlink --admin-password "$(random_secret)" --public-access None --yes --output none
fi
db wait --name "$DB_SERVER" --custom "state=='Ready'"
db db create --server-name "$DB_SERVER" --name bulutlink --output none

# --- 2. Hazır Python ortamı ---
az appservice plan create --resource-group "$GROUP" --name "$APP_NAME-plan" --location "$APP_LOCATION" \
  --is-linux --sku "$APP_SKU" --output none
app create --plan "$APP_NAME-plan" --runtime "PYTHON:3.12" --https-only true --output none
app update --client-affinity-enabled false --output none  # Tek örnek var, platformun oturum çerezi gereksiz

# --- 3. Veritabanını yalnızca uygulamanın App Service biriminin çıkış IP'lerine aç ---
# Bu IP'leri aynı birimdeki başka uygulamalar da paylaşır, asıl koruma rastgele parola ve TLS'tir.
# Özel ağ bağlantısı (VNet) F1 planında yoktur. outboundIpAddresses eksik liste verebildiği için
# possibleOutboundIpAddresses kullanılır.
number=0
for ip in $(app show --query possibleOutboundIpAddresses --output tsv | tr -d '\r' | tr ',' ' '); do
  number=$((number + 1))
  db firewall-rule create --server-name "$DB_SERVER" --name "app-$number" \
    --start-ip-address "$ip" --end-ip-address "$ip" --output none
done

# --- 4. Uygulama ayarları (parolalar burada üretilir, ekrana yazılmaz) ---
db_password="$(random_secret)"
db update --name "$DB_SERVER" --admin-password "$db_password" --output none
app config appsettings set --output none --settings \
  DEPLOYMENT_MODE=PaaS \
  CLOUD_PROVIDER="Azure App Service" \
  INSTANCE_SPEC="$APP_SKU planı / yönetilen Python 3.12" \
  BASE_URL="https://$APP_NAME.azurewebsites.net" \
  STORAGE_DIR=/home/qr \
  DATABASE_URL="postgresql://bulutlink:$db_password@$DB_SERVER.postgres.database.azure.com:5432/bulutlink?sslmode=require"
if [[ -z "$(app config appsettings list --query "[?name=='ADMIN_PASSWORD'].name" --output tsv)" ]]; then
  app config appsettings set --output none --settings ADMIN_PASSWORD="$(random_secret)"
fi

# --- 5. Kod: platform depoyu GitHub'dan alır ve paketleri kurar ---
app deployment source config --repo-url "$REPO_URL" --branch main --manual-integration --output none
status=""
while [[ "$status" != 4 ]]; do  # 4: tamamlandı, 3: başarısız
  echo "Platform paketleri kuruyor..."
  sleep 15
  status="$(app log deployment list --query "[0].status" --output tsv | tr -d '\r' || true)"
  if [[ "$status" == 3 ]]; then
    echo "Yayınlama başarısız. Ayrıntı: Azure Portal > $APP_NAME > Deployment Center > Logs" >&2
    exit 1
  fi
done

# --- 6. Başlatma ---
# Komut, kod kurulduktan sonra verilir. Önce verilirse uygulama boşuna yeniden başlar ve F1 kotasını tüketir.
# 169.254.0.0/16 platformun vekil sunucusudur, ziyaretçi IP'si yalnızca ondan kabul edilir.
if [[ "$APP_SKU" != F1 ]]; then
  app config set --always-on true --output none
fi
app config set --output none \
  --startup-file 'python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --forwarded-allow-ips 169.254.0.0/16'

echo "Uygulama: https://$APP_NAME.azurewebsites.net"
echo "Panel:    https://$APP_NAME.azurewebsites.net/panel (kullanıcı: bulutlink)"
echo "Parola:   Azure Portal > $APP_NAME > Environment variables > ADMIN_PASSWORD"
