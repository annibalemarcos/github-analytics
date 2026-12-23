"""Calculos puros: totais, rankings, variacoes e dados de graficos (sem I/O)."""
from datetime import date, timedelta

PALETTE = ["#0d6efd", "#6f42c1", "#d63384", "#fd7e14", "#198754", "#20c997", "#0dcaf0", "#ffc107", "#6c757d"]

CARDS = [
    {"key": "repos", "emoji": "💻", "label": "Repositórios", "field": None},
    {"key": "stars", "emoji": "⭐", "label": "Stars", "field": "stars"},
    {"key": "forks", "emoji": "🍴", "label": "Forks", "field": "forks"},
    {"key": "watchers", "emoji": "👀", "label": "Watchers", "field": "watchers"},
    {"key": "views", "emoji": "👁️", "label": "Views (14d)", "field": "views"},
    {"key": "visitors", "emoji": "👤", "label": "Visitantes (14d)", "field": "views_uniques"},
    {"key": "clones", "emoji": "📥", "label": "Clones (14d)", "field": "clones"},
    {"key": "cloners", "emoji": "🧑‍💻", "label": "Clonadores (14d)", "field": "clones_uniques"},
    {"key": "issues", "emoji": "🐞", "label": "Issues abertas", "field": "open_issues"},
    {"key": "releases", "emoji": "🏷️", "label": "Releases", "field": "releases"},
    {"key": "commits", "emoji": "🧾", "label": "Commits", "field": "commits"},
]

METRICS = [
    {"key": "watchers", "emoji": "👀", "label": "Watchers", "hint": "1 requisição por repositório"},
    {"key": "languages", "emoji": "💻", "label": "Linguagens", "hint": "1 requisição por repositório"},
    {"key": "releases", "emoji": "🏷️", "label": "Releases", "hint": "1 requisição por repositório"},
    {"key": "commits", "emoji": "🧾", "label": "Commits", "hint": "1 requisição por repositório"},
    {"key": "contributors", "emoji": "👥", "label": "Contributors", "hint": "1 requisição por repositório"},
    {"key": "traffic", "emoji": "📈", "label": "Traffic (views, clones, referrers, páginas)", "hint": "4 requisições por repositório; exige token"},
]

RANKINGS = [
    {"key": "stars", "emoji": "⭐", "label": "Stars"},
    {"key": "forks", "emoji": "🍴", "label": "Forks"},
    {"key": "views", "emoji": "👁️", "label": "Views"},
    {"key": "clones", "emoji": "📥", "label": "Clones"},
    {"key": "activity", "emoji": "🔥", "label": "Atividade"},
]

CHARTS = [
    {"key": "stars", "emoji": "⭐", "label": "Stars e forks por repositório"},
    {"key": "traffic", "emoji": "👁️", "label": "Views e clones por repositório"},
    {"key": "languages", "emoji": "💻", "label": "Linguagens"},
    {"key": "history", "emoji": "🕒", "label": "Histórico dos snapshots"},
    {"key": "daily", "emoji": "📅", "label": "Traffic diário acumulado"},
]

SORTS = [
    {"key": "stars", "emoji": "⭐", "label": "Stars"},
    {"key": "forks", "emoji": "🍴", "label": "Forks"},
    {"key": "views", "emoji": "👁️", "label": "Views"},
    {"key": "activity", "emoji": "🔥", "label": "Atividade"},
    {"key": "name", "emoji": "🔤", "label": "Nome"},
]

COMPARE = [
    {"days": 0, "label": "Coleta anterior"},
    {"days": 1, "label": "24 horas"},
    {"days": 7, "label": "7 dias"},
    {"days": 30, "label": "30 dias"},
]

CARD_KEYS = [c["key"] for c in CARDS]
METRIC_KEYS = [m["key"] for m in METRICS]
RANKING_KEYS = [r["key"] for r in RANKINGS]
CHART_KEYS = [c["key"] for c in CHARTS]
SORT_KEYS = [s["key"] for s in SORTS]
COMPARE_DAYS = [c["days"] for c in COMPARE]

# Colunas guardadas em cada snapshot (mesmos nomes dos campos do repositorio)
SNAP_FIELDS = ["stars", "forks", "watchers", "open_issues", "views", "views_uniques",
               "clones", "clones_uniques", "commits", "releases", "contributors"]


def _sum(rows, key):
    vals = [r.get(key) for r in rows if r.get(key) is not None]
    return sum(vals) if vals else None


