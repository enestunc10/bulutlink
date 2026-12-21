# BulutLink

YMH437 Bulut Bilişim, 2026–2027 güz dönemi. BulutLink bir URL'yi kısaltır, paylaşılabilir bir QR kodu üretir ve yönlendirme tıklamalarını sayar. Aynı FastAPI uygulaması Azure'da iki modelle yayımlanır: IaaS için sanal sunucu, PaaS için App Service.

Canlı ortamlar sunumdan sonra, 22 Aralık 2026'da kapatıldı. Aşağıdaki adımlarla ikisi de yeniden kurulabilir.

| Adres | Kim açabilir | Ne yapar |
|---|---|---|
| `/` | Herkes | Uygulamanın hangi bulutta çalıştığını, örnek QR'ı ve canlı tıklama sayısını gösterir. |
| `/ankara` | Herkes | Örnek kısa link. `https://www.ankara.edu.tr` adresine yönlendirir ve tıklamayı sayar. |
| `/qr/ankara.png` | Herkes | Kısa linkin QR görseli. |
| `/api/ready` | Herkes | Uygulamanın ve veritabanının hazır olduğunu bildirir. |
| `/panel` | Parolayla | Link oluşturma, silme ve tıklama analitiği. Kullanıcı adı `bulutlink`. |
| `/docs` | Herkes | API belgeleri. Yönetim uçları parola ister. |

## Yerel çalıştırma

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Tarayıcıda http://127.0.0.1:8000 adresini açın. Yerelde SQLite ve `storage/qr` dizini kullanılır, `ADMIN_PASSWORD` boşsa panel parola istemez. İsteğe bağlı ayarlar `.env.example` dosyasındadır.

## Bölüm 1 · IaaS — Azure sanal sunucusu

| Kaynak | Seçim | Neden |
|---|---|---|
| Sanal sunucu | `Standard_B2ats_v2`: Ubuntu 24.04 LTS, 2 vCPU, 1 GiB RAM | Uygulama 64 MB, PostgreSQL 47 MB, Nginx 3 MB bellek kullanıyor. İşletim sistemiyle birlikte 1 GiB'ın yarısından azı doluyor. Yetmezse `az vm resize` ile daha büyük boyuta geçilir. |
| Veri diski | Ayrı 16 GiB Standard SSD | QR dosyaları işletim sistemi diskinden ayrı durur. Sunucu yeniden kurulsa da disk korunur. |
| Ağ | Genel IP, DNS adı, ağ güvenlik grubu | 80 ve 443 herkese, SSH 22 yalnızca yönetim yapılan IP adresine açıktır. |

### 1. Sunucuyu ve diski oluşturma

[Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) kurulu bilgisayarda çalıştırın. Öğrenci aboneliği yalnızca birkaç bölgeye izin verir, izinli bölgeler Azure Portal'da **Policy → Assignments → Allowed resource deployment regions** altında yazar. `DNS_ADI` bölge içinde benzersiz bir addır.

```bash
az login
az group create --name bulutlink-rg --location BOLGE
az vm create --resource-group bulutlink-rg --name bulutlink-vm \
  --image Ubuntu2404 --size Standard_B2ats_v2 \
  --admin-username azureuser --ssh-key-values ANAHTAR.pub \
  --public-ip-sku Standard --public-ip-address-dns-name DNS_ADI \
  --data-disk-sizes-gb 16 --storage-sku os=StandardSSD_LRS 0=StandardSSD_LRS \
  --nsg-rule NONE
az network nsg rule create --resource-group bulutlink-rg --nsg-name bulutlink-vmNSG \
  --name web --priority 100 --destination-port-ranges 80 443 --protocol Tcp
az network nsg rule create --resource-group bulutlink-rg --nsg-name bulutlink-vmNSG \
  --name ssh --priority 110 --destination-port-ranges 22 --protocol Tcp \
  --source-address-prefixes KENDI_IP_ADRESINIZ
```

Uygulamanın adresi `https://DNS_ADI.BOLGE.cloudapp.azure.com` olur.

### 2. Veri diskini bağlama

`ssh azureuser@DNS_ADI.BOLGE.cloudapp.azure.com` ile bağlanın. Bu adım yalnızca yeni ve boş disk içindir. Önce `lsblk -f` ile diskin boş olduğunu doğrulayın.

```bash
disk=/dev/disk/azure/scsi1/lun0
lsblk -f "$disk"
sudo mkfs.ext4 "$disk"
sudo mkdir -p /mnt/storage
echo "UUID=$(sudo blkid -s UUID -o value "$disk") /mnt/storage ext4 defaults,nofail 0 2" | sudo tee -a /etc/fstab
sudo mount /mnt/storage
df -h /mnt/storage
```

### 3. Uygulamayı kurma

```bash
git clone https://github.com/enestunc10/bulutlink.git
cd bulutlink
sudo BASE_URL=https://DNS_ADI.BOLGE.cloudapp.azure.com bash deploy/iaas/setup_ubuntu.sh
systemctl is-active bulutlink nginx postgresql
```

