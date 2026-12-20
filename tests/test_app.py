import importlib
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _make_client(tmp_path, monkeypatch, upload_dir):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "db"))
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    if upload_dir:
        monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    else:
        monkeypatch.delenv("UPLOAD_DIR", raising=False)
    import app.db, app.main
    importlib.reload(app.db)
    importlib.reload(app.main)
    return app.main.app.test_client()


def _signup(c, name="ali", pw="parola123"):
    r = c.post("/api/register", json={"username": name, "password": pw})
    assert r.status_code == 201, r.json
    return r.json


@pytest.fixture
def anon(tmp_path, monkeypatch):
    return _make_client(tmp_path, monkeypatch, upload_dir=False)


@pytest.fixture
def client(anon):
    _signup(anon)
    return anon


def _other(c, name="veli"):
    o = c.application.test_client()
    _signup(o, name)
    return o


def test_health(anon):
    r = anon.get("/api/health")
    assert r.status_code == 200
    assert r.json["durum"] == "calisiyor"
    assert r.json["veritabani"] == "SQLite"
    assert r.json["dosya_deposu"] == "Veri tabanı"


# ---------- Hesaplar ----------

def test_register_rules(anon):
    assert anon.post("/api/register", json={"username": "ali", "password": "1234567"}).status_code == 400  # 7 karakter
    assert anon.post("/api/register", json={"username": "a b", "password": "12345678"}).status_code == 400
    assert anon.post("/api/register", json={"username": "Ali", "password": "12345678"}).status_code == 201
    assert anon.application.test_client().post(
        "/api/register", json={"username": "ali", "password": "abcdefgh"}).status_code == 409   # alınmış


def test_login_logout(anon):
    _signup(anon, "ayse", "gizli-parola")
    assert anon.get("/api/me").json["username"] == "ayse"
    assert anon.post("/api/logout").status_code == 204
    assert anon.get("/api/me").status_code == 401
    assert anon.post("/api/login", json={"username": "ayse", "password": "yanlis-parola"}).status_code == 401
    assert anon.post("/api/login", json={"username": "AYSE", "password": "gizli-parola"}).status_code == 200
    assert anon.get("/api/me").json["username"] == "ayse"


def test_password_not_stored_plain(client):
    import app.db
    conn = app.db._connect()
    row = conn.execute("SELECT password_hash FROM users").fetchone()
    conn.close()
    assert "parola123" not in row["password_hash"]


def test_web_register_and_login(anon):
    assert anon.get("/giris").status_code == 200
    r = anon.post("/kayit", data={"username": "zeynep", "password": "12345678", "password2": "87654321"})
    assert r.status_code == 400 and "eşleşmiyor" in r.get_data(as_text=True)
    r = anon.post("/kayit", data={"username": "zeynep", "password": "12345678", "password2": "12345678"})
    assert r.status_code == 302
    assert "👤 zeynep" in anon.get("/").get_data(as_text=True)
    anon.post("/cikis")
    assert "Giriş yap" in anon.get("/").get_data(as_text=True)
    assert anon.post("/giris", data={"username": "zeynep", "password": "xxxxxxxx"}).status_code == 400
    assert anon.post("/giris", data={"username": "zeynep", "password": "12345678"}).status_code == 302


def test_anonymous_can_read_but_not_write(client):
    note = client.post("/api/notes", json={"course": "YMH437", "title": "t", "content": "c"}).json
    anon = client.application.test_client()
    assert anon.get("/api/notes").json["adet"] == 1
    assert anon.post("/api/notes", json={"course": "X", "title": "t", "content": "c"}).status_code == 401
    assert anon.post(f"/api/notes/{note['id']}/like").status_code == 401
    assert anon.delete(f"/api/notes/{note['id']}").status_code == 401
    assert anon.post("/notlar", data={"course": "X", "title": "t", "content": "c"}).status_code == 302  # girişe yönlendir
    assert anon.get("/api/notes").json["adet"] == 1


# ---------- Notlar ----------

def test_create_list_like_delete(client):
    r = client.post("/api/notes", json={"course": "ymh437", "title": "IaaS", "content": "Sanal sunucu"})
    assert r.status_code == 201
    note = r.json
    assert note["course"] == "YMH437" and note["likes"] == 0 and note["has_file"] is False
    assert note["author"] == "ali" and note["mine"] is True

    assert client.get("/api/notes").json["adet"] == 1
    assert client.get("/api/notes?course=YMH437").json["adet"] == 1
    assert client.get("/api/notes?course=XYZ").json["adet"] == 0
    assert client.post(f"/api/notes/{note['id']}/like").json["likes"] == 1
    assert client.get("/api/courses").json == [{"course": "YMH437", "n": 1}]
    assert client.delete(f"/api/notes/{note['id']}").status_code == 204
    assert client.get(f"/api/notes/{note['id']}").status_code == 404


def test_validation(client):
    r = client.post("/api/notes", json={"course": "", "title": "x"})
    assert r.status_code == 400
    # ders boş + ne PDF ne metin var
    assert len(r.json["hatalar"]) == 2