def card_values(rows):
    """Totais por card. 'rows' pode ser lista de repositorios ou de linhas de snapshot."""
    out = {"repos": len(rows)}
    for c in CARDS:
        if c["field"]:
            out[c["key"]] = _sum(rows, c["field"])
    return out


def delta(new, old):
    if new is None or old is None:
        return None
    diff = new - old
    if old:
        pct = diff / old * 100.0
    else:
        pct = 0.0 if diff == 0 else None
    return {"old": old, "new": new, "diff": diff, "pct": pct}


def attach_deltas(repos, baseline):
    for r in repos:
        base = baseline["rows"].get(r["name"]) if baseline else None
        r["delta"] = {f: delta(r.get(f), base.get(f)) for f in SNAP_FIELDS} if base else None
        r["is_new"] = bool(baseline) and base is None


def sort_repos(repos, key):
    if key == "name":
        return sorted(repos, key=lambda r: r["name"].lower())
    if key == "activity":
        return sorted(repos, key=lambda r: r.get("pushed_at") or "", reverse=True)
    field = {"stars": "stars", "forks": "forks", "views": "views", "clones": "clones"}.get(key, "stars")
    return sorted(repos, key=lambda r: ((r.get(field) or 0), (r.get("stars") or 0)), reverse=True)


def rankings(repos, n):
    out = {}
    for key in ("stars", "forks", "views", "clones"):
        items = [r for r in repos if (r.get(key) or 0) > 0]
        items.sort(key=lambda r: r[key], reverse=True)
        items = items[:n]
        top = items[0][key] if items else 0
        out[key] = [{"name": r["name"], "value": r[key], "pct": round(r[key] / top * 100) if top else 0} for r in items]
    act = sort_repos(repos, "activity")[:n]
    out["activity"] = [{"name": r["name"], "value": r.get("pushed_at"), "pct": None} for r in act]
    return out


def build_charts(repos, history, daily, n):
    top = sort_repos(repos, "stars")[:n]
    stars = {"labels": [r["name"] for r in top],
             "stars": [r.get("stars") or 0 for r in top],
             "forks": [r.get("forks") or 0 for r in top]}

    tr = [r for r in repos if ((r.get("views") or 0) + (r.get("clones") or 0)) > 0]
    tr.sort(key=lambda r: (r.get("views") or 0) + (r.get("clones") or 0), reverse=True)
    tr = tr[:n]
    traffic = {"labels": [r["name"] for r in tr],
               "views": [r.get("views") or 0 for r in tr],
               "clones": [r.get("clones") or 0 for r in tr]}

    by_bytes = {}
    for r in repos:
        for lang in r.get("languages") or []:
            by_bytes[lang["name"]] = by_bytes.get(lang["name"], 0) + lang["bytes"]
    if by_bytes:
        unit, data = "bytes", by_bytes
    else:
        unit, data = "repos", {}
        for r in repos:
            if r.get("language"):
                data[r["language"]] = data.get(r["language"], 0) + 1
    ranked = sorted(data.items(), key=lambda kv: kv[1], reverse=True)
    head, tail = ranked[:8], ranked[8:]
    if tail:
        head.append(("Outros", sum(v for _, v in tail)))
    languages = {"labels": [k for k, _ in head], "values": [v for _, v in head], "unit": unit}

    return {"stars": stars, "traffic": traffic, "languages": languages, "history": history, "daily": daily}


# ------------------------------------------------------------ Traffic Explorer
TRAFFIC_PERIODS = [
    {"days": 7, "label": "7 dias"}, {"days": 14, "label": "14 dias"}, {"days": 30, "label": "30 dias"},
    {"days": 90, "label": "90 dias"}, {"days": 180, "label": "6 meses"}, {"days": 365, "label": "1 ano"},
    {"days": 0, "label": "Tudo"},
]
TRAFFIC_PERIOD_DAYS = [p["days"] for p in TRAFFIC_PERIODS]
TRAFFIC_WINDOW = 14  # dias que o GitHub devolve em cada coleta
TRAFFIC_DELTA_KEYS = ["views", "view_uniques", "views_avg", "clones", "clone_uniques", "clones_avg"]


def _span(a, b):
    return [a + timedelta(days=i) for i in range((b - a).days + 1)]


