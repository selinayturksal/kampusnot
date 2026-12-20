"""Veri tabanı ve dosya depolama katmanı.

Veri tabanı:
  DATABASE_URL tanımlıysa PostgreSQL (IaaS'ta elle kurulan, PaaS'ta yönetilen),
  değilse yerel geliştirme için DATA_DIR altındaki SQLite dosyası.

PDF dosyaları:
  UPLOAD_DIR tanımlıysa dosyalar diske yazılır (IaaS: EBS diski /data/uploads).
  Tanımlı değilse dosyalar veri tabanında saklanır (PaaS: Render'ın ücretsiz
  servisinde disk geçicidir, yeniden başlatmada silinir; veri tabanı kalıcıdır).

Tablolar:
  users  — kullanıcı adı + parola özeti (parolanın kendisi saklanmaz)
  notes  — ders notları; user_id notu ekleyen kullanıcıdır
  likes  — (not, kullanıcı) çifti tekildir: her kullanıcı bir nota bir kez oy verir
  files  — PDF'ler veri tabanında tutulduğunda içerikleri
"""
import os
import sqlite3
import uuid
from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

DATABASE_URL = os.environ.get("DATABASE_URL", "")
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(__file__), "..", "data"))
UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "")

USE_PG = DATABASE_URL.startswith(("postgres://", "postgresql://"))

if USE_PG:
    import psycopg2
    import psycopg2.errors
    import psycopg2.extras


def db_kind():
    return "PostgreSQL" if USE_PG else "SQLite"


def storage_kind():
    return f"Disk ({UPLOAD_DIR})" if UPLOAD_DIR else "Veri tabanı"


def _connect():
    if USE_PG:
        return psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, "kampusnot.db")
    fresh = not os.path.exists(path) or os.path.getsize(path) == 0
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    if fresh:
        # Yerel SQLite dosyası sunucu çalışırken silinirse tabloları yeniden kur
        _create_schema(conn)
    return conn


def _ph(sql):
    """SQLite '?' yer tutucusunu PostgreSQL için '%s' yapar."""
    return sql.replace("?", "%s") if USE_PG else sql


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")


def init_db():
    conn = _connect()
    try:
        if USE_PG:
            # Gunicorn işçileri aynı anda açılır; tabloları aynı anda oluşturmaya
            # çalışınca PostgreSQL "duplicate key ... pg_type" hatası verir.
            # Bu kilit, şemayı bir seferde tek işçinin kurmasını sağlar
            # (bağlantı kapanınca kilit kendiliğinden bırakılır).
            cur = conn.cursor()
            cur.execute("SELECT pg_advisory_lock(437437)")
            cur.close()
        _create_schema(conn)
    finally:
        conn.close()
    if UPLOAD_DIR:
        os.makedirs(UPLOAD_DIR, exist_ok=True)


def _create_schema(conn):
    """Tabloları oluşturur (varsa dokunmaz); eski şemaya eksik sütunu ekler."""
    id_col = "SERIAL PRIMARY KEY" if USE_PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
    blob = "BYTEA" if USE_PG else "BLOB"
    cur = conn.cursor()
    cur.execute(
        f"""CREATE TABLE IF NOT EXISTS users (
            id {id_col},
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )"""
    )
    cur.execute(
        f"""CREATE TABLE IF NOT EXISTS notes (
            id {id_col},
            course TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL DEFAULT '',
            author TEXT NOT NULL,
            likes INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            file_name TEXT,
            file_size INTEGER,
            file_key TEXT,
            user_id INTEGER
        )"""
    )
    # Giriş sisteminden önce oluşturulmuş veri tabanlarına sahip sütununu ekle
    if USE_PG:
        cur.execute("ALTER TABLE notes ADD COLUMN IF NOT EXISTS user_id INTEGER")
    else:
        cur.execute("PRAGMA table_info(notes)")
        if "user_id" not in [r["name"] for r in cur.fetchall()]:
            cur.execute("ALTER TABLE notes ADD COLUMN user_id INTEGER")
    cur.execute(
        """CREATE TABLE IF NOT EXISTS likes (
            note_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            PRIMARY KEY (note_id, user_id)
        )"""
    )
    cur.execute(
        f"""CREATE TABLE IF NOT EXISTS files (
            file_key TEXT PRIMARY KEY,
            data {blob} NOT NULL
        )"""
    )
    conn.commit()


# ---------- Kullanıcılar ----------

def create_user(username, password):
    """Yeni kullanıcı oluşturur; kullanıcı adı alınmışsa None döner."""
    pw_hash = generate_password_hash(password)
    conn = _connect()
    try:
        cur = conn.cursor()
        try:
            cur.execute(_ph("INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)"),
                        (username, pw_hash, _now()))
            conn.commit()
        except (sqlite3.IntegrityError,) + ((psycopg2.errors.UniqueViolation,) if USE_PG else ()):
            conn.rollback()
            return None
    finally:
        conn.close()
    return get_user_by_name(username)


def get_user_by_name(username):
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(_ph("SELECT id, username FROM users WHERE username = ?"), (username,))
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_user(user_id):
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(_ph("SELECT id, username FROM users WHERE id = ?"), (user_id,))
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def check_login(username, password):
    """Kullanıcı adı ve parola doğruysa kullanıcıyı, değilse None döner."""
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(_ph("SELECT id, username, password_hash FROM users WHERE username = ?"), (username,))
        row = cur.fetchone()
    finally:
        conn.close()
    if row and check_password_hash(row["password_hash"], password):
        return {"id": row["id"], "username": row["username"]}
    return None


