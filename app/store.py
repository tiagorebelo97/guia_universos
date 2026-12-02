"""SQLite persistence: TMDB matches, API cache, draws, snoozes, settings."""
import json
import os
import sqlite3
import threading
import time

DATA_DIR = os.environ.get("DATA_DIR", "/data")
os.makedirs(DATA_DIR, exist_ok=True)
_lock = threading.Lock()
_conn = sqlite3.connect(os.path.join(DATA_DIR, "guia.db"), check_same_thread=False)
_conn.row_factory = sqlite3.Row
_conn.executescript("""
CREATE TABLE IF NOT EXISTS match (item_id TEXT PRIMARY KEY, media_type TEXT, tmdb_id INTEGER, manual INTEGER DEFAULT 0, title TEXT);
CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, v TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS draws (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ukey TEXT, item_id TEXT, label TEXT);
CREATE TABLE IF NOT EXISTS snooze (ukey TEXT PRIMARY KEY, until REAL);
CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, k TEXT, title TEXT, detail TEXT, plex TEXT, read INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS requests (k TEXT PRIMARY KEY, ts REAL, media_type TEXT, tmdb INTEGER, seasons TEXT, title TEXT, done INTEGER DEFAULT 0);
""")
_conn.commit()


def q(sql, args=()):
    with _lock:
        return [dict(r) for r in _conn.execute(sql, args).fetchall()]


def x(sql, args=()):
    with _lock:
        _conn.execute(sql, args)
        _conn.commit()


def cache_get(k, max_age):
    r = q("SELECT v, ts FROM cache WHERE k=?", (k,))
    if r and time.time() - r[0]["ts"] < max_age:
        return json.loads(r[0]["v"])
    return None


def cache_get_any(k):
    r = q("SELECT v FROM cache WHERE k=?", (k,))
    return json.loads(r[0]["v"]) if r else None


def cache_set(k, v):
    x("INSERT OR REPLACE INTO cache (k, v, ts) VALUES (?,?,?)", (k, json.dumps(v), time.time()))


def setting(k, default=None):
    r = q("SELECT v FROM settings WHERE k=?", (k,))
    return json.loads(r[0]["v"]) if r else default


def set_setting(k, v):
    x("INSERT OR REPLACE INTO settings (k, v) VALUES (?,?)", (k, json.dumps(v)))
