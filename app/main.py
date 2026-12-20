"""KampüsNot — ders notu paylaşım uygulaması (YMH437 Bulut Bilişim dönem projesi).

Öğrenciler ders notlarını PDF olarak yükler (isteğe bağlı kısa açıklamayla),
derse göre filtreler ve faydalı bulduklarını oylar.

Kullanıcılar kullanıcı adı + en az 8 karakterlik parola ile kayıt olup giriş yapar.
  - Notları herkes görebilir ve PDF'leri açabilir.
  - Not eklemek, oy vermek ve silmek için giriş gerekir.
  - Bir notu yalnızca onu ekleyen kullanıcı silebilir.
  - Her kullanıcı bir nota yalnızca bir kez "faydalı" oyu verebilir.

Aynı kod hem IaaS (sanal sunucu) hem PaaS ortamında çalışır.
Hangi ortamda çalıştığı DEPLOY_ENV ortam değişkeniyle gösterilir.
"""
import io
import os
import platform
import re
import secrets
import socket
import time
from datetime import timedelta
from functools import wraps

from flask import Flask, abort, g, jsonify, redirect, render_template, request, send_file, session, url_for

from app import db

START_TIME = time.time()
DEPLOY_ENV = os.environ.get("DEPLOY_ENV", "Yerel")  # "IaaS - AWS EC2", "PaaS - Render" ...
MAX_FILE_MB = 10
MIN_PASSWORD = 8
USERNAME_RE = re.compile(r"^[a-z0-9_.]{3,30}$")