Betik sırasıyla şunları yapar:

1. Python, Nginx ve PostgreSQL'i kurar.
2. Uygulama kullanıcısını, QR klasörünü ve veritabanını oluşturur.
3. Kodu `/opt/bulutlink` dizinine kopyalar, Python paketlerini kurar.
4. Yönetim parolasını üretir ve ayar dosyasını yazar.
5. Uygulamayı systemd servisi olarak başlatır. Sunucu yeniden başlasa da uygulama kendiliğinden açılır.
6. Nginx'i uygulamanın önüne koyar, Certbot ile ücretsiz HTTPS sertifikası alır.

Parolayı sunucuda `sudo cat /etc/bulutlink/admin-password` ile görebilirsiniz. Kod değiştiğinde `git pull` yapıp betiği aynı `BASE_URL` ile yeniden çalıştırın. Parola, veritabanı ve QR dosyaları korunur.

Sunumdan sonra `az group delete --name bulutlink-rg` komutu sunucuyu, diski ve IP adresini birlikte siler.

## Bölüm 2 · PaaS — Azure App Service

Azure CLI ile oturum açılmış bilgisayarda (Windows'ta Git Bash ile) tek komut:

```bash
APP_NAME=bulutlink bash deploy/paas/setup_appservice.sh
```

Uygulamanın adresi `https://APP_NAME.azurewebsites.net` olur. Betik sırasıyla şunları yapar:

1. Yönetilen PostgreSQL sunucusunu ve veritabanını açar. Kurulum, yama ve yedekleme Azure'dadır.
2. Python 3.12 ortamı hazır gelen bir web uygulaması oluşturur. HTTPS adresi ve sertifikası da hazırdır.
3. Veritabanını yalnızca uygulamanın çalıştığı App Service biriminin IP adreslerine açar. En uzun süren adım budur. Bu adresleri başka uygulamalar da paylaşabilir, asıl koruma rastgele üretilen parola ve şifreli bağlantıdır.
4. Uygulama ayarlarını girer, yönetim parolasını üretir.
5. Bu deponun adresini verir. Platform kodu GitHub'dan alır ve `requirements.txt` paketlerini kurar.
6. Uygulamayı başlatır.

Yarıda kalırsa yeniden çalıştırılabilir. Kota ya da kapasite hatası alırsanız `APP_LOCATION` ve `DB_LOCATION` ile başka bir bölge deneyin. Öğrenci aboneliğinde her bölge her hizmete açık değildir.

Parola Azure Portal'da uygulamanın **Environment variables** ekranındaki `ADMIN_PASSWORD` değeridir. QR dosyaları platformun kalıcı `/home` klasöründe durur. Kod değiştiğinde:

```bash
az webapp deployment source sync --resource-group bulutlink-paas-rg --name bulutlink
```

Ücretsiz F1 planı 20 dakika istek almayan uygulamayı uyutur ve günde 60 dakika işlemci süresi verir. Süre dolarsa site ertesi güne kadar 403 döndürür. `APP_SKU=B1` ile (ayda yaklaşık 13 $) bu iki sınır kalkar. [App Service kotaları](https://learn.microsoft.com/azure/app-service/web-sites-monitor)

Sunumdan sonra `az group delete --name bulutlink-paas-rg` komutu uygulamayı ve veritabanını birlikte siler.

## Sunumdan önce kontrol

Parola istemeden iki ortamın da çalıştığını doğrular, uyuyan PaaS uygulamasını da uyandırır.

```powershell
python deploy/verify_demo.py https://DNS_ADI.BOLGE.cloudapp.azure.com --mode IaaS
python deploy/verify_demo.py https://APP_NAME.azurewebsites.net --mode PaaS
```

Betik hazırlık yanıtını, QR görselini, `302` yönlendirmesini ve tıklama sayısının arttığını denetler. Paneli de denemek için `--admin` ekleyin, parolayı sorar.

## Sunumda karşılaştırılacak sorumluluklar

| Süreç | IaaS · Azure sanal sunucusu | PaaS · Azure App Service |
|---|---|---|
| Kurulum | Ekip Ubuntu'yu seçer, Python, Nginx ve PostgreSQL'i kurar. | Ekip Python sürümünü seçer. Çalışma ortamı, web sunucusu ve PostgreSQL hazır gelir. |
| Depolama | Ekip diski ekler, biçimlendirir ve bağlar. | Kalıcı `/home` klasörü hazır gelir. |
| HTTPS | Ekip Nginx'i ayarlar, Certbot ile sertifika alır. | Adres ve sertifika platformdan gelir. |
| Dağıtım | Ekip SSH ile bağlanır, kodu çeker ve kurulum betiğini çalıştırır. | Platform kodu GitHub'dan alır, paketleri kurar ve başlatır. |
| Bakım | Ekip işletim sistemi yamalarını, servisleri, yedekleri ve diski yönetir. | Azure sunucuyu ve PostgreSQL'i yönetir. Ekip kodu, ayarları ve parolayı yönetir. |
