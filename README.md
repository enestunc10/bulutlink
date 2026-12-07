# BulutLink

YMH437 Bulut Bilişim, 2026–2027 güz dönemi. BulutLink bir URL'yi kısaltır, paylaşılabilir bir QR kodu üretir ve yönlendirme tıklamalarını kaydeder. Aynı FastAPI uygulaması IaaS için Azure VM'ye, PaaS için Render'a dağıtılır.

## Yerel çalıştırma

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Tarayıcıda http://127.0.0.1:8000 adresini açın. Yerel varsayılanlar SQLite ve `storage/qr` dizinidir. `/docs` OpenAPI arayüzünü, `/api/ready` veritabanına erişen hafif hazırlık kontrolünü, `/api/health` ayrıntılı ortam ve QR depolama bilgisini gösterir. İsteğe bağlı yapılandırma için `.env.example` dosyasına bakın.

```powershell
# tests/ klasörünü içeren yerel proje kopyasında
.\.venv\Scripts\python.exe -m pytest -q

# BulutLink yerelde çalışıyorsa
.\.venv\Scripts\python.exe deploy/verify_demo.py http://127.0.0.1:8000 --mode Local
```

## Bölüm 1 · IaaS — Microsoft Azure

Azure hesabı için üniversite e-postasıyla [Azure for Students](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p) uygunluğunu doğrulayın. Uygun hesaplarda kredi kartı gerektirmeyen öğrenci kredisi kullanılabilir. VM, disk ve genel IP için portalın gösterdiği fiyatı ve bölge kotasını oluşturmadan önce kontrol edin.

| Kaynak | Başlangıç seçimi | Uygulamadaki işlevi |
|---|---|---|
| Azure Virtual Machine | Ubuntu 24.04 LTS, x64, 2 GB veya daha fazla RAM | Nginx, Python 3.12 ve PostgreSQL aynı VM'de çalışır. Düşük trafikli sınıf demosu için başlangıç boyutudur. |
| Azure Managed Disk | Ayrı, 16 GiB, Standard SSD veya Standard HDD | QR PNG dosyaları işletim sistemi diskinden ayrı bir veri diskine yazılır. |
| Ağ | Genel IP ve Network Security Group | HTTP 80 genel erişim içindir. SSH 22 yalnızca kendi IP'nize açık olmalıdır. TLS kullanıyorsanız 443'ü de açın. |

### VM ve veri diski

1. Azure Portal'da bir kaynak grubu açın. Ubuntu 24.04 LTS VM oluşturun, SSH açık anahtarınızı tanımlayın ve **Networking** ayarlarında giriş kurallarını düzenleyin. Sunum için VM'nin genel IP'sini veya ona bağlı DNS adını kaydedin.
2. VM'nin **Disks** ekranında **Create and attach a new disk** ile 16 GiB veri diski ekleyip LUN değerini not alın. SSH ile bağlandıktan sonra `lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS,SERIAL` ile aygıtı doğrulayın. LUN eşlemesi için [Azure disk eşleme kılavuzuna](https://learn.microsoft.com/en-us/azure/virtual-machines/linux/azure-to-guest-disk-mapping) bakın.
3. Aşağıdaki örnek yalnızca yeni ve boş veri diski içindir. `/dev/disk/azure/scsi1/lun0` SCSI/LUN 0 örneğidir. NVMe veya farklı LUN için doğruladığınız disk yolunu kullanın.

```bash
disk=/dev/disk/azure/scsi1/lun0
lsblk -f "$disk"
sudo mkfs.ext4 "$disk"                # Yalnızca doğrulanan boş veri diskinde
sudo mkdir -p /mnt/storage
disk_uuid="$(sudo blkid -s UUID -o value "$disk")"
printf 'UUID=%s /mnt/storage ext4 defaults,nofail 0 2\n' "$disk_uuid" | sudo tee -a /etc/fstab
sudo mount /mnt/storage
findmnt /mnt/storage
df -h /mnt/storage
```