def test_one_vote_per_user(client):
    note = client.post("/api/notes", json={"course": "YMH437", "title": "t", "content": "c"}).json
    url = f"/api/notes/{note['id']}/like"
    assert client.post(url).json["likes"] == 1
    r = client.post(url)                       # aynı kullanıcı ikinci kez
    assert r.status_code == 409 and r.json["likes"] == 1
    assert client.post(f"/notlar/{note['id']}/begen").status_code == 302   # web formu da saymaz
    assert client.get(f"/api/notes/{note['id']}").json["likes"] == 1
    assert _other(client).post(url).json["likes"] == 2
    # aynı kullanıcı başka tarayıcıdan girse de ikinci oyu sayılmaz
    again = client.application.test_client()
    again.post("/api/login", json={"username": "ali", "password": "parola123"})
    assert again.post(url).status_code == 409
    assert client.get(f"/api/notes/{note['id']}").json["liked"] is True


def test_only_owner_can_delete(client):
    note = client.post("/api/notes", json={"course": "YMH437", "title": "t", "content": "c"}).json
    other = _other(client)
    assert other.get(f"/api/notes/{note['id']}").json["mine"] is False
    assert other.delete(f"/api/notes/{note['id']}").status_code == 403
    assert other.post(f"/notlar/{note['id']}/sil").status_code == 403
    assert "Sil</button>" not in other.get("/").get_data(as_text=True)
    assert "Sil</button>" in client.get("/").get_data(as_text=True)
    assert client.post(f"/notlar/{note['id']}/sil").status_code == 302
    assert client.get(f"/api/notes/{note['id']}").status_code == 404


@pytest.mark.parametrize("upload_dir", [False, True], ids=["pdf-veritabaninda", "pdf-diskte"])
def test_pdf_upload_download_delete(tmp_path, monkeypatch, upload_dir):
    c = _make_client(tmp_path, monkeypatch, upload_dir)
    _signup(c)
    r = c.post("/api/notes", data={"course": "YMH437", "title": "Hafta 5",
                                   "pdf": (io.BytesIO(PDF), "hafta5_bulut.pdf")},
               content_type="multipart/form-data")
    assert r.status_code == 201, r.json
    note = r.json
    assert note["has_file"] and note["file_name"] == "hafta5_bulut.pdf" and note["file_size"] == len(PDF)
    assert "file_key" not in note

    d = c.application.test_client().get(f"/notlar/{note['id']}/pdf")   # girişsiz de açılır
    assert d.status_code == 200 and d.mimetype == "application/pdf" and d.data == PDF

    if upload_dir:
        assert len(os.listdir(tmp_path / "uploads")) == 1
    assert c.delete(f"/api/notes/{note['id']}").status_code == 204
    assert c.get(f"/notlar/{note['id']}/pdf").status_code == 404
    if upload_dir:
        assert os.listdir(tmp_path / "uploads") == []


def test_rejects_non_pdf(client):
    r = client.post("/api/notes", data={"course": "YMH437", "title": "x",
                                        "pdf": (io.BytesIO(b"MZ fake exe"), "virus.pdf")},
                    content_type="multipart/form-data")
    assert r.status_code == 400 and "PDF" in r.json["hatalar"][0]
    r = client.post("/api/notes", data={"course": "YMH437", "title": "x",
                                        "pdf": (io.BytesIO(PDF), "not.docx")},
                    content_type="multipart/form-data")
    assert r.status_code == 400


def test_rejects_too_large(client):
    big = PDF + b"0" * (12 * 1024 * 1024)
    r = client.post("/api/notes", data={"course": "YMH437", "title": "x",
                                        "pdf": (io.BytesIO(big), "buyuk.pdf")},
                    content_type="multipart/form-data")
    assert r.status_code == 413


def test_web_form_with_pdf(client):
    r = client.post("/notlar", data={"course": "YMH437", "title": "Başlık", "content": "",
                                     "pdf": (io.BytesIO(PDF), "ders_notu.pdf")},
                    content_type="multipart/form-data")
    assert r.status_code == 302
    page = client.get("/").get_data(as_text=True)
    assert "Başlık" in page and "YMH437 (1)" in page and "ders_notu.pdf" in page and "/notlar/1/pdf" in page
    assert client.post("/notlar", data={}).status_code == 400
    assert client.post("/notlar/999/begen").status_code == 404


def test_survives_db_file_deleted_while_running(client, tmp_path):
    """Yerel SQLite dosyası sunucu çalışırken silinirse sayfa 500 vermemeli."""
    os.remove(tmp_path / "db" / "kampusnot.db")
    r = client.get("/")          # oturum çerezinde eski kullanıcı var
    assert r.status_code == 200
    assert "Giriş yap" in r.get_data(as_text=True)
    _signup(client, "yeni")
    assert client.post("/api/notes", json={"course": "X", "title": "t", "content": "c"}).status_code == 201