def _covered(collection_days, daily_days):
    """Dias que sabemos que foram observados: janelas de 14 dias das coletas + dias com registro."""
    cov = set(daily_days)
    for s in collection_days:
        end = date.fromisoformat(s)
        cov.update(end - timedelta(days=i) for i in range(TRAFFIC_WINDOW))
    return cov


def _fmt_d(d):
    return d.strftime("%d/%m/%Y")


def traffic_report(daily_rows, collection_days, period, today):
    """Series diarias, totais e variacao vs periodo anterior, a partir do historico do SQLite.

    Dias sem coleta viram None (lacuna), nunca zero. A variacao so existe quando o periodo atual e o
    anterior estao totalmente cobertos pelo historico."""
    series = {"views": {}, "clones": {}}
    for r in daily_rows:
        if r["kind"] in series:
            series[r["kind"]][date.fromisoformat(r["day"])] = (r["count"], r["uniques"])
    cov = _covered(collection_days, [d for k in series for d in series[k]])
    if not cov:
        return {"empty": True, "period": period, "from": None}
    first = min(cov)
    nominal = today - timedelta(days=period - 1) if period else first
    start = max(nominal, first)
    days = _span(start, max(today, start))

    def totals(ds):
        out = {"views": 0, "view_uniques": 0, "clones": 0, "clone_uniques": 0}
        for d in ds:
            if d in cov:
                v, c = series["views"].get(d, (0, 0)), series["clones"].get(d, (0, 0))
                out["views"] += v[0]; out["view_uniques"] += v[1]
                out["clones"] += c[0]; out["clone_uniques"] += c[1]
        out["views_avg"] = round(out["views"] / out["view_uniques"], 2) if out["view_uniques"] else None
        out["clones_avg"] = round(out["clones"] / out["clone_uniques"], 2) if out["clone_uniques"] else None
        return out

    def col(kind, idx):
        return [(series[kind].get(d, (0, 0))[idx] if d in cov else None) for d in days]

    cur = totals(days)
    previous = deltas = None
    if period == 0:
        reason = "Sem comparação para todo o histórico."
    else:
        p_end = nominal - timedelta(days=1)
        p_start = p_end - timedelta(days=period - 1)
        if all(d in cov for d in _span(p_start, today)):
            previous = {"from": p_start.isoformat(), "to": p_end.isoformat(), "totals": totals(_span(p_start, p_end))}
            deltas = {k: delta(cur[k], previous["totals"][k]) for k in TRAFFIC_DELTA_KEYS}
            reason = None
        else:
            reason = (f"Variação indisponível: o período anterior ainda não está totalmente coberto pelo "
                      f"histórico (coletado desde {_fmt_d(first)}).")
    return {
        "empty": False, "period": period, "from": start.isoformat(), "to": today.isoformat(),
        "first_day": first.isoformat(), "partial": bool(period) and nominal < first,
        "gaps": sum(1 for d in days if d not in cov), "totals": cur,
        "previous": previous, "delta": deltas, "delta_reason": reason,
        "series": {"days": [d.isoformat() for d in days], "views": col("views", 0), "view_uniques": col("views", 1),
                   "clones": col("clones", 0), "clone_uniques": col("clones", 1)},
    }


def rank_snapshots(rows, limit):
    """Ranking de referrers/paginas a partir das coletas guardadas (cada coleta = janela de 14 dias).

    'views/uniques' = ultima coleta do periodo (None se saiu do top 10); 'peak_*' = maior valor visto."""
    if not rows:
        return {"items": [], "snapshots": 0, "latest": None, "total": 0}
    latest = max(r["day"] for r in rows)
    items = {}
    for r in sorted(rows, key=lambda x: x["day"]):
        it = items.setdefault(r["name"], {"name": r["name"], "title": None, "views": None, "uniques": None,
                                          "peak_views": 0, "peak_uniques": 0, "last_seen": r["day"]})
        it["peak_views"] = max(it["peak_views"], r["count"])
        it["peak_uniques"] = max(it["peak_uniques"], r["uniques"])
        it["last_seen"] = r["day"]
        it["title"] = r.get("title") or it["title"]
        if r["day"] == latest:
            it["views"], it["uniques"] = r["count"], r["uniques"]
    ranked = sorted(items.values(), key=lambda i: (-1 if i["views"] is None else i["views"], i["peak_views"]), reverse=True)
    return {"items": ranked[:limit], "snapshots": len({r["day"] for r in rows}), "latest": latest, "total": len(ranked)}
