# KampüsNot — YMH437 Bulut Bilişim Dönem Projesi

Öğrencilerin ders notlarını **PDF olarak paylaştığı**, derse göre filtrelediği ve "faydalı" oyuyla
iyi notları öne çıkardığı bir web uygulaması. Projenin asıl amacı, **aynı uygulamayı iki farklı bulut
modelinde** yayımlayıp karşılaştırmak:

| | Bölüm 1 — IaaS | Bölüm 2 — PaaS |
|---|---|---|
| Sağlayıcı | **AWS EC2** (Stockholm, `eu-north-1`) | **Render** (Frankfurt) |
| Canlı adres | **http://13.60.243.217** | **https://kampusnot.onrender.com** |
| Kim kurdu? | Sunucuyu, diski, veri tabanını, web sunucusunu **biz** kurduk | Kodu verdik, gerisini **platform** kurdu |

> Render'ın ücretsiz servisi boşta kalınca uyur; adres ilk açılışta ~1 dakika bekletebilir.
> AWS sunucusu durdurulup yeniden başlatılırsa IP adresi değişir.

---

## İçindekiler

1. [Uygulama ne yapıyor?](#1-uygulama-ne-yapıyor)
2. [Kendi bilgisayarında çalıştırma](#2-kendi-bilgisayarında-çalıştırma)
3. [Mimari: bir kod, iki ortam](#3-mimari-bir-kod-iki-ortam)
4. [Klasör yapısı: hangi dosya ne işe yarıyor?](#4-klasör-yapısı-hangi-dosya-ne-işe-yarıyor)
5. [Kod nasıl çalışıyor?](#5-kod-nasıl-çalışıyor)
6. [REST API](#6-rest-api)
7. [Testler](#7-testler)
8. [Bölüm 1 — IaaS: AWS EC2 kurulumu](#8-bölüm-1--iaas-aws-ec2-kurulumu)
9. [Bölüm 2 — PaaS: Render kurulumu](#9-bölüm-2--paas-render-kurulumu)
10. [IaaS ve PaaS karşılaştırması](#10-iaas-ve-paas-karşılaştırması)
11. [Karşılaştığımız sorunlar ve çözümleri](#11-karşılaştığımız-sorunlar-ve-çözümleri)
12. [Sunum](#12-sunum)
13. [Sunumdan sonra temizlik](#13-sunumdan-sonra-temizlik)

---

## 1. Uygulama ne yapıyor?

**Problem:** Ders notları WhatsApp gruplarında, fotoğraflarda ve farklı sürücülerde dağınık; sınav
öncesi doğru nota ulaşmak zor.

**Çözüm:** KampüsNot'ta notlar ders koduna göre tek yerde toplanır.

| Özellik | Açıklama |
|---|---|
| Kayıt / giriş | Kullanıcı adı + en az 8 karakterlik parola. Parolalar düz metin değil, özet (hash) olarak saklanır. |
| PDF yükleme | Ders kodu + başlık + PDF (en fazla 10 MB). İsteğe bağlı kısa açıklama yazılabilir. |
| Görüntüleme | Notları ve PDF'leri **herkes** görebilir; giriş gerekmez. PDF tarayıcıda açılır. |
| Ders filtresi | "YMH437 (3)" gibi düğmelerle yalnızca bir dersin notları listelenir. |
| "Faydalı" oyu | Her kullanıcı bir nota **yalnızca bir kez** oy verebilir. |
| Silme | Bir notu **yalnızca onu ekleyen kişi** silebilir. |
| Ortam bilgisi | Sayfanın en altında uygulamanın hangi ortamda çalıştığı yazar: `Çalışan ortam: IaaS - AWS EC2` |
| REST API | Aynı işlemler JSON ile de yapılabilir (ör. bir mobil uygulama için). |

**Örnek senaryo:** Ayşe kayıt olur ve YMH437 notunu PDF olarak yükler. Mehmet sınav haftasında YMH437
filtresiyle notu bulur, tarayıcıda açar ve "faydalı" oyu verir; not öne çıkar.

---

## 2. Kendi bilgisayarında çalıştırma

Gerekenler: **Python 3.10+** ve **Git**. Kontrol için: `python3 --version` (Windows'ta `python --version`).
Yerelde ayrıca veri tabanı kurmaya gerek yok: uygulama kendiliğinden **SQLite** kullanır.

### Mac / Linux

```bash
git clone https://github.com/selinayturksal/kampusnot.git
cd kampusnot
python3 -m venv .venv                                # projeye özel Python ortamı
.venv/bin/pip install -r requirements.txt pytest     # Flask, Gunicorn, psycopg2, pytest
.venv/bin/python -m pytest -q tests                  # testler: hepsi "passed" olmalı
PORT=8080 .venv/bin/python -m app.main               # uygulamayı başlatır
```

### Windows (PowerShell)

```powershell
git clone https://github.com/selinayturksal/kampusnot.git
cd kampusnot
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt pytest
.venv\Scripts\python -m pytest -q tests
$env:PORT=8080; .venv\Scripts\python -m app.main
```

Ardından tarayıcıda **http://127.0.0.1:8080** adresini aç → **Kayıt ol** → bir PDF yükle.
Sayfanın altında `Çalışan ortam: Yerel · Veri tabanı: SQLite · PDF deposu: Veri tabanı` yazar.
Durdurmak için terminalde **Ctrl + C**.

> **Neden 8080?** Uygulama `PORT` verilmezse 5000'i kullanır, ama Mac'te 5000 numaralı portu
> AirPlay alıcısı tutar ve tarayıcı boş sayfa ya da `403 Forbidden` gösterir; terminalde de
> `Port 5000 is in use` yazar. `PORT=8080` ile bu çakışma olmaz.

Yerelde oluşan veriler `data/` klasörüne yazılır (`kampusnot.db` ve oturum anahtarı `secret_key`).
Bu klasör `.gitignore`'da olduğu için GitHub'a gitmez. Sıfırdan başlamak için `data/` klasörünü silmek yeterli.

---

## 3. Mimari: bir kod, iki ortam

Kod hiçbir ortama özel ayar içermez. Veri tabanı adresi, PDF klasörü, gizli anahtar ve port
**ortam değişkenlerinden** okunur ([12-Factor App](https://12factor.net/config) ilkesi). Bu sayede
IaaS'tan PaaS'a geçerken **tek satır kod değişmedi**; değişen yalnızca ortam değişkenleri:

| Ortam değişkeni | Ne işe yarar | Yerel | IaaS (AWS) | PaaS (Render) |
|---|---|---|---|---|
| `DATABASE_URL` | Veri tabanı adresi | *(yok → SQLite)* | Elle kurulan PostgreSQL | Yönetilen PostgreSQL (Render verir) |
| `UPLOAD_DIR` | PDF'lerin yazılacağı klasör | *(yok → veri tabanı)* | `/data/uploads` (EBS diski) | *(yok → veri tabanı)* |
| `SECRET_KEY` | Oturum çerezini imzalar | `data/secret_key`'de üretilir | `setup.sh` üretir | Render üretir (`generateValue`) |
| `DEPLOY_ENV` | Sayfada görünen ortam adı | `Yerel` | `IaaS - AWS EC2` | `PaaS - Render` |
| `PORT` | Dinlenen port | 5000 (biz 8080 veriyoruz) | *(Gunicorn 8000)* | Render verir |

**Neden PDF'ler IaaS'ta diskte, PaaS'ta veri tabanında?** AWS'de sunucuya kalıcı bir EBS diski taktık,
dosyalar orada güvende. Render'ın ücretsiz web servisinde disk **geçicidir**: her yeniden başlatmada
veya yeni sürümde silinir. Bu yüzden Render'da `UPLOAD_DIR` vermedik ve uygulama PDF'leri kalıcı olan
yönetilen PostgreSQL'e kaydediyor.

### IaaS: bir isteğin yolu

```mermaid
flowchart LR
    U[Tarayıcı / curl] -->|HTTP :80| SG[AWS Security Group<br/>22: yalnızca bizim IP<br/>80: herkes]
    subgraph EC2 [EC2 t3.micro · Ubuntu 24.04]
        NG[Nginx<br/>ters vekil :80] --> GU[Gunicorn + Flask<br/>systemd · 127.0.0.1:8000]
        GU --> PG[(PostgreSQL 16)]
    end
    SG --> NG
    GU -->|PDF yazar| EBS[(EBS 10 GB gp3 · /data<br/>/data/uploads · /data/postgresql)]
    PG --> EBS
```

### PaaS: bir isteğin yolu

```mermaid
flowchart LR
    U[Tarayıcı / curl] -->|HTTPS| CF[Render yük dengeleyici<br/>+ Cloudflare CDN<br/>otomatik HTTPS]
    CF --> W[Render Web Service<br/>Gunicorn + Flask]
    W -->|DATABASE_URL| DB[(Render PostgreSQL<br/>notlar + PDF'ler)]
    GH[GitHub deposu] -->|git push → otomatik build & deploy| W
```

---

## 4. Klasör yapısı: hangi dosya ne işe yarıyor?

```
kampusnot/
├── app/                        ← Uygulamanın kendisi
│   ├── __init__.py             boş; "app" klasörünü Python paketi yapar
│   ├── main.py                 sayfalar, REST API, giriş/çıkış, doğrulama kuralları
│   ├── db.py                   veri tabanı (SQLite/PostgreSQL) ve PDF depolama
│   ├── templates/
│   │   ├── index.html          ana sayfa: not listesi, yükleme formu, filtre, oy, sil
│   │   └── auth.html           kayıt ol / giriş yap sayfası (ikisi tek şablon)
│   └── static/
│       └── style.css           sayfa tasarımı
├── tests/
│   └── test_app.py             otomatik testler (pytest)
├── iaas/                       ← Bölüm 1: AWS sunucusuna kurulum dosyaları
│   ├── setup.sh                sunucuyu baştan sona kuran betik (7 adım)
│   ├── kampusnot.service       Gunicorn'u systemd servisi yapan tanım
│   └── nginx-kampusnot.conf    Nginx ters vekil ayarı (80 → 8000, 12 MB yükleme)
├── paas/
│   └── render.yaml             render.yaml'ın açıklamalı kopyası
├── render.yaml                 ← Bölüm 2: Render "Blueprint" dosyası (web servisi + veri tabanı)
├── Procfile                    PaaS'ların çoğunun anladığı başlatma komutu (Heroku/Railway uyumlu)
├── requirements.txt            Python bağımlılıkları: Flask, Gunicorn, psycopg2-binary
├── .gitignore                  GitHub'a gitmeyecekler: .venv, data/, önbellekler
└── README.md                   bu dosya
```

**Okuma sırası önerisi:** bu README → `app/main.py` → `app/db.py` → `iaas/setup.sh` → `render.yaml`.

---

## 5. Kod nasıl çalışıyor?

### 5.1 Bir sayfa isteği baştan sona

Örnek: giriş yapmış bir kullanıcı formdan PDF yüklüyor.

1. Tarayıcı `POST /notlar` isteğini, form alanları ve PDF dosyasıyla birlikte (`multipart/form-data`) gönderir.
2. `main.py` → `load_user()` her istekten önce çalışır. Oturum çerezindeki kullanıcı kimliğini (`uid`)
   okur ve kullanıcıyı `g.user`'a koyar.
3. `@login_required` kontrol eder: giriş yoksa web isteğini giriş sayfasına yönlendirir, API isteğine `401` döner.
4. `_validate()` alanları ve dosyayı denetler (ayrıntılar aşağıda). Hata varsa sayfa hata mesajlarıyla
   yeniden gösterilir (`400`).
5. `db.add_note()` PDF'i kaydeder (`UPLOAD_DIR` varsa diske, yoksa `files` tablosuna) ve notu `notes`
   tablosuna yazar.
6. Kullanıcı o dersin filtrelenmiş listesine yönlendirilir.

### 5.2 `app/main.py` bölümleri

| Bölüm | Ne yapar |
|---|---|
| `_secret_key()` | `SECRET_KEY` ortam değişkenini okur; yoksa (yerelde) `data/secret_key` dosyasında bir kez üretir. Böylece sunucu yeniden başlasa da oturumlar düşmez. |
| `app.config` | 11 MB istek sınırı, oturum çerezi ayarları (`HttpOnly`, `SameSite=Lax`, 30 gün). |
| `load_user`, `login_required`, `_login` | Oturum yönetimi. |
| `_validate_credentials()` | Kullanıcı adı: 3–30 karakter, yalnızca `a-z 0-9 _ .`; parola: 8–128 karakter. |
| `_validate()` | Ders ve başlık zorunlu; PDF ya da açıklamadan en az biri olmalı; uzunluk sınırları. |
| `_env_info()` | Ortam adı, sunucu adı, işletim sistemi, Python sürümü, veri tabanı ve PDF deposu türü (sayfanın altı ve `/api/health`). |
| Web arayüzü | `/`, `/kayit`, `/giris`, `/cikis`, `/notlar`, `/notlar/<id>/begen`, `/notlar/<id>/sil`, `/notlar/<id>/pdf` |
| REST API | `/api/...` uç noktaları ([bölüm 6](#6-rest-api)) |

### 5.3 `app/db.py` ve veri modeli

Aynı fonksiyonlar hem SQLite hem PostgreSQL ile çalışır. Aradaki tek sözdizimi farkı olan yer tutucuyu
(`?` ↔ `%s`) `_ph()` çevirir.

| Tablo | Sütunlar | Not |
|---|---|---|
| `users` | `id`, `username` (tekil), `password_hash`, `created_at` | Parolanın kendisi hiç saklanmaz |
| `notes` | `id`, `course`, `title`, `content`, `author`, `likes`, `created_at`, `file_name`, `file_size`, `file_key`, `user_id` | `file_key`: PDF'in rastgele anahtarı; `user_id`: notu ekleyen |
| `likes` | `note_id`, `user_id` — **birlikte birincil anahtar** | Aynı kullanıcı aynı nota ikinci kez oy veremez |
| `files` | `file_key`, `data` (BLOB / BYTEA) | Yalnızca PDF'ler veri tabanında saklanırken kullanılır |

- **PDF adları:** Diske `e4c96980…1bcb.pdf` gibi rastgele (`uuid4`) adlarla yazılır. Böylece aynı adlı iki
  PDF çakışmaz ve kullanıcı dosya adıyla sunucuda yol oluşturamaz. Sitede orijinal ad gösterilir.
- **Tablo kurulumu:** `init_db()` uygulama açılırken tabloları oluşturur (varsa dokunmaz). Eski veri
  tabanlarına eksik `user_id` sütununu ekler.
- **Kilit:** Gunicorn 2 işçiyle başlar ve ikisi aynı anda tablo oluşturmaya çalışırsa PostgreSQL hata verir.
  Bu yüzden `init_db()` bir PostgreSQL kilidi (`pg_advisory_lock`) alır ve şemayı tek işçi kurar
  ([bölüm 11](#11-karşılaştığımız-sorunlar-ve-çözümleri)).

### 5.4 Güvenlik önlemleri

| Önlem | Nasıl |
|---|---|
| Parola saklama | Werkzeug `generate_password_hash` → tuzlanmış **scrypt** özeti. Testler, parolanın veri tabanında düz metin olarak geçmediğini doğrular. |
| Oturum | Kullanıcı kimliği, `SECRET_KEY` ile **imzalı** çerezde tutulur; çerez JavaScript'ten okunamaz (`HttpOnly`). |
| Yalnızca PDF | Dosya adı `.pdf` ile bitmeli **ve** içeriği `%PDF` ile başlamalı (uzantısı değiştirilmiş dosyalar reddedilir). |
| Boyut sınırı | Uygulama 10 MB (`413`), Nginx 12 MB. |
| Yetki | Not ekleme/oy/silme için giriş gerekir; silmeyi yalnızca notun sahibi yapabilir (`403`). |
| SQL enjeksiyonu | Tüm sorgular parametreli (`?` / `%s`); kullanıcı girdisi SQL metnine eklenmez. |
| Sırlar | DB parolası ve `SECRET_KEY` koda yazılmaz; IaaS'ta `/etc/kampusnot.env` (yalnızca root okur), PaaS'ta Render ortam değişkeni. |
| Ağ | AWS'de yalnızca 80 (herkes) ve 22 (yalnızca bizim IP) açık. Gunicorn dışarıya değil `127.0.0.1`'e bağlı. |

---

## 6. REST API

🔒 = giriş gerekir; girişsiz istek `401` döner.

| Yöntem ve yol | Açıklama | Başarılı yanıt / hatalar |
|---|---|---|
| `GET /api/health` | Ortam bilgisi | `200` |
| `POST /api/register` | JSON `{"username","password"}` → hesap açar ve giriş yapar | `201` · `400` geçersiz · `409` ad alınmış |
| `POST /api/login` | JSON `{"username","password"}` → oturum çerezi döner | `200` · `401` hatalı parola |
| `POST /api/logout` | Çıkış | `204` |
| `GET /api/me` 🔒 | Oturumdaki kullanıcı | `200` |
| `GET /api/notes?course=YMH437` | Notları listele (`course` isteğe bağlı) | `200` |
| `GET /api/notes/<id>` | Tek not | `200` · `404` |
| `POST /api/notes` 🔒 | Not ekle: `multipart` (`course`, `title`, `content`?, `pdf`) veya JSON (yalnızca metin) | `201` · `400` · `413` |
| `POST /api/notes/<id>/like` 🔒 | "Faydalı" oyu | `200` · `409` zaten oy verilmiş · `404` |
| `DELETE /api/notes/<id>` 🔒 | Notu sil | `204` · `403` sahibi değilsin · `404` |
| `GET /api/courses` | Ders başına not sayısı | `200` |
| `GET /notlar/<id>/pdf` | PDF'i tarayıcıda aç | `200` (`application/pdf`) · `404` |

### Örnek: terminalden kullanım

`curl` oturum çerezini `jar` dosyasında saklar (`-c` yazar, `-b` gönderir):

```bash
IP=http://13.60.243.217          # veya https://kampusnot.onrender.com ya da http://127.0.0.1:8080

curl $IP/api/health
curl -c jar -X POST $IP/api/register -H "Content-Type: application/json" \
     -d '{"username":"ekip","password":"parola123"}'
curl -b jar -X POST $IP/api/notes -F course=YMH437 -F title="Hafta 5" -F pdf=@hafta5.pdf
curl $IP/api/notes?course=YMH437
curl -b jar -X POST $IP/api/notes/1/like
```

### Gerçek `/api/health` yanıtları

AWS EC2 (IaaS), istek Nginx'ten geçiyor, PDF'ler EBS diskinde:

```json
{"durum":"calisiyor","ortam":"IaaS - AWS EC2","sunucu":"ip-172-31-40-43",
 "isletim_sistemi":"Linux 7.0.0-1021-aws","python":"3.12.3",
 "veritabani":"PostgreSQL","dosya_deposu":"Disk (/data/uploads)"}
```

Render (PaaS), istek Cloudflare'den geçiyor, PDF'ler veri tabanında:

```json
{"durum":"calisiyor","ortam":"PaaS - Render","sunucu":"srv-dcju4lmq…-tpkw4",
 "isletim_sistemi":"Linux 7.0.0-1018-aws","python":"3.12.7",
 "veritabani":"PostgreSQL","dosya_deposu":"Veri tabanı"}
```

> İlginç bir ayrıntı: Render'ın sunucusu da `…-aws` çekirdeğiyle çalışıyor. Yani PaaS da arka planda
> bir IaaS'ın üzerine kurulu; fark, o katmanı bizim yerimize platformun yönetmesi.

---

## 7. Testler

```bash
.venv/bin/python -m pytest -q tests        # Windows: .venv\Scripts\python -m pytest -q tests
```

Testler her seferinde geçici, boş bir veri tabanı kullanır; gerçek verilere dokunmaz. Neleri denetler:

| Test | Doğruladığı |
|---|---|
| `test_health` | Sağlık uç noktası ve ortam bilgisi |
| `test_register_rules`, `test_login_logout`, `test_web_register_and_login` | Kayıt kuralları, giriş/çıkış, web formları |
| `test_password_not_stored_plain` | Parolanın veri tabanına düz metin yazılmadığı |
| `test_anonymous_can_read_but_not_write` | Girişsiz okuma serbest, yazma `401` |
| `test_create_list_like_delete`, `test_validation` | Not ekleme, listeleme, filtre, alan kuralları |
| `test_one_vote_per_user` | Kullanıcı başına tek oy (`409`) |
| `test_only_owner_can_delete` | Başkasının notunu silememe (`403`) |
| `test_pdf_upload_download_delete` | PDF yükleme/açma/silme, **hem diskte hem veri tabanında** saklama |
| `test_rejects_non_pdf`, `test_rejects_too_large` | Sahte PDF ve 10 MB üstü dosyanın reddi |
| `test_web_form_with_pdf` | Formdan PDF yükleme |
| `test_survives_db_file_deleted_while_running` | Yerel SQLite dosyası silinirse kendini toparlaması |

---

## 8. Bölüm 1 — IaaS: AWS EC2 kurulumu

### 8.1 Kaynak seçimleri ve gerekçeleri

| Kaynak | Seçim | Gerekçe |
|---|---|---|
| Bölge | `eu-north-1` (Stockholm) | Ücretsiz plan hesabı yalnızca bu bölgede sunucu açmaya izin verdi |
| Sunucu | **t3.micro** (2 vCPU, 1 GB RAM) | Tek Flask süreci + küçük PostgreSQL için yeterli; ücretsiz katmanda |
| İşletim sistemi | **Ubuntu Server 24.04 LTS** | Uzun süreli destek, `apt` ile kolay kurulum |
| Kök disk | 8 GB gp3 | İşletim sistemi ve programlar |
| Ek disk | **10 GB EBS gp3** → `/data` | PDF'ler ve veri tabanı burada. Sunucu silinse bile veri kalır; disk büyütülebilir, snapshot alınabilir. 10 GB ≈ 1000+ PDF |
| Güvenlik grubu | 22 → yalnızca bizim IP · 80 → herkes | Yalnızca gereken portlar açık |
| Anahtar | `kampusnot-key.pem` (RSA) | SSH'ta parola yerine anahtar. **Bu dosya GitHub'a konmaz, paylaşılmaz.** |

### 8.2 AWS konsolunda yapılanlar

1. **EC2 → Launch instance:** ad `kampusnot-iaas`, Ubuntu 24.04, t3.micro, yeni key pair, güvenlik
   kuralları (SSH → My IP, HTTP → Anywhere), 8 GiB gp3 → **Launch instance**.
2. Sunucunun **Availability Zone**'una bak (bizde `eu-north-1b`). Ek disk aynı bölgede olmalı.
3. **Elastic Block Store → Volumes → Create volume:** 10 GiB, gp3, aynı AZ.
   Sonra **Actions → Attach volume** → `kampusnot-iaas` (device name: varsayılan `/dev/sdf`).
4. Sunucunun **Public IPv4 address** değerini al (bizde `13.60.243.217`).
5. *(İsteğe bağlı)* **Elastic IP** ayır ve bağla; böylece durdur/başlat sonrası adres değişmez.

### 8.3 Kodu gönderme ve kurulum (Mac/Linux terminali)

Komutlar, depo klasörünün **bir üstündeki** klasörden çalıştırılır; `.pem` dosyası da orada durur.

```bash
chmod 400 kampusnot-key.pem          # SSH, başkalarının okuyabildiği anahtarı kabul etmez

# Kodu gönder (.venv, yerel veri ve git geçmişi gönderilmez)
rsync -av -e "ssh -i kampusnot-key.pem" \
      --exclude .venv --exclude data --exclude __pycache__ --exclude .git --exclude .pytest_cache \
      ./kampusnot/ ubuntu@13.60.243.217:~/kampusnot/

ssh -i kampusnot-key.pem ubuntu@13.60.243.217      # sunucuya bağlan (ilk seferde "yes")
lsblk                                              # 10G'lık, bağlı olmayan disk: nvme1n1
cd ~/kampusnot && sudo bash iaas/setup.sh /dev/nvme1n1
```

> ⚠️ `setup.sh`'a doğru diski ver: betik boş diski **biçimlendirir**. `lsblk`'ta 8G olan (`nvme0n1`)
> sistem diskidir, 10G olan (`nvme1n1`) ek disktir. Betik daha önce biçimlendirilmiş diske tekrar
> dokunmaz, yani yeniden çalıştırmak güvenlidir.

### 8.4 `iaas/setup.sh` adım adım

| Adım | Ne yapar | Neden |
|---|---|---|
| 1/7 | Ek diski `ext4` ile biçimlendirir (boşsa), `/data`'ya bağlar, `/etc/fstab`'a UUID ile ekler | Sunucu yeniden başlayınca disk kendiliğinden bağlansın |
| 2/7 | `apt` ile Python, Nginx, PostgreSQL kurar | Yazılım yığını |
| 3/7 | PostgreSQL'in veri dizinini `/data/postgresql`'e taşır | Veri tabanı da kalıcı ek diskte dursun |
| 4/7 | Veri tabanı + kullanıcı oluşturur; rastgele DB parolasını ve `SECRET_KEY`'i `/etc/kampusnot.env`'e yazar (izin: 600) | Sırlar koda değil, yalnızca root'un okuyabildiği dosyaya |
| 5/7 | Kodu `/opt/kampusnot`'a kopyalar, sanal ortam kurar, `/data/uploads`'u oluşturur | Uygulama ayrı, yetkisiz bir `kampusnot` kullanıcısıyla çalışır |
| 6/7 | `kampusnot.service`'i systemd'ye kurar ve başlatır | Gunicorn çökerse 3 sn sonra yeniden başlar; sunucu açılınca otomatik başlar |
| 7/7 | Nginx'i ayarlar (80 → `127.0.0.1:8000`, 12 MB yükleme) | Dışarıya yalnızca Nginx açık |

### 8.5 Doğrulama ve sunucuda işe yarar komutlar

```bash
curl http://localhost/api/health                    # "ortam": "IaaS - AWS EC2" görmelisin
sudo ls -lh /data/uploads                           # yüklenen PDF'ler EBS diskinde
df -h /data                                         # 10 GB'lık disk bağlı
systemctl status kampusnot nginx postgresql --no-pager
sudo journalctl -u kampusnot -n 50 --no-pager       # uygulama günlükleri / hatalar
sudo systemctl restart kampusnot                    # uygulamayı yeniden başlat
```

### 8.6 Kod değişince güncelleme

Mac'ten 8.3'teki `rsync` komutunu tekrar çalıştır, sonra sunucuda:

```bash
cd ~/kampusnot && sudo bash iaas/setup.sh /dev/nvme1n1
```

Disk yeniden biçimlendirilmez; veri tabanı, PDF'ler ve parolalar korunur.

---

## 9. Bölüm 2 — PaaS: Render kurulumu

### 9.1 Neden Render?

GitHub deposuna bağlanıp her `git push`'ta otomatik derleyip yayımlıyor; yönetilen PostgreSQL,
otomatik HTTPS ve ücretsiz katman sunuyor; tüm yapılandırma tek bir dosyada (`render.yaml`) duruyor
(*altyapı kod olarak*).

### 9.2 Adımlar

1. Kodu GitHub'a gönder (`render.yaml` deponun kökünde olmalı):
   ```bash
   git add . && git commit -m "KampusNot" && git push
   ```
   İlk seferde `git push` parola sorarsa GitHub hesap parolası çalışmaz: **GitHub → Settings →
   Developer settings → Personal access tokens → Generate new token (classic)** → `repo` yetkisi →
   çıkan token'ı parola yerine yapıştır.
2. **render.com → Sign in with GitHub → New + → Blueprint →** depoyu seç.
3. Render, `render.yaml`'ı okuyup iki şey oluşturacağını gösterir: `kampusnot-db` (PostgreSQL) ve
   `kampusnot` (web servisi) → **Deploy Blueprint**.
4. Servisin **Logs** sekmesinde `pip install` ve ardından `gunicorn` başlangıcı görünür. Durum **Live** olunca
   adres hazırdır: **https://kampusnot.onrender.com**
5. Doğrulama: `https://kampusnot.onrender.com/api/health` → `"ortam": "PaaS - Render"`, `"dosya_deposu": "Veri tabanı"`.

### 9.3 `render.yaml` ne söylüyor?

| Satır | Anlamı | IaaS'taki karşılığı |
|---|---|---|
| `runtime: python`, `PYTHON_VERSION` | Python 3.12 çalışma zamanını platform hazırlar | `apt install python3` |
| `buildCommand: pip install -r requirements.txt` | Bağımlılıkları kurar | `setup.sh` adım 5 |
| `startCommand: gunicorn … --bind 0.0.0.0:$PORT` | Uygulamayı başlatır | `kampusnot.service` (systemd) |
| `healthCheckPath: /api/health` | 200 gelmezse yeni sürüme trafik verilmez, çöken servis yeniden başlatılır | systemd `Restart=always` |
| `SECRET_KEY: generateValue: true` | Gizli anahtarı platform üretir ve saklar | `setup.sh` → `openssl rand` |
| `DATABASE_URL: fromDatabase` | Veri tabanının adresini platform bağlar | `setup.sh` adım 4 + `/etc/kampusnot.env` |
| `databases: kampusnot-db` | Yönetilen PostgreSQL | `apt install postgresql` + diske taşıma |

### 9.4 Kod değişince güncelleme

```bash
git add . && git commit -m "değişiklik açıklaması" && git push
```

Render yeni sürümü kendisi derleyip yayımlar (~2 dakika). Sunucuya bağlanmak gerekmez.

### 9.5 Ücretsiz plan sınırları

- Web servisi 15 dakika boşta kalınca **uyur**; ilk istek ~1 dakika sürer. Sunumdan önce adresi bir kez açın.
- Ücretsiz PostgreSQL **30 gün** sonra sona erer ve **1 GB** ile sınırlıdır.
- Render'daki veri tabanı AWS'dekinden ayrıdır; kullanıcılar ve notlar iki ortam arasında paylaşılmaz.

---

## 10. IaaS ve PaaS karşılaştırması

### Kim ne yaptı?

| Süreç | Görev | IaaS (AWS EC2) | PaaS (Render) |
|---|---|---|---|
| Kurulum | Sanal donanım, ağ, fiziksel güvenlik | Sağlayıcı | Sağlayıcı |
| | İşletim sistemi, güvenlik grubu | **Ekip** | Sağlayıcı |
| | Gizli anahtar ve DB parolası | **Ekip** (`kampusnot.env`) | Sağlayıcı (otomatik) |
| | Python, Nginx, PostgreSQL kurulumu | **Ekip** | Sağlayıcı |
| | PDF dosya depolama | **Ekip** (EBS diski) | Sağlayıcı (yönetilen DB) |
| Dağıtım | Kodu sunucuya taşıma | **Ekip** (`rsync`) | Sağlayıcı (`git push`) |
| | Süreç yönetimi | **Ekip** (systemd) | Sağlayıcı |
| | HTTPS sertifikası | **Ekip** (yapılmadı) | Sağlayıcı (otomatik) |
| Bakım | İşletim sistemi güncellemeleri | **Ekip** | Sağlayıcı |
| | Yedekleme | **Ekip** (EBS snapshot) | Sağlayıcı |
| | Ölçekleme ve izleme | **Ekip** | Sağlayıcı (panel) |
| Her ikisi | Uygulama kodu ve veri | **Ekip** | **Ekip** |

### Elle kurduğumuz bileşen PaaS'ta nasıl sağlandı?

| IaaS'ta biz kurduk | PaaS'ta platform sağladı |
|---|---|
| PostgreSQL: `apt install` + veri dizinini EBS'ye taşıma + kullanıcı/parola | Yönetilen PostgreSQL; `DATABASE_URL` otomatik bağlandı |
| Nginx ters vekil (80 → 8000) | Render yük dengeleyicisi + Cloudflare + otomatik HTTPS |
| systemd servis dosyası (yeniden başlatma) | `startCommand` + sağlık denetimi |
| `rsync` + `setup.sh` ile dağıtım | `git push` → otomatik build ve deploy |
| PDF'ler için EBS diski + snapshot | PDF'ler yönetilen PostgreSQL'de, yedekleri platformda |

| | IaaS | PaaS |
|---|---|---|
| Kurulum süresi (bu projede) | ≈ 30 dk | ≈ 10 dk |
| Kontrol | Tam: her katmanı seçip ayarladık | Sınırlı: işletim sistemine, PostgreSQL ayarlarına erişim yok |
| Sorumluluk | Güvenlik, güncelleme, yedek bizde | Çoğu platformda |
| Ne zaman? | Özel yapılandırma, tam kontrol gerektiğinde | Hızlı yayın, küçük ekip |

---

## 11. Karşılaştığımız sorunlar ve çözümleri

| Sorun | Neden | Çözüm |
|---|---|---|
| AWS'de "Region Europe (Frankfurt) unavailable" | Ücretsiz plan hesabı tek bölgeye (Stockholm) atanmış | Stockholm'de (`eu-north-1`) kurduk. "Activate advanced features" ücretli plana geçiştir, basılmadı. |
| İlk kurulum sonunda **502 Bad Gateway**, günlükte `duplicate key … pg_type_typname_nsp_index` | Gunicorn'un 2 işçisi aynı anda tablo oluşturmaya çalıştı | `init_db()`'ye PostgreSQL kilidi (`pg_advisory_lock`) eklendi; artık şemayı tek işçi kuruyor |
| `git push` → `Repository not found … KULLANICI-ADIN` | Uzak depo adresi örnek adla kaydedilmişti | `git remote set-url origin https://github.com/<kullanıcı>/kampusnot.git` |
| `ssh`: "Are you sure you want to continue connecting?" | Sunucuya ilk bağlantı | `yes` yazmak yeterli |
| Tarayıcı AWS adresini açmıyor / "bağlantı güvenli değil" | Chrome adresi `https`'e çeviriyor; AWS sunucusunda HTTPS yok | Adresi `http://` ile yaz veya "Siteye devam et" |
| Yerelde `Port 5000 is in use` / tarayıcıda `403` | Mac'te AirPlay alıcısı 5000 numaralı portu kullanıyor | `PORT=8080` ile başlat ([bölüm 2](#2-kendi-bilgisayarında-çalıştırma)) |
| Render ilk açılışta çok yavaş | Ücretsiz servis boşta uyuyor | Sunumdan birkaç dakika önce adresi aç |
| Sunucu durdurulup açılınca adres değişti | Elastic IP yok; genel IP her başlatmada yeniden atanır | Sunucuyu durdurma ya da Elastic IP bağla |

---

## 12. Sunum

Sunum dosyası depoda değil, ekipte ayrı paylaşılıyor: `YMH437_KampusNot_Sunum.pptx` (16 slayt, 20 dk).
Konuşmacı notları PowerPoint'te **Görünüm → Notlar** ile görünür; her slaytta ne söyleneceği ve süresi yazılı.

| Bölüm | Slaytlar | Konuşmacı |
|---|---|---|
| Giriş, amaç, mimari | 1–4 | Konuşmacı 1 |
| IaaS altyapısı, kurulum, canlı demo | 5–9 | Konuşmacı 1 |
| PaaS ortamı, yayımlama, canlı demo | 10–13 | Konuşmacı 2 |
| Karşılaştırma, sonuç, soru-cevap | 14–16 | Konuşmacı 2 |

**Canlı demo akışı:**
1. İki adresi yan yana sekmelerde aç; sayfa altındaki **Çalışan ortam** satırlarını göster.
2. IaaS: kayıt ol → PDF yükle → aç → sunucuda `sudo ls -lh /data/uploads`.
3. PaaS: (ayrı veri tabanı olduğu için) yeniden kayıt ol → PDF yükle → `/api/health`'te `"dosya_deposu": "Veri tabanı"`.

---

## 13. Sunumdan sonra temizlik

Ücret oluşmaması için:

- **AWS:** EC2 → Instances → `kampusnot-iaas` → *Instance state → Terminate* · Volumes → 10 GiB disk →
  *Delete* · (aldıysanız) Elastic IP → *Disassociate*, sonra *Release*. Kullanılmayan Elastic IP de ücretlendirilir.
- **Render:** `kampusnot` servisi ve `kampusnot-db` veri tabanı → *Settings → Delete*.

---

*YMH437 Bulut Bilişim · 2026-2027 Güz · Ankara Üniversitesi Yazılım Mühendisliği*
