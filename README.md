# KampüsNot — YMH437 Bulut Bilişim Dönem Projesi

Öğrencilerin ders notlarını **PDF olarak yüklediği**, derse göre filtrelediği ve "faydalı" oyuyla öne çıkardığı küçük bir web uygulaması.
**Aynı kod** iki bulut modelinde yayımlanır:

| | Bölüm 1 — IaaS | Bölüm 2 — PaaS |
|---|---|---|
| Sağlayıcı | AWS EC2 | Render |
| Sunucu | t3.micro (2 vCPU, 1 GB RAM), Ubuntu 24.04 | Render Web Service (free) |
| Depolama | 8 GB kök disk + **10 GB ek EBS (gp3)** → `/data` (PDF'ler + veri tabanı) | Render PostgreSQL (yönetilen; not bilgileri + PDF'ler) |
| Yazılım yığını | Python 3.12, Gunicorn, Nginx, PostgreSQL 16 (elle) | Python 3.12 + Gunicorn (platform) |
| Erişim | `http://<EC2-genel-IP>/` | `https://kampusnot.onrender.com` (ad değişebilir) |

## Uygulama

- Flask 3 + Jinja şablonu (arayüz), JSON REST API
- `DATABASE_URL` varsa PostgreSQL, yoksa yerel SQLite
- PDF'ler (en fazla 10 MB): `UPLOAD_DIR` varsa o klasöre (IaaS: `/data/uploads`), yoksa veri tabanına yazılır (PaaS: Render'ın ücretsiz diski geçicidir)
- `DEPLOY_ENV` hangi ortamda çalıştığını sayfada ve `/api/health` yanıtında gösterir

**Kullanıcı girişi:** Kullanıcı adı + en az 8 karakterlik parola ile kayıt olunur (`/kayit`, `/giris`).
Parolalar düz metin olarak değil, Werkzeug ile tuzlanmış özet (`scrypt`) olarak saklanır; oturum, `SECRET_KEY`
ile imzalanmış bir çerezde tutulur. Notları ve PDF'leri herkes görebilir; **not eklemek, oy vermek ve silmek
için giriş gerekir.** Bir notu yalnızca ekleyen kullanıcı silebilir, her kullanıcı bir nota yalnızca bir kez oy verebilir.

| Uç nokta | Açıklama |
|---|---|
| `GET /` | Web arayüzü (PDF yükle, derse göre filtrele, oyla, kendi notunu sil) |
| `GET/POST /kayit`, `/giris` · `POST /cikis` | Kayıt, giriş, çıkış sayfaları |
| `GET /notlar/<id>/pdf` | Notun PDF'ini tarayıcıda aç |
| `GET /api/health` | Ortam, sunucu adı, işletim sistemi, veri tabanı türü, PDF deposu |
| `POST /api/register`, `/api/login` | JSON: `{"username", "password"}` → oturum çerezi döner |
| `POST /api/logout` · `GET /api/me` | Çıkış · oturumdaki kullanıcı |
| `GET /api/notes?course=YMH437` | Notları listele (girişsiz) |
| `POST /api/notes` 🔒 | Not ekle: multipart (course, title, content?, **pdf**) veya JSON (yalnızca metin). Paylaşan = oturumdaki kullanıcı |
| `POST /api/notes/<id>/like` 🔒 | "Faydalı" oyu — kullanıcı başına bir kez (ikinci oy `409`) |
| `DELETE /api/notes/<id>` 🔒 | Notu sil — yalnızca ekleyen kullanıcı (aksi halde `403`) |
| `GET /api/courses` | Ders başına not sayısı |

🔒 = giriş gerekir; girişsiz istek `401` döner. `curl` ile çerezi saklamak için `-c jar -b jar` kullanın.

### Yerelde çalıştırma

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pytest -q tests
.venv/bin/python -m app.main     # http://127.0.0.1:5000
```

---

## Bölüm 1 — IaaS: AWS EC2 üzerine kurulum

### 1. Sanal sunucu ve depolama (AWS Konsolu)

1. **EC2 → Launch instance**
   - Ad: `kampusnot-iaas`
   - AMI: **Ubuntu Server 24.04 LTS** (Free tier eligible)
   - Instance type: **t3.micro** (veya bölgede free tier olan t2.micro)
   - Key pair: yeni oluştur → `kampusnot-key.pem` indir
   - Network settings → Security group: **SSH (22) – My IP**, **HTTP (80) – Anywhere**
   - Storage: kök disk **8 GB gp3**
2. **EC2 → Elastic Block Store → Volumes → Create volume**: **10 GB gp3**, sunucuyla *aynı Availability Zone*.
   Ardından *Actions → Attach volume* → `kampusnot-iaas`.
3. (İsteğe bağlı) **Elastic IP** ayırıp sunucuya bağlayın; böylece sunucu yeniden başlasa da adres değişmez.

> Kaynak seçimlerinin gerekçesi: uygulama küçük bir Flask süreci + PostgreSQL; 1 GB RAM yeterli.
> Uygulama PDF sakladığı için ayrı bir 10 GB disk eklendi (not başına birkaç MB → 1000+ PDF).
> PDF'ler ve veri tabanı ayrı EBS diskinde durduğu için sunucu silinse/değişse bile veriler korunur, disk ayrıca büyütülebilir ve anlık görüntüsü (snapshot) alınabilir.

### 2. Sunucuya bağlanıp kurulum

```bash
chmod 400 kampusnot-key.pem
rsync -av -e "ssh -i kampusnot-key.pem" --exclude .venv --exclude data --exclude __pycache__ \
      ./proje/ ubuntu@<EC2-IP>:~/kampusnot/   # .venv (Mac'e özel) ve yerel veri gönderilmez
