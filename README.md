# BulutLink

YMH437 Bulut Bilişim, 2026–2027 güz dönemi. BulutLink bir URL'yi kısaltır, paylaşılabilir bir QR kodu üretir ve yönlendirme tıklamalarını sayar. Aynı FastAPI uygulaması iki modelle yayımlanır: IaaS için Microsoft Azure sanal sunucusu, PaaS için Render.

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

## Bölüm 1 · IaaS — Microsoft Azure

| Kaynak | Seçim | Neden |
|---|---|---|
| Sanal sunucu | Ubuntu 24.04 LTS, x64, 2 GiB RAM | Uygulama, PostgreSQL ve Nginx birlikte yaklaşık 110 MB bellek kullanıyor. Kalan bellek işletim sistemine, paket kurulumlarına ve güncellemelere yeter. |
| Veri diski | Ayrı 16 GiB Standard SSD | QR dosyaları işletim sistemi diskinden ayrı durur. Sunucu yeniden kurulsa da disk korunur. |
| Ağ | Genel IP, DNS adı, ağ güvenlik grubu | 80 ve 443 herkese, SSH 22 yalnızca yönetim yapılan IP adresine açıktır. |

### 1. Sunucuyu ve diski oluşturma

[Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) kurulu bilgisayarda çalıştırın. `BOLGE`, öğrenci aboneliğinin izin verdiği bölgelerden biri olmalıdır. `DNS_ADI` bölge içinde benzersiz bir addır.

```bash
az login
az group create --name bulutlink-rg --location BOLGE
az vm create --resource-group bulutlink-rg --name bulutlink-vm \
  --image Ubuntu2404 --size Standard_B1ms \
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

## Bölüm 2 · PaaS — Render

1. [Render](https://dashboard.render.com) hesabına GitHub ile girin.
2. **New → Blueprint** ile bu depoyu seçin. `render.yaml` dosyası ücretsiz Python web servisini ve yönetilen PostgreSQL'i Frankfurt bölgesinde tanımlar.
3. **Apply** deyin. Render paketleri kurar, uygulamayı başlatır, HTTPS adresini verir ve `/api/ready` ile sağlığını izler.
4. Yönetim parolası servisin **Environment** ekranındaki `ADMIN_PASSWORD` değeridir. Render bunu kendisi üretir.

Ücretsiz web servisi 15 dakika istek almazsa uyur, ilk istekte uyanması bir dakikayı bulabilir. Ücretsiz PostgreSQL oluşturulduktan 30 gün sonra sona erer. QR dosyası geçici diskte durur, kaybolursa veritabanındaki linkten yeniden üretilir. [Ücretsiz plan sınırları](https://render.com/docs/free)

## Sunumdan önce kontrol

Parola istemeden iki ortamın da çalıştığını doğrular. Render'ı da uyandırır.

```powershell
python deploy/verify_demo.py https://AZURE_ADRESI --mode IaaS
python deploy/verify_demo.py https://RENDER_ADRESI --mode PaaS
```

Betik hazırlık yanıtını, QR görselini, `302` yönlendirmesini ve tıklama sayısının arttığını denetler. Paneli de denemek için `--admin` ekleyin, parolayı sorar.

## Sunumda karşılaştırılacak sorumluluklar

| Süreç | IaaS · Azure VM | PaaS · Render |
|---|---|---|
| Kurulum | Ekip Ubuntu'yu seçer, Python, Nginx ve PostgreSQL'i kurar. | Ekip Python sürümünü ve paketleri bildirir. Render çalışma ortamını ve ağ yönlendirmesini sağlar. |
| Dağıtım | Ekip kodu SSH ile sunucuya alır, kurulum betiğini çalıştırır. | Render kodu GitHub'dan alır, kurar ve sağlık kontrolüyle yayına geçirir. |
| Bakım | Ekip işletim sistemi yamalarını, servisleri ve diski yönetir. | Render altyapıyı ve PostgreSQL'i işletir. Ekip kodu, parolayı ve plan sınırlarını yönetir. |
| Veri | PostgreSQL sunucunun içinde, QR dosyaları ayrı diskte durur. | PostgreSQL yönetilen hizmettir. QR dosyası geçicidir, gerektiğinde yeniden üretilir. |