Disk daha önce biçimlendirilmişse verilerini koruyun ve mevcut dosya sistemini bağlayın. `/etc/fstab` satırı yalnızca bir kez eklenir. [Azure Managed Disk bağlama kılavuzu](https://learn.microsoft.com/en-us/azure/virtual-machines/linux/disks-format-mount-data-disks-linux)

### Yazılım yığınını kurma

Kaynak kodu VM'ye kopyalayın. ZIP kullanıyorsanız yerelden `scp BulutLink.zip azureuser@GENEL_IP:~/` ile gönderin. VM'de `python3 -m zipfile -e ~/BulutLink.zip ~/bulutlink` ile açıp çalışma dizinine geçin.

```bash
cd ~/bulutlink
sudo env BASE_URL=http://GENEL_IP INSTANCE_SPEC="Ubuntu 24.04 LTS / 2 GiB RAM / 16 GiB Managed Disk" \
  bash deploy/iaas/setup_ubuntu.sh
systemctl is-active bulutlink nginx postgresql
curl -fsS http://127.0.0.1/api/ready
```

Kurucu Python sanal ortamını ve bağımlılıkları kurar, Nginx'i ters vekil olarak yapılandırır ve FastAPI'yi Uvicorn ile bir systemd servisi olarak başlatır. PostgreSQL yerel Unix soketi ve eş kullanıcı kimliğiyle çalışır. Kurulum ve servis başlangıcı `/mnt/storage` bağlanmış olmasına bağlıdır. Kurucu ilk çalıştırmada yönetim parolası üretir, tekrar çalıştırmada parolayı korur.

Yönetim kullanıcısı `bulutlink`. Parolayı VM'de `sudo cat /etc/bulutlink/admin-password` ile görüntüleyin. Genel adres HTTP ise paneli yerel bir SSH tünelinden açın. QR ve kısa bağlantı ziyaretçileri doğrudan genel HTTP adresini kullanır.

```powershell
# Sunum bilgisayarında, tünel açıkken panel http://127.0.0.1:8080
ssh -N -L 8080:127.0.0.1:8000 azureuser@GENEL_IP
```

Alan adı ve geçerli TLS sertifikası kullanıyorsanız `BASE_URL` değerini `https://ALAN_ADI` olarak verin ve TLS'yi Nginx'te sonlandırın. Bu durumda panel doğrudan genel HTTPS adresinde açılır.

## Bölüm 2 · PaaS — Render

1. Kaynak kodunu bir GitHub deposunun **kök dizinine** ekleyin. `render.yaml`, `.python-version` ve `requirements.txt` deponun kökünde olmalı. Yerel veritabanını, `.env` dosyasını ve sanal ortamı yüklemeyin.
2. Render Dashboard'da **New → Blueprint** seçeneğiyle depoyu bağlayın. Blueprint, ücretsiz Python web servisi ve aynı bölgedeki yönetilen PostgreSQL'i tanımlar. Hesapta mevcut ücretsiz PostgreSQL kullanılıyorsa Render'ın tek ücretsiz veritabanı sınırını kontrol edin.
3. Render bağımlılıkları kurar, dinleme portunu sağlar ve `/api/ready` üzerinden sağlık kontrolü yapar. Uygulama `RENDER_EXTERNAL_URL` değerinden gerçek HTTPS adresini alır. Dashboard'daki adresi kopyalayın.
4. **Environment** ekranındaki üretilmiş `ADMIN_PASSWORD` ile `bulutlink` kullanıcısı olarak giriş yapın. PostgreSQL bağlantısı Blueprint tarafından iç bağlantı adresiyle kurulur. Geçici QR dosyası kaybolursa QR, veritabanındaki bağlantıdan yeniden üretilir.

Ücretsiz web servisi boşta uyuyabilir. Ücretsiz Render PostgreSQL oluşturulduktan 30 gün sonra sona erer. Sunum oturumunu bu süre içinde planlayın ve demo öncesi adresi açarak servisin hazır olduğunu doğrulayın. [Render ücretsiz plan sınırları](https://render.com/docs/free) · [Render Blueprint başvurusu](https://render.com/docs/blueprint-spec)

## Canlı sunum doğrulaması

Kurulumdan sonra iki **farklı genel adrese** aşağıdaki komutları sunum bilgisayarından çalıştırın. Betik yönetim parolasını interaktif olarak ister. Önce hazırlık yanıtını ve ortamı denetler, ardından gerçek sunucudan `201`, PNG, `302 Location` ve tıklama sayısını alır. `--keep` kullanıldığında doğrulanan örnek bağlantı sunumda kalır.

```powershell
python deploy/verify_demo.py http://GENEL_IP --mode IaaS --admin-url http://127.0.0.1:8080 --keep > iaas-evidence.json
python deploy/verify_demo.py https://RENDER_ADRESI --mode PaaS --keep > paas-evidence.json
```

IaaS HTTPS ise genel adresi `https://ALAN_ADI` ile değiştirin ve `--admin-url` seçeneğini kaldırın. Ortam başına JSON'daki `public_url`, `public_demo_url` ve `observed` değerlerini sunuma alın. IaaS için Azure VM boyutu ve ek disk kanıtı olarak `findmnt /mnt/storage` ile `df -h /mnt/storage` çıktısını ekleyin. PaaS için Render'ın başarılı dağıtım kaydını gösterin. Yönetim parolasını ve PostgreSQL bağlantı dizesini sunuma almayın.

PDF'yi canlı kanıtlarla yeniden oluşturmak için VM'den alınan disk çıktısını `iaas-disk.txt` dosyasına kısaca kaydedin. Sunum bilgisayarında DejaVu Sans yazı tipini ve ReportLab'i kullanın.

```powershell
.\.venv\Scripts\python.exe -m pip install reportlab
.\.venv\Scripts\python.exe deploy/build_presentation.py BulutLink-Sunum.pdf --iaas iaas-evidence.json --paas paas-evidence.json --disk iaas-disk.txt
```

## Sunumda karşılaştırılacak sorumluluklar

| Süreç | IaaS · Azure VM | PaaS · Render |
|---|---|---|
| Kurulum | Ekip Ubuntu'yu seçer ve Python, Nginx, PostgreSQL kurar. | Ekip Python ve bağımlılıkları bildirir. Render çalışma ortamını ve ağ yönlendirmesini sağlar. |
| Dağıtım | Ekip kodu SSH üzerinden taşır ve systemd servisini yeniden başlatır. | Ekip Git deposuna değişikliği gönderir. Render yapı alır ve sağlık kontrolüyle yayına geçirir. |
| Bakım | Ekip işletim sistemi yamalarını, süreçleri ve disk bağlantısını yönetir. | Render altyapıyı ve yönetilen PostgreSQL'i işletir. Ekip uygulama kodunu, sırları ve plan sınırlarını yönetir. |
| Veri | PostgreSQL VM içinde, QR PNG ayrı Azure Managed Disk'tedir. | PostgreSQL yönetilen hizmettedir. QR PNG geçici dosyadır ve gerektiğinde yeniden üretilir. |
