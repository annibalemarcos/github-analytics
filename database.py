"""Camada SQLite: configuracoes, cache da API, snapshots e Traffic diario acumulado."""
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import analytics as an

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "github_analytics.db"
FMT = "%Y-%m-%dT%H:%M:%SZ"

# chave: (tipo, padrao)
SETTINGS_SCHEMA = {
    "github_user": ("str", os.environ.get("GITHUB_USER", "").strip() or "annibalemarcos"),
    "github_token": ("str", ""),
    "password_hash": ("str", ""),
    "metrics": ("list", an.METRIC_KEYS),
    "auto_refresh_min": ("int", 0),
    "cache_ttl_min": ("int", 10),
    "include_forks": ("bool", True),
    "include_archived": ("bool", True),
    "cards": ("list", an.CARD_KEYS),
    "charts": ("list", an.CHART_KEYS),
    "rankings": ("list", an.RANKING_KEYS),
    "ranking_size": ("int", 5),
    "theme": ("str", "light"),
    "default_sort": ("str", "stars"),
    "compare_days": ("int", 1),
    "show_descriptions": ("bool", True),
    "open_first": ("bool", False),
}
PRIVATE_KEYS = {"github_token", "password_hash"}
KEEP_ON_RESET = {"github_user", "github_token", "password_hash"}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS api_cache (key TEXT PRIMARY KEY, payload TEXT NOT NULL, fetched_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    taken_at TEXT NOT NULL,
    owner TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snapshots_owner_taken ON snapshots(owner, taken_at);
CREATE TABLE IF NOT EXISTS snapshot_repos (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    repo TEXT NOT NULL,
    stars INTEGER, forks INTEGER, watchers INTEGER, open_issues INTEGER,
    views INTEGER, views_uniques INTEGER, clones INTEGER, clones_uniques INTEGER,
    commits INTEGER, releases INTEGER, contributors INTEGER,
    PRIMARY KEY (snapshot_id, repo)
);
CREATE INDEX IF NOT EXISTS idx_snaprepos_repo ON snapshot_repos(repo);
CREATE TABLE IF NOT EXISTS traffic_daily (
    owner TEXT NOT NULL, repo TEXT NOT NULL, kind TEXT NOT NULL, day TEXT NOT NULL,
    count INTEGER NOT NULL, uniques INTEGER NOT NULL,
    PRIMARY KEY (owner, repo, kind, day)
);
CREATE TABLE IF NOT EXISTS traffic_referrers (
    owner TEXT NOT NULL, repo TEXT NOT NULL, day TEXT NOT NULL, referrer TEXT NOT NULL,
    count INTEGER NOT NULL, uniques INTEGER NOT NULL,
    PRIMARY KEY (owner, repo, day, referrer)
);
CREATE TABLE IF NOT EXISTS traffic_paths (
    owner TEXT NOT NULL, repo TEXT NOT NULL, day TEXT NOT NULL, path TEXT NOT NULL, title TEXT,
    count INTEGER NOT NULL, uniques INTEGER NOT NULL,
    PRIMARY KEY (owner, repo, day, path)
);
CREATE TABLE IF NOT EXISTS traffic_meta (
    owner TEXT NOT NULL, repo TEXT NOT NULL, collected_at TEXT NOT NULL,
    PRIMARY KEY (owner, repo)
);
"""


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA foreign_keys=ON")
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def _encode(kind, value):
    if kind == "bool":
        return "1" if value else "0"
    if kind in ("list", "int"):
        return json.dumps(value)
    return str(value)


def _decode(kind, raw, default):
    if raw is None:
        return list(default) if kind == "list" else default
    try:
        if kind == "int":
            return int(json.loads(raw))
        if kind == "bool":
            return raw == "1"
        if kind == "list":
            val = json.loads(raw)
            return val if isinstance(val, list) else list(default)
    except (ValueError, TypeError):
        return list(default) if kind == "list" else default
    return raw


def init_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with conn() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA_SQL)
        # INSERT OR IGNORE: nunca sobrescreve configuracao ja salva
        for key, (kind, default) in SETTINGS_SCHEMA.items():
            c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, _encode(kind, default)))
        c.execute("DELETE FROM api_cache WHERE fetched_at < ?", (time.time() - 86400,))


def get_settings():
    with conn() as c:
        raw = {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM settings")}
    return {k: _decode(kind, raw.get(k), default) for k, (kind, default) in SETTINGS_SCHEMA.items()}


def get_public_settings():
    return {k: v for k, v in get_settings().items() if k not in PRIVATE_KEYS}


def get_setting(key):
    return get_settings()[key]


def save_settings(values):
    with conn() as c:
        for key, value in values.items():
            if key in SETTINGS_SCHEMA:
                c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)",
                          (key, _encode(SETTINGS_SCHEMA[key][0], value)))


def set_setting(key, value):
    save_settings({key: value})


def reset_settings():
    """Restaura os padroes, preservando usuario, token e senha (evita perder acesso)."""
    defaults = {k: (list(d) if kind == "list" else d)
                for k, (kind, d) in SETTINGS_SCHEMA.items() if k not in KEEP_ON_RESET}
    save_settings(defaults)


# ---------------------------------------------------------------- cache da API
def cache_get(key, ttl):
    if ttl <= 0:
        return None
    with conn() as c:
        row = c.execute("SELECT payload, fetched_at FROM api_cache WHERE key=?", (key,)).fetchone()
    if not row or time.time() - row["fetched_at"] > ttl:
        return None
    try:
        return json.loads(row["payload"])
    except ValueError:
        return None


def cache_set(key, value):
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO api_cache(key, payload, fetched_at) VALUES (?, ?, ?)",
                  (key, json.dumps(value), time.time()))


def cache_clear():
    with conn() as c:
        c.execute("DELETE FROM api_cache")


# ------------------------------------------------------------------- snapshots
def _parse(iso):
    return datetime.strptime(iso, FMT).replace(tzinfo=timezone.utc)


def save_snapshot(owner, taken_at, repos, min_gap_s=600):
    """Grava um snapshot, no maximo um a cada 'min_gap_s' segundos."""
    if not repos:
        return None
    cols = ", ".join(an.SNAP_FIELDS)
    marks = ", ".join("?" * (len(an.SNAP_FIELDS) + 2))
    with conn() as c:
        last = c.execute("SELECT taken_at FROM snapshots WHERE owner=? ORDER BY taken_at DESC LIMIT 1",
                         (owner,)).fetchone()
        if last:
            gap = (_parse(taken_at) - _parse(last["taken_at"])).total_seconds()
            if 0 <= gap < min_gap_s:  # coleta recente demais: nao grava outro snapshot
                return None
        sid = c.execute("INSERT INTO snapshots(taken_at, owner) VALUES (?, ?)", (taken_at, owner)).lastrowid
        c.executemany(
            f"INSERT INTO snapshot_repos(snapshot_id, repo, {cols}) VALUES ({marks})",
            [(sid, r["name"], *[r.get(f) for f in an.SNAP_FIELDS]) for r in repos],
        )
        return sid


def get_baseline(owner, days, before_iso):
    """Snapshot de comparacao: o anterior (days=0) ou o mais recente com pelo menos N dias."""
    with conn() as c:
        if days <= 0:
            snap = c.execute("SELECT * FROM snapshots WHERE owner=? AND taken_at<? ORDER BY taken_at DESC LIMIT 1",
                             (owner, before_iso)).fetchone()
        else:
            limit = (_parse(before_iso) - timedelta(days=days)).strftime(FMT)
            snap = c.execute("SELECT * FROM snapshots WHERE owner=? AND taken_at<=? ORDER BY taken_at DESC LIMIT 1",
                             (owner, limit)).fetchone()
            if snap is None:  # ainda nao ha historico tao antigo: usa o mais antigo disponivel
                snap = c.execute("SELECT * FROM snapshots WHERE owner=? AND taken_at<? ORDER BY taken_at ASC LIMIT 1",
                                 (owner, before_iso)).fetchone()
        if snap is None:
            return None
        rows = c.execute("SELECT * FROM snapshot_repos WHERE snapshot_id=?", (snap["id"],)).fetchall()
        return {"taken_at": snap["taken_at"], "rows": {r["repo"]: dict(r) for r in rows}}


def get_history_totals(owner, limit=300):
    with conn() as c:
        rows = c.execute(
            """SELECT s.taken_at AS t, SUM(r.stars) AS stars, SUM(r.forks) AS forks,
                      SUM(r.views) AS views, SUM(r.clones) AS clones
               FROM snapshots s JOIN snapshot_repos r ON r.snapshot_id = s.id
               WHERE s.owner=? GROUP BY s.id ORDER BY s.taken_at DESC LIMIT ?""", (owner, limit)).fetchall()
    return [dict(r) for r in reversed(rows)]


def get_repo_history(owner, repo, limit=300):
    with conn() as c:
        rows = c.execute(
            """SELECT s.taken_at AS t, r.stars, r.forks, r.watchers, r.views, r.clones
               FROM snapshots s JOIN snapshot_repos r ON r.snapshot_id = s.id
               WHERE s.owner=? AND r.repo=? ORDER BY s.taken_at DESC LIMIT ?""", (owner, repo, limit)).fetchall()
    return [dict(r) for r in reversed(rows)]


# ------------------------------------------------------------- traffic diario
def upsert_daily(owner, repo, kind, rows):
    with conn() as c:
        c.executemany(
            """INSERT INTO traffic_daily(owner, repo, kind, day, count, uniques) VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(owner, repo, kind, day) DO UPDATE SET count=excluded.count, uniques=excluded.uniques""",
            [(owner, repo, kind, str(x["timestamp"])[:10], int(x.get("count", 0)), int(x.get("uniques", 0)))
             for x in rows if x.get("timestamp")],
        )


def _merge_daily(rows):
    days = {}
    for r in rows:
        d = days.setdefault(r["day"], {"day": r["day"], "views": 0, "clones": 0})
        d[r["kind"]] = r["c"]
    return [days[k] for k in sorted(days)]


def get_daily(owner, repo):
    with conn() as c:
        rows = c.execute("SELECT day, kind, count AS c FROM traffic_daily WHERE owner=? AND repo=? ORDER BY day",
                         (owner, repo)).fetchall()
    return _merge_daily(rows)


def get_daily_totals(owner):
    with conn() as c:
        rows = c.execute("SELECT day, kind, SUM(count) AS c FROM traffic_daily WHERE owner=? GROUP BY day, kind ORDER BY day",
                         (owner,)).fetchall()
    return _merge_daily(rows)


def get_accumulated(owner):
    with conn() as c:
        rows = c.execute("SELECT repo, kind, SUM(count) AS c, MIN(day) AS since FROM traffic_daily WHERE owner=? GROUP BY repo, kind",
                         (owner,)).fetchall()
    out = {}
    for r in rows:
        item = out.setdefault(r["repo"], {"views": 0, "clones": 0, "since": r["since"]})
        item[r["kind"]] = r["c"]
        item["since"] = min(item["since"], r["since"])
    return out


# --------------------------------------------------------- Traffic Explorer
def save_traffic_extras(owner, repo, collected_at, referrers=None, paths=None):
    """Guarda referrers/paginas da coleta (1 registro por dia, atualizado se repetir) e a hora da ultima
    coleta de Traffic. So grava (upsert): nunca apaga historico. Listas None/vazias nao alteram nada."""
    day = collected_at[:10]
    with conn() as c:
        if referrers:
            c.executemany(
                """INSERT INTO traffic_referrers(owner, repo, day, referrer, count, uniques) VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(owner, repo, day, referrer) DO UPDATE SET count=excluded.count, uniques=excluded.uniques""",
                [(owner, repo, day, str(x["referrer"])[:300], int(x.get("count", 0)), int(x.get("uniques", 0)))
                 for x in referrers if x.get("referrer")])
        if paths:
            c.executemany(
                """INSERT INTO traffic_paths(owner, repo, day, path, title, count, uniques) VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(owner, repo, day, path) DO UPDATE SET title=excluded.title, count=excluded.count,
                   uniques=excluded.uniques""",
                [(owner, repo, day, str(x["path"])[:500], str(x.get("title") or "")[:300],
                  int(x.get("count", 0)), int(x.get("uniques", 0))) for x in paths if x.get("path")])
        c.execute(
            """INSERT INTO traffic_meta(owner, repo, collected_at) VALUES (?, ?, ?)
               ON CONFLICT(owner, repo) DO UPDATE SET collected_at=excluded.collected_at""",
            (owner, repo, collected_at))


def get_traffic_rows(owner, repo):
    """(linhas diarias de views/clones, dias de coleta com Traffic valido) de um repositorio."""
    with conn() as c:
        daily = c.execute("SELECT day, kind, count, uniques FROM traffic_daily WHERE owner=? AND repo=? ORDER BY day",
                          (owner, repo)).fetchall()
        snaps = c.execute(
            """SELECT DISTINCT substr(s.taken_at, 1, 10) AS d FROM snapshots s
               JOIN snapshot_repos r ON r.snapshot_id = s.id
               WHERE s.owner=? AND r.repo=? AND r.views IS NOT NULL""", (owner, repo)).fetchall()
        meta = c.execute("SELECT substr(collected_at, 1, 10) AS d FROM traffic_meta WHERE owner=? AND repo=?",
                         (owner, repo)).fetchone()
    days = {r["d"] for r in snaps} | ({meta["d"]} if meta else set())
    return [dict(r) for r in daily], sorted(days)


def get_ranked(owner, repo, kind, since=None):
    """Linhas guardadas de referrers ('referrers') ou paginas ('paths'), opcionalmente desde 'since' (YYYY-MM-DD)."""
    table, col, title = ("traffic_referrers", "referrer", "NULL") if kind == "referrers" else ("traffic_paths", "path", "title")
    sql = f"SELECT day, {col} AS name, {title} AS title, count, uniques FROM {table} WHERE owner=? AND repo=?"
    args = [owner, repo]
    if since:
        sql += " AND day>=?"
        args.append(since)
    with conn() as c:
        return [dict(r) for r in c.execute(sql + " ORDER BY day", args)]


def get_traffic_meta(owner, repo):
    with conn() as c:
        row = c.execute("SELECT collected_at FROM traffic_meta WHERE owner=? AND repo=?", (owner, repo)).fetchone()
    return row["collected_at"] if row else None