ssh -i kampusnot-key.pem ubuntu@<EC2-IP>
lsblk                                # ek disk genelde nvme1n1 olarak görünür
cd ~/kampusnot && sudo bash iaas/setup.sh /dev/nvme1n1
```

`iaas/setup.sh` sırasıyla şunları yapar:

1. Ek EBS diskini ext4 ile biçimlendirip `/data` altına bağlar (`/etc/fstab`)
2. `apt` ile Python, Nginx, PostgreSQL kurar
3. PostgreSQL veri dizinini `/data/postgresql` altına taşır
4. Veri tabanı + kullanıcı oluşturur; rastgele DB parolasını ve oturum anahtarını (`SECRET_KEY`) `/etc/kampusnot.env` içine yazar
5. Uygulamayı `/opt/kampusnot` altına kopyalar, sanal ortam kurar, PDF klasörü `/data/uploads`'u oluşturur
6. Gunicorn'u **systemd** servisi olarak başlatır (`127.0.0.1:8000`)
7. **Nginx**'i 80 portundan Gunicorn'a ters vekil olarak ayarlar (yükleme sınırı 12 MB)

### 3. Doğrulama (sunum için ekran görüntüsü alın)

```bash
curl http://<EC2-IP>/api/health
curl -c jar -b jar -X POST http://<EC2-IP>/api/register \
     -H 'Content-Type: application/json' -d '{"username":"ekip","password":"parola123"}'
curl -c jar -b jar -X POST http://<EC2-IP>/api/notes \
     -F course=YMH437 -F title="Hafta 5 notu" -F pdf=@hafta5.pdf
ls -lh /data/uploads # yüklenen PDF'in EBS diskinde olduğunu gösterir
df -h /data          # ek diskin bağlı olduğunu gösterir
systemctl status kampusnot nginx postgresql --no-pager
```

---

## Bölüm 2 — PaaS: Render üzerinde yayımlama

1. Projeyi GitHub'a gönderin (`render.yaml` kök dizinde olmalı):
   ```bash
   git init && git add . && git commit -m "KampusNot"
   git remote add origin https://github.com/<kullanici>/kampusnot.git
   git push -u origin main
   ```
2. https://render.com → GitHub ile giriş → **New → Blueprint** → depoyu seçin → **Apply**.
   Render, `render.yaml`'a bakarak **web servisini** ve **PostgreSQL veri tabanını** birlikte oluşturur,
   `DATABASE_URL`'yi otomatik bağlar.
3. Derleme günlüğünde `pip install` ve `gunicorn` başlangıcını izleyin; bittiğinde adres
   `https://kampusnot-xxxx.onrender.com` biçiminde verilir.
4. Doğrulama:
   ```bash
   curl https://<render-adresi>/api/health
   ```
   Yanıtta `"ortam": "PaaS - Render"`, `"veritabani": "PostgreSQL"` ve `"dosya_deposu": "Veri tabanı"` görünmelidir.
   Tarayıcıdan bir PDF yükleyip açarak test edin.
5. Sürekli dağıtım: koda değişiklik yapıp `git push` etmek yeterli; Render yeni sürümü otomatik derleyip yayımlar.

> Not: Render ücretsiz web servisi 15 dk boşta kalınca uyur; sunumdan birkaç dakika önce adresi bir kez açın.
> Ücretsiz PostgreSQL'in süresi (30 gün) ve boyutu (1 GB) sınırlıdır; PDF'ler de burada durduğu için demo için yeterli, sunum tarihine göre oluşturun.

### Alternatif PaaS

Render yerine Railway, Azure App Service veya Google App Engine de kullanılabilir; uygulama
`PORT` ve `DATABASE_URL` ortam değişkenlerini okuduğu için kod değişikliği gerekmez.

---

## Sunumdan sonra temizlik (ücret oluşmaması için)

- AWS: EC2 instance → *Terminate*, EBS volume → *Delete*, Elastic IP → *Release*
- Render: Web servis ve veri tabanı → *Delete*