# ---------- Notlar ----------

PUBLIC_FIELDS = ("id", "course", "title", "content", "author", "likes", "created_at", "file_name", "file_size")


def _liked_ids(cur, user_id):
    if not user_id:
        return set()
    cur.execute(_ph("SELECT note_id FROM likes WHERE user_id = ?"), (user_id,))
    return {r["note_id"] for r in cur.fetchall()}


def _public(row, user_id=None, liked=()):
    """Dışarı verilen alanlar. 'mine' ve 'liked' isteği yapan kullanıcıya göre hesaplanır."""
    if row is None:
        return None
    d = dict(row)
    out = {k: d.get(k) for k in PUBLIC_FIELDS}
    out["has_file"] = bool(d.get("file_key"))
    out["mine"] = bool(user_id) and d.get("user_id") == user_id
    out["liked"] = d["id"] in liked
    return out


def list_notes(course=None, user_id=None):
    conn = _connect()
    try:
        cur = conn.cursor()
        if course:
            cur.execute(_ph("SELECT * FROM notes WHERE course = ? ORDER BY id DESC"), (course,))
        else:
            cur.execute("SELECT * FROM notes ORDER BY id DESC")
        rows = cur.fetchall()
        liked = _liked_ids(cur, user_id)
        return [_public(r, user_id, liked) for r in rows]
    finally:
        conn.close()


def list_courses():
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT course, COUNT(*) AS n FROM notes GROUP BY course ORDER BY course")
        return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def _get_row(note_id):
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(_ph("SELECT * FROM notes WHERE id = ?"), (note_id,))
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_note(note_id, user_id=None):
    row = _get_row(note_id)
    if row is None:
        return None
    liked = set()
    if user_id:
        conn = _connect()
        try:
            liked = _liked_ids(conn.cursor(), user_id)
        finally:
            conn.close()
    return _public(row, user_id, liked)


def _save_file(cur, data):
    key = uuid.uuid4().hex
    if UPLOAD_DIR:
        with open(os.path.join(UPLOAD_DIR, key + ".pdf"), "wb") as f:
            f.write(data)
    else:
        blob = psycopg2.Binary(data) if USE_PG else sqlite3.Binary(data)
        cur.execute(_ph("INSERT INTO files (file_key, data) VALUES (?, ?)"), (key, blob))
    return key


def get_file(note_id):
    """(dosya_adı, bayt) döner; dosya yoksa None."""
    row = _get_row(note_id)
    if not row or not row.get("file_key"):
        return None
    key = row["file_key"]
    if UPLOAD_DIR:
        path = os.path.join(UPLOAD_DIR, key + ".pdf")
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            return row["file_name"], f.read()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(_ph("SELECT data FROM files WHERE file_key = ?"), (key,))
        r = cur.fetchone()
        return (row["file_name"], bytes(r["data"])) if r else None
    finally:
        conn.close()


def add_note(course, title, content, author, user_id, file_name=None, file_data=None):
    conn = _connect()
    try:
        cur = conn.cursor()
        key = _save_file(cur, file_data) if file_data else None
        size = len(file_data) if file_data else None
        sql = ("INSERT INTO notes (course, title, content, author, likes, created_at, file_name, file_size, file_key, user_id) "
               "VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?)")
        params = (course, title, content, author, _now(), file_name if file_data else None, size, key, user_id)
        if USE_PG:
            cur.execute(_ph(sql) + " RETURNING id", params)
            new_id = cur.fetchone()["id"]
        else:
            cur.execute(sql, params)
            new_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return get_note(new_id, user_id)


def like_note(note_id, user_id):
    """Oy ekler. (not, yeni_oy_mu) döner; not yoksa (None, False).

    Aynı kullanıcı ikinci kez oy verirse likes tablosundaki birincil anahtar
    eklemeyi engeller ve sayaç artmaz.
    """
    if not _get_row(note_id):
        return None, False
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(_ph("INSERT INTO likes (note_id, user_id) VALUES (?, ?) ON CONFLICT DO NOTHING"),
                    (note_id, user_id))
        added = cur.rowcount == 1
        if added:
            cur.execute(_ph("UPDATE notes SET likes = likes + 1 WHERE id = ?"), (note_id,))
        conn.commit()
    finally:
        conn.close()
    return get_note(note_id, user_id), added


def delete_note(note_id, user_id):
    """Notu yalnızca ekleyen kullanıcı silebilir. 'silindi', 'yok' veya 'yetkisiz' döner."""
    row = _get_row(note_id)
    if not row:
        return "yok"
    if not user_id or row.get("user_id") != user_id:
        return "yetkisiz"
    key = row.get("file_key")
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(_ph("DELETE FROM notes WHERE id = ?"), (note_id,))
        cur.execute(_ph("DELETE FROM likes WHERE note_id = ?"), (note_id,))
        if key and not UPLOAD_DIR:
            cur.execute(_ph("DELETE FROM files WHERE file_key = ?"), (key,))
        conn.commit()
    finally:
        conn.close()
    if key and UPLOAD_DIR:
        try:
            os.remove(os.path.join(UPLOAD_DIR, key + ".pdf"))
        except FileNotFoundError:
            pass
    return "silindi"