def _secret_key():
    """Oturum çerezini imzalayan anahtar.

    IaaS'ta /etc/kampusnot.env, PaaS'ta Render ortam değişkeni (SECRET_KEY) verir.
    Yerelde tanımlı değilse DATA_DIR altında bir kez üretilip saklanır; böylece
    sunucu yeniden başlasa da (ve birden çok Gunicorn işçisinde) oturumlar düşmez.
    """
    key = os.environ.get("SECRET_KEY")
    if key:
        return key
    os.makedirs(db.DATA_DIR, exist_ok=True)
    path = os.path.join(db.DATA_DIR, "secret_key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
        os.chmod(path, 0o600)
    with open(path) as f:
        return f.read().strip()


app = Flask(__name__)
app.json.ensure_ascii = False  # Türkçe karakterler JSON'da okunur kalsın
app.config.update(
    MAX_CONTENT_LENGTH=(MAX_FILE_MB + 1) * 1024 * 1024,
    SECRET_KEY=_secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
)
db.init_db()


# ---------- Oturum ----------

@app.before_request
def load_user():
    uid = session.get("uid")
    g.user = db.get_user(uid) if uid else None
    if uid and not g.user:
        session.clear()


def _login(user):
    session.clear()
    session.permanent = True
    session["uid"] = user["id"]


def login_required(view):
    """Giriş yapılmamışsa web isteklerini giriş sayfasına yönlendirir, API'ye 401 döner."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user:
            return view(*args, **kwargs)
        if request.path.startswith("/api/"):
            return jsonify(hata="Bu işlem için giriş yapmalısınız"), 401
        return redirect(url_for("login_page"))
    return wrapper


def _validate_credentials(data, new_account):
    username = str(data.get("username", "") or "").strip().lower()
    password = str(data.get("password", "") or "")
    errors = []
    if new_account:
        if not USERNAME_RE.match(username):
            errors.append("Kullanıcı adı 3-30 karakter olmalı; yalnızca küçük harf, rakam, '_' ve '.' içerebilir")
        if len(password) < MIN_PASSWORD:
            errors.append(f"Parola en az {MIN_PASSWORD} karakter olmalı")
        elif len(password) > 128:
            errors.append("Parola en fazla 128 karakter olabilir")
    elif not username or not password:
        errors.append("Kullanıcı adı ve parola gerekli")
    return username, password, errors


# ---------- Doğrulama ----------

LIMITS = {"course": 40, "title": 120, "content": 2000}
REQUIRED = ("course", "title")


def _validate(data, upload):
    """Form/JSON alanlarını ve (varsa) yüklenen PDF'i doğrular."""
    clean, errors = {}, []
    for field, limit in LIMITS.items():
        value = str(data.get(field, "") or "").strip()
        if field in REQUIRED and not value:
            errors.append(f"'{field}' alanı boş olamaz")
        elif len(value) > limit:
            errors.append(f"'{field}' en fazla {limit} karakter olabilir")
        clean[field] = value
    clean["course"] = clean["course"].upper()

    file_name, file_data = None, None
    if upload is not None and upload.filename:
        file_name = os.path.basename(upload.filename.replace("\\", "/"))[:150]
        file_data = upload.read()
        if not file_name.lower().endswith(".pdf") or not file_data.startswith(b"%PDF"):
            errors.append("Yalnızca PDF dosyası yüklenebilir")
        elif len(file_data) > MAX_FILE_MB * 1024 * 1024:
            errors.append(f"PDF en fazla {MAX_FILE_MB} MB olabilir")
    if not clean["content"] and not file_data:
        errors.append("Bir PDF yükleyin ya da not metni yazın")
    clean["file_name"], clean["file_data"] = file_name, file_data
    return clean, errors


@app.template_filter("boyut")
def human_size(n):
    if not n:
        return ""
    if n >= 1024 * 1024:
        return f"{n / 1048576:.1f} MB"
    return f"{max(1, n // 1024)} KB"


def _env_info():
    return {
        "ortam": DEPLOY_ENV,
        "sunucu": socket.gethostname(),
        "isletim_sistemi": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "veritabani": db.db_kind(),
        "dosya_deposu": db.storage_kind(),
        "calisma_suresi_sn": int(time.time() - START_TIME),
    }


def _uid():
    return g.user["id"] if g.user else None


def _page(errors=(), form=None, status=200, course=None):
    return render_template(
        "index.html",
        notes=db.list_notes(course, _uid()),
        courses=db.list_courses(),
        selected=course,
        env=_env_info(),
        errors=list(errors),
        form=form or {},
        max_mb=MAX_FILE_MB,
    ), status


@app.errorhandler(413)
def too_large(_e):
    msg = f"Dosya çok büyük (en fazla {MAX_FILE_MB} MB)"
    if request.path.startswith("/api/"):
        return jsonify(hatalar=[msg]), 413
    return _page([msg], status=413)


# ---------- Web arayüzü: hesap ----------

@app.route("/kayit", methods=["GET", "POST"])
def register_page():
    if g.user:
        return redirect(url_for("index"))
    errors, username = [], ""
    if request.method == "POST":
        username, password, errors = _validate_credentials(request.form, new_account=True)
        if not errors and password != request.form.get("password2", ""):
            errors.append("Parolalar eşleşmiyor")
        if not errors:
            user = db.create_user(username, password)
            if user:
                _login(user)
                return redirect(url_for("index"))
            errors.append("Bu kullanıcı adı alınmış")
    return render_template("auth.html", mode="kayit", errors=errors, username=username,
                           min_pw=MIN_PASSWORD, env=_env_info()), (400 if errors else 200)


@app.route("/giris", methods=["GET", "POST"])
def login_page():
    if g.user:
        return redirect(url_for("index"))
    errors, username = [], ""
    if request.method == "POST":
        username, password, errors = _validate_credentials(request.form, new_account=False)
        if not errors:
            user = db.check_login(username, password)
            if user:
                _login(user)
                return redirect(url_for("index"))
            errors.append("Kullanıcı adı veya parola hatalı")
    return render_template("auth.html", mode="giris", errors=errors, username=username,
                           min_pw=MIN_PASSWORD, env=_env_info()), (400 if errors else 200)


@app.post("/cikis")
def logout_page():
    session.clear()
    return redirect(url_for("index"))


# ---------- Web arayüzü: notlar ----------

@app.get("/")
def index():
    return _page(course=request.args.get("ders") or None)


@app.post("/notlar")
@login_required
def create_note_form():
    clean, errors = _validate(request.form, request.files.get("pdf"))
    if errors:
        return _page(errors, form=clean, status=400)
    db.add_note(**clean, author=g.user["username"], user_id=_uid())
    return redirect(url_for("index", ders=clean["course"]))


@app.post("/notlar/<int:note_id>/begen")
@login_required
def like_note_form(note_id):
    note, _ = db.like_note(note_id, _uid())
    if not note:
        abort(404)
    return redirect(request.referrer or url_for("index"))


@app.post("/notlar/<int:note_id>/sil")
@login_required
def delete_note_form(note_id):
    result = db.delete_note(note_id, _uid())
    if result == "yok":
        abort(404)
    if result == "yetkisiz":
        abort(403)
    return redirect(request.referrer or url_for("index"))


@app.get("/notlar/<int:note_id>/pdf")
def download_pdf(note_id):
    found = db.get_file(note_id)
    if not found:
        abort(404)
    name, data = found
    return send_file(io.BytesIO(data), mimetype="application/pdf", download_name=name, as_attachment=False)


# ---------- REST API ----------

@app.get("/api/health")
def health():
    return jsonify(durum="calisiyor", **_env_info())


@app.post("/api/register")
def api_register():
    username, password, errors = _validate_credentials(request.get_json(silent=True) or {}, new_account=True)
    if errors:
        return jsonify(hatalar=errors), 400
    user = db.create_user(username, password)
    if not user:
        return jsonify(hata="Bu kullanıcı adı alınmış"), 409
    _login(user)
    return jsonify(user), 201


@app.post("/api/login")
def api_login():
    username, password, errors = _validate_credentials(request.get_json(silent=True) or {}, new_account=False)
    if errors:
        return jsonify(hatalar=errors), 400
    user = db.check_login(username, password)
    if not user:
        return jsonify(hata="Kullanıcı adı veya parola hatalı"), 401
    _login(user)
    return jsonify(user)


@app.post("/api/logout")
def api_logout():
    session.clear()
    return "", 204


@app.get("/api/me")
@login_required
def api_me():
    return jsonify(g.user)


@app.get("/api/notes")
def api_list():
    notes = db.list_notes(request.args.get("course"), _uid())
    return jsonify(adet=len(notes), notlar=notes)


@app.get("/api/notes/<int:note_id>")
def api_get(note_id):
    note = db.get_note(note_id, _uid())
    if not note:
        return jsonify(hata="Not bulunamadı"), 404
    return jsonify(note)


@app.post("/api/notes")
@login_required
def api_create():
    """JSON (yalnızca metin) veya multipart/form-data (alanlar + 'pdf' dosyası) kabul eder."""
    if request.is_json:
        clean, errors = _validate(request.get_json(silent=True) or {}, None)
    else:
        clean, errors = _validate(request.form, request.files.get("pdf"))
    if errors:
        return jsonify(hatalar=errors), 400
    return jsonify(db.add_note(**clean, author=g.user["username"], user_id=_uid())), 201


@app.post("/api/notes/<int:note_id>/like")
@login_required
def api_like(note_id):
    note, added = db.like_note(note_id, _uid())
    if not note:
        return jsonify(hata="Not bulunamadı"), 404
    if not added:
        return jsonify(hata="Bu nota zaten oy verdiniz", **note), 409
    return jsonify(note)


@app.delete("/api/notes/<int:note_id>")
@login_required
def api_delete(note_id):
    result = db.delete_note(note_id, _uid())
    if result == "yok":
        return jsonify(hata="Not bulunamadı"), 404
    if result == "yetkisiz":
        return jsonify(hata="Bu notu yalnızca ekleyen kişi silebilir"), 403
    return "", 204


@app.get("/api/courses")
def api_courses():
    return jsonify(db.list_courses())


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
