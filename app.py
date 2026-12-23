"""GitHub Analytics - dashboard local em Flask. Acesse http://localhost:5551"""
import hashlib
import base64
import difflib
import os
import re
import secrets
import threading
import time
import webbrowser
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")  # antes de importar database (le GITHUB_USER)

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for  # noqa: E402
from werkzeug.security import check_password_hash, generate_password_hash  # noqa: E402

import analytics as an  # noqa: E402
import database as db  # noqa: E402
import github_api as gh  # noqa: E402

PORT = 5551
HOST = os.environ.get("HOST", "127.0.0.1").strip() or "127.0.0.1"
USER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")

db.init_db()


def _load_secret_key():
    env = os.environ.get("SECRET_KEY", "").strip()
    if env:
        return env
    path = db.DATA_DIR / "secret.key"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    key = secrets.token_hex(32)
    path.write_text(key, encoding="utf-8")
    return key


app = Flask(__name__)
app.config.update(SECRET_KEY=_load_secret_key(), SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=12 * 3600, MAX_CONTENT_LENGTH=30 * 1024 * 1024)

# Senha inicial vinda do .env: so cria se ainda nao existir senha salva
if not db.get_setting("password_hash") and os.environ.get("ADMIN_PASSWORD", "").strip():
    db.set_setting("password_hash", generate_password_hash(os.environ["ADMIN_PASSWORD"].strip()))


# ------------------------------------------------------------------ helpers
def effective_token(s):
    return s["github_token"] or os.environ.get("GITHUB_TOKEN", "").strip()


def _invalidate_github_data():
    db.cache_clear()
    with _lock:
        _state.update(payload=None, ts=0.0, key=None, error=None, fail_ts=0.0)


def mask_token(token):
    return ("••••••••" + token[-4:]) if token else ""


def _parse_dt(v):
    if not v or not isinstance(v, str):
        return None
    try:
        if len(v) == 10:
            return datetime.strptime(v, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return datetime.strptime(v, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


@app.template_filter("num")
def f_num(v):
    if v is None:
        return "—"
    try:
        return f"{int(v):,}".replace(",", ".")
    except (TypeError, ValueError):
        return str(v)


@app.template_filter("pct")
def f_pct(v):
    return "" if v is None else f"{v:.1f}".replace(".", ",") + "%"


@app.template_filter("dt")
def f_dt(v):
    d = _parse_dt(v)
    if not d:
        return "—"
    if len(v) == 10:
        return d.strftime("%d/%m/%Y")
    return d.astimezone().strftime("%d/%m/%Y %H:%M")


@app.template_filter("ago")
def f_ago(v):
    d = _parse_dt(v)
    if not d:
        return "—"
    s = (datetime.now(timezone.utc) - d).total_seconds()
    if s < 90:
        return "agora"
    m = s / 60
    if m < 60:
        return f"há {int(m)} min"
    h = m / 60
    if h < 24:
        return f"há {int(h)} h"
    days = h / 24
    if days < 60:
        return f"há {int(days)} d"
    if days < 730:
        return f"há {int(days / 30)} meses"
    return f"há {int(days / 365)} anos"


@app.template_filter("ts")
def f_ts(v):
    d = _parse_dt(v)
    return d.strftime("%Y-%m-%dT%H:%M:%SZ") if d else ""


@app.template_filter("bytes")
def f_bytes(v):
    v = float(v or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if v < 1024 or unit == "GB":
            return f"{v:.0f} {unit}" if unit == "B" else f"{v:.1f} {unit}".replace(".", ",")
        v /= 1024


@app.context_processor
def inject():
    return {"csrf_token": csrf_token, "S": db.get_public_settings(), "PALETTE": an.PALETTE,
            "logged": bool(session.get("auth")), "PORT": PORT, "TX_PERIODS": an.TRAFFIC_PERIODS}


# ----------------------------------------------------------- seguranca basica
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


@app.before_request
def csrf_protect():
    if request.method != "POST":
        return None
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
    expected = session.get("csrf", "")
    if not sent or not expected or not secrets.compare_digest(sent.encode(), expected.encode()):
        if request.path.startswith("/api/"):
            return jsonify(ok=False, error="Sessão expirada. Recarregue a página."), 400
        flash("Sessão expirada. Tente novamente.", "warning")
        return redirect(url_for("login"))
    return None


@app.after_request
def security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    return resp


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("auth"):
            if request.path.startswith("/api/"):
                return jsonify(ok=False, error="Não autenticado."), 401
            nxt = request.full_path.rstrip("?") if request.method == "GET" else None
            return redirect(url_for("login", next=nxt))
        return view(*args, **kwargs)
    return wrapper


_fails = {}
_fails_lock = threading.Lock()


def _locked(ip):
    now = time.time()
    with _fails_lock:
        recent = [t for t in _fails.get(ip, []) if now - t < 300]
        _fails[ip] = recent
        return len(recent) >= 5


def _register_fail(ip):
    with _fails_lock:
        _fails.setdefault(ip, []).append(time.time())


def _safe_next(nxt):
    return nxt if nxt and nxt.startswith("/") and not nxt.startswith("//") else url_for("dashboard")


# ------------------------------------------------------------------- coleta
_state = {"payload": None, "ts": 0.0, "key": None, "error": None, "fail_ts": 0.0}
_lock = threading.RLock()


def _key(s):
    tok = effective_token(s)
    return (s["github_user"].lower(), hashlib.sha1(tok.encode()).hexdigest() if tok else "",
            tuple(sorted(s["metrics"])), s["include_forks"], s["include_archived"])


def get_data(force=False):
    """Retorna (payload, erro). Coleta so quando o cache expirou ou quando force=True."""
    s = db.get_settings()
    key = _key(s)
    ttl = max(1, s["cache_ttl_min"]) * 60
    with _lock:
        st = _state
        same = st["key"] == key
        if st["payload"] is not None and same and not force and time.time() - st["ts"] < ttl:
            return st["payload"], None
        if st["error"] and same and not force and time.time() - st["fail_ts"] < 20:
            return st["payload"], st["error"]
        try:
            payload = gh.collect_all(s["github_user"], effective_token(s), s["metrics"], s["include_forks"],
                                     s["include_archived"], ttl=max(30, ttl - 15), bypass=force)
        except gh.GitHubError as exc:
            msg = str(exc)
        except Exception as exc:  # noqa: BLE001
            msg = f"Erro inesperado: {exc}"
        else:
            owner = s["github_user"].lower()
            payload["owner"] = owner
            for r in payload["repos"]:
                daily = r.pop("daily", {})
                for kind in ("views", "clones"):
                    if daily.get(kind):
                        db.upsert_daily(owner, r["name"], kind, daily[kind])
                if r.get("traffic") == "ok":
                    try:  # historico extra (referrers/paginas): falha aqui nunca derruba a coleta
                        db.save_traffic_extras(owner, r["name"], payload["collected_at"],
                                               r.get("referrers") if r.get("referrers_ok") else None,
                                               r.get("paths") if r.get("paths_ok") else None)
                    except Exception as exc:  # noqa: BLE001
                        print(f"[traffic] {r['name']}: {exc}")
            db.save_snapshot(owner, payload["collected_at"], payload["repos"])
            st.update(payload=payload, ts=time.time(), key=key, error=None)
            return payload, None
        st["error"], st["fail_ts"] = msg, time.time()
        return (st["payload"] if same else None), msg


def _scheduler_loop():
    while True:
        time.sleep(30)
        try:
            s = db.get_settings()
            minutes = s["auto_refresh_min"]
            if minutes > 0 and s["github_user"] and time.time() - _state["ts"] >= minutes * 60:
                get_data(force=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[scheduler] {exc}")


def build_context(payload, s, cmp_days):
    repos = [dict(r) for r in payload["repos"]]
    owner = payload["owner"]
    acc = db.get_accumulated(owner)
    for r in repos:
        a = acc.get(r["name"])
        r["acc_views"] = a["views"] if a else None
        r["acc_clones"] = a["clones"] if a else None
        r["acc_since"] = a["since"] if a else None
    baseline = db.get_baseline(owner, cmp_days, payload["collected_at"])
    an.attach_deltas(repos, baseline)
    cur = an.card_values(repos)
    old = an.card_values(list(baseline["rows"].values())) if baseline else None
    cards = [{**c, "value": cur[c["key"]], "delta": an.delta(cur[c["key"]], old[c["key"]]) if old else None}
             for c in an.CARDS if c["key"] in s["cards"]]
    n = s["ranking_size"]
    ranks = an.rankings(repos, n)
    charts = an.build_charts(repos, db.get_history_totals(owner), db.get_daily_totals(owner), n)
    since = min((a["since"] for a in acc.values()), default=None)
    return {"repos": an.sort_repos(repos, s["default_sort"]), "baseline": baseline, "cards": cards,
            "rankings": [{**r, "items": ranks[r["key"]]} for r in an.RANKINGS if r["key"] in s["rankings"]],
            "charts": charts, "traffic_since": since}


# ------------------------------------------------------------------- rotas
@app.route("/login", methods=["GET", "POST"])
def login():
    has_pw = bool(db.get_setting("password_hash"))
    if request.method == "POST":
        ip = request.remote_addr or "?"
        pw = request.form.get("password", "")
        if _locked(ip):
            flash("Muitas tentativas. Aguarde alguns minutos.", "danger")
            return render_template("login.html", setup=not has_pw), 429
        if not has_pw:
            if len(pw) < 8:
                flash("A senha precisa ter pelo menos 8 caracteres.", "danger")
            elif pw != request.form.get("password2", ""):
                flash("As senhas não conferem.", "danger")
            else:
                db.set_setting("password_hash", generate_password_hash(pw))
                session.clear()
                session["auth"] = True
                session.permanent = True
                return redirect(url_for("dashboard"))
        elif check_password_hash(db.get_setting("password_hash"), pw):
            session.clear()
            session["auth"] = True
            session.permanent = True
            return redirect(_safe_next(request.args.get("next")))
        else:
            _register_fail(ip)
            flash("Senha incorreta.", "danger")
    elif session.get("auth"):
        return redirect(url_for("dashboard"))
    return render_template("login.html", setup=not has_pw)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def dashboard():
    s = db.get_settings()
    cmp_days = request.args.get("cmp", type=int)
    if cmp_days not in an.COMPARE_DAYS:
        cmp_days = s["compare_days"]
    payload, error = get_data(False)
    ctx = {"payload": payload, "error": error, "cmp_days": cmp_days, "compare": an.COMPARE,
           "sorts": an.SORTS, "user": s["github_user"], "s": s}
    if payload:
        ctx.update(build_context(payload, s, cmp_days))
    return render_template("dashboard.html", **ctx)


@app.route("/refresh", methods=["POST"])
@login_required
def refresh():
    payload, error = get_data(True)
    if error and not payload:
        flash(f"Não foi possível atualizar: {error}", "danger")
    elif error:
        flash(f"Atualização falhou, mostrando dados anteriores: {error}", "warning")
    else:
        flash("Dados atualizados.", "success")
    return redirect(url_for("dashboard"))


@app.route("/repo/<name>")
@login_required
def repository(name):
    if not NAME_RE.match(name):
        abort(404)
    s = db.get_settings()
    payload, error = get_data(False)
    if not payload:
        flash(error or "Sem dados ainda.", "danger")
        return redirect(url_for("dashboard"))
    ctx = build_context(payload, s, s["compare_days"])
    repo = next((r for r in ctx["repos"] if r["name"] == name), None)
    if repo is None:
        flash("Repositório não encontrado nos dados atuais.", "warning")
        return redirect(url_for("dashboard"))
    return render_template("repository.html", repo=repo, payload=payload, baseline=ctx["baseline"], s=s)


@app.route("/repo/<name>/files")
@login_required
def repository_files(name):
    if not NAME_RE.fullmatch(name):
        abort(404)
    return render_template("repo_files.html", name=name)


@app.route("/api/history/<name>")
@login_required
def api_history(name):
    if not NAME_RE.match(name):
        return jsonify(ok=False, error="Nome inválido."), 400
    owner = db.get_setting("github_user").lower()
    return jsonify(ok=True, snapshots=db.get_repo_history(owner, name), daily=db.get_daily(owner, name))


def _traffic_state(name):
    p = _state.get("payload")
    for r in (p or {}).get("repos", []):
        if r["name"] == name:
            return r.get("traffic")
    return None


@app.route("/api/traffic/<name>")
@login_required
def api_traffic(name):
    """Traffic Explorer: le so do SQLite (a coleta segue as regras de cache/atualizacao existentes)."""
    if not NAME_RE.match(name):
        return jsonify(ok=False, error="Nome inválido."), 400
    period = request.args.get("period", 14, type=int)
    if period not in an.TRAFFIC_PERIOD_DAYS:
        period = 14
    limit = max(1, min(50, request.args.get("limit", 5, type=int)))
    owner = db.get_setting("github_user").lower()
    daily, collected = db.get_traffic_rows(owner, name)
    report = an.traffic_report(daily, collected, period, datetime.now(timezone.utc).date())
    since = report.get("from")
    return jsonify(ok=True, report=report, state=_traffic_state(name), last_update=db.get_traffic_meta(owner, name),
                   referrers=an.rank_snapshots(db.get_ranked(owner, name, "referrers", since), limit),
                   paths=an.rank_snapshots(db.get_ranked(owner, name, "paths", since), limit))


@app.route("/api/test-connection", methods=["POST"])
@login_required
def api_test():
    data = request.get_json(silent=True) or {}
    s = db.get_settings()
    user = (data.get("user") or "").strip().lstrip("@") or s["github_user"]
    token = (data.get("token") or "").strip() or effective_token(s)
    if not USER_RE.match(user):
        return jsonify(ok=False, error="Usuário do GitHub inválido.")
    try:
        return jsonify(ok=True, **gh.test_connection(user, token))
    except gh.GitHubError as exc:
        return jsonify(ok=False, error=str(exc))
    except Exception as exc:  # noqa: BLE001
        return jsonify(ok=False, error=f"Erro inesperado: {exc}")


def _repo_manager_client():
    s = db.get_settings()
    token = effective_token(s)
    if not token:
        raise gh.AuthError("Configure um token do GitHub em Configurações para gerenciar repositórios.", 401)
    client = gh.GitHubClient(token, ttl=0, bypass=True)
    identity = client.get("/user")
    if identity["status"] != 200:
        raise gh.AuthError("Não foi possível confirmar a conta do token do GitHub.", identity["status"])
    if identity["data"].get("login", "").lower() != s["github_user"].lower():
        raise gh.AuthError("O token pertence a outra conta. Altere o usuário em Configurações para corresponder ao token.", 403)
    return client, s["github_user"]


def _repo_manager_error(exc):
    return jsonify(ok=False, error=str(exc)), 403 if getattr(exc, "status", None) in (401, 403) else 400


@app.route("/api/repos", methods=["POST"])
@login_required
def api_repo_create():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    description = (data.get("description") or "").strip()
    if not NAME_RE.fullmatch(name):
        return jsonify(ok=False, error="Nome inválido. Use de 1 a 100 letras, números, pontos, hífens ou sublinhados."), 400
    if len(description) > 350:
        return jsonify(ok=False, error="A descrição pode ter no máximo 350 caracteres."), 400
    try:
        client, _ = _repo_manager_client()
        result = client.mutate("POST", "/user/repos", {"name": name, "description": description,
                                   "private": bool(data.get("private")), "auto_init": bool(data.get("auto_init", True))})
        _invalidate_github_data()
        return jsonify(ok=True, name=result["data"].get("name", name), url=result["data"].get("html_url"))
    except gh.GitHubError as exc:
        return _repo_manager_error(exc)


@app.route("/api/repos/<name>", methods=["PATCH", "DELETE"])
@login_required
def api_repo_update_delete(name):
    if not NAME_RE.fullmatch(name):
        return jsonify(ok=False, error="Nome de repositório inválido."), 400
    try:
        client, owner = _repo_manager_client()
        path = f"/repos/{owner}/{name}"
        if request.method == "DELETE":
            data = request.get_json(silent=True) or {}
            if data.get("confirm_name") != name:
                return jsonify(ok=False, error="Digite o nome exato do repositório para confirmar a exclusão."), 400
            client.mutate("DELETE", path)
            _invalidate_github_data()
            return jsonify(ok=True)
        data = request.get_json(silent=True) or {}
        new_name = (data.get("name") or "").strip()
        description = (data.get("description") or "").strip()
        if not NAME_RE.fullmatch(new_name):
            return jsonify(ok=False, error="Nome inválido. Use de 1 a 100 letras, números, pontos, hífens ou sublinhados."), 400
        if len(description) > 350:
            return jsonify(ok=False, error="A descrição pode ter no máximo 350 caracteres."), 400
        result = client.mutate("PATCH", path, {"name": new_name, "description": description, "private": bool(data.get("private"))})
        _invalidate_github_data()
        return jsonify(ok=True, name=result["data"].get("name", new_name), url=result["data"].get("html_url"))
    except gh.GitHubError as exc:
        return _repo_manager_error(exc)


@app.route("/api/repos/<name>/upload", methods=["POST"])
@login_required
def api_repo_upload(name):
    if not NAME_RE.fullmatch(name):
        return jsonify(ok=False, error="Nome de repositório inválido."), 400
    files = request.files.getlist("files")
    paths = request.form.getlist("paths")
    if not files or len(files) != len(paths):
        return jsonify(ok=False, error="Selecione uma pasta com arquivos para enviar."), 400
    if len(files) > 200:
        return jsonify(ok=False, error="O limite é de 200 arquivos por envio."), 400

    entries = []
    contents = []
    total = 0
    seen = set()
    for uploaded, raw_path in zip(files, paths):
        path = raw_path.replace("\\", "/").strip()
        segments = path.split("/")
        if (not path or path.startswith("/") or any(part in ("", ".", "..") for part in segments)
                or ":" in segments[0] or "\x00" in path):
            return jsonify(ok=False, error="A pasta contém um caminho de arquivo inválido."), 400
        normalized = "/".join(segments)
        if normalized in seen:
            return jsonify(ok=False, error=f"A pasta contém o caminho duplicado {normalized}."), 400
        seen.add(normalized)
        binary = uploaded.read(20 * 1024 * 1024 + 1)
        if len(binary) > 20 * 1024 * 1024:
            return jsonify(ok=False, error=f"O arquivo {normalized} excede o limite de 20 MB."), 400
        total += len(binary)
        if total > 25 * 1024 * 1024:
            return jsonify(ok=False, error="O limite total por envio é de 25 MB."), 400
        contents.append((normalized, base64.b64encode(binary).decode("ascii")))

    try:
        client, owner = _repo_manager_client()
        repo_response = client.get(f"/repos/{owner}/{name}")
        if repo_response["status"] != 200:
            raise gh.GitHubError("Não foi possível acessar o repositório no GitHub.", repo_response["status"])
        branch = repo_response["data"].get("default_branch") or "main"
        branch_path = gh.quote(branch, safe="")
        ref_path = f"/repos/{owner}/{name}/git/ref/heads/{branch_path}"
        ref = client.get(ref_path)
        if ref["status"] not in (200, 404):
            raise gh.GitHubError("Não foi possível localizar a branch padrão do repositório.", ref["status"])
        parent_sha = ref["data"]["object"]["sha"] if ref["status"] == 200 else None
        base_tree = None
        if parent_sha:
            commit_response = client.get(f"/repos/{owner}/{name}/git/commits/{parent_sha}")
            if commit_response["status"] != 200:
                raise gh.GitHubError("Não foi possível ler o commit atual do repositório.", commit_response["status"])
            base_tree = commit_response["data"]["tree"]["sha"]
        tree_entries = []
        for path, encoded in contents:
            blob = client.mutate("POST", f"/repos/{owner}/{name}/git/blobs", {"content": encoded, "encoding": "base64"})
            tree_entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["data"]["sha"]})
        tree_payload = {"tree": tree_entries}
        if base_tree:
            tree_payload["base_tree"] = base_tree
        tree = client.mutate("POST", f"/repos/{owner}/{name}/git/trees", tree_payload)
        parents = [parent_sha] if parent_sha else []
        commit_message = (request.form.get("message") or "").strip()[:200] or "Adicionar arquivos pelo GitHub Analytics"
        new_commit = client.mutate("POST", f"/repos/{owner}/{name}/git/commits", {
            "message": commit_message,
            "tree": tree["data"]["sha"], "parents": parents})
        if parent_sha:
            client.mutate("PATCH", f"/repos/{owner}/{name}/git/refs/heads/{branch_path}", {"sha": new_commit["data"]["sha"], "force": False})
        else:
            client.mutate("POST", f"/repos/{owner}/{name}/git/refs", {"ref": f"refs/heads/{branch}", "sha": new_commit["data"]["sha"]})
        _invalidate_github_data()
        return jsonify(ok=True, count=len(contents), commit=new_commit["data"].get("html_url"))
    except gh.GitHubError as exc:
        return _repo_manager_error(exc)


def _valid_repo_file_path(path):
    if not isinstance(path, str) or not path or len(path) > 500 or "\\" in path or "\x00" in path:
        return False
    parts = path.split("/")
    return not path.startswith("/") and all(part not in ("", ".", "..") for part in parts)


def _repo_api_client(name):
    if not NAME_RE.fullmatch(name):
        raise gh.GitHubError("Nome de repositório inválido.", 400)
    client, owner = _repo_manager_client()
    repo = client.get(f"/repos/{owner}/{name}")
    if repo["status"] != 200:
        raise gh.GitHubError("Repositório não encontrado ou sem permissão.", repo["status"])
    return client, owner, repo["data"]


@app.route("/api/repos/<name>/branches")
@login_required
def api_repo_branches(name):
    try:
        client, owner, repo = _repo_api_client(name)
        result = client.get(f"/repos/{owner}/{name}/branches", {"per_page": 100})
        if result["status"] != 200:
            raise gh.GitHubError("Não foi possível carregar as branches.", result["status"])
        return jsonify(ok=True, default=repo.get("default_branch"), branches=[{"name": b["name"], "sha": b["commit"]["sha"], "protected": b.get("protected", False)} for b in result["data"] or []])
    except gh.GitHubError as exc:
        return _repo_manager_error(exc)


@app.route("/api/repos/<name>/tree")
@login_required
def api_repo_tree(name):
    branch = request.args.get("branch", "").strip()
    if not branch or len(branch) > 250:
        return jsonify(ok=False, error="Branch inválida."), 400
    try:
        client, owner, _ = _repo_api_client(name)
        ref = client.get(f"/repos/{owner}/{name}/git/ref/heads/{gh.quote(branch, safe='')}")
        if ref["status"] != 200:
            raise gh.GitHubError("Branch não encontrada.", ref["status"])
        result = client.get(f"/repos/{owner}/{name}/git/trees/{ref['data']['object']['sha']}", {"recursive": 1})
        if result["status"] != 200:
            raise gh.GitHubError("Não foi possível carregar os arquivos da branch.", result["status"])
        files = [{"path": item["path"], "size": item.get("size", 0), "sha": item.get("sha")}
                 for item in result["data"].get("tree", []) if item.get("type") == "blob"]
        return jsonify(ok=True, files=files, head_sha=ref["data"]["object"]["sha"], truncated=result["data"].get("truncated", False))
    except gh.GitHubError as exc:
        return _repo_manager_error(exc)


@app.route("/api/repos/<name>/file")
@login_required
def api_repo_file(name):
    path = request.args.get("path", "")
    branch = request.args.get("branch", "").strip()
    if not _valid_repo_file_path(path) or not branch:
        return jsonify(ok=False, error="Caminho ou branch inválidos."), 400
    try:
        client, owner, _ = _repo_api_client(name)
        result = client.get(f"/repos/{owner}/{name}/contents/{gh.quote(path, safe='/')}", {"ref": branch})
        if result["status"] != 200:
            raise gh.GitHubError("Não foi possível abrir o arquivo.", result["status"])
        item = result["data"]
        if item.get("type") != "file" or item.get("encoding") != "base64":
            raise gh.GitHubError("Este item não é um arquivo de texto que o editor possa abrir.")
        if item.get("size", 0) > 1024 * 1024:
            raise gh.GitHubError("O editor abre arquivos de até 1 MB.")
        try:
            content = base64.b64decode(item.get("content", "")).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            raise gh.GitHubError("Este arquivo não parece ser texto UTF-8. Arquivos binários não podem ser editados aqui.")
        return jsonify(ok=True, path=path, content=content, sha=item.get("sha"))
    except gh.GitHubError as exc:
        return _repo_manager_error(exc)


@app.route("/api/repos/<name>/diff", methods=["POST"])
@login_required
def api_repo_diff(name):
    data = request.get_json(silent=True) or {}
    path = data.get("path", "")
    old = data.get("old", "")
    new = data.get("new", "")
    if not _valid_repo_file_path(path) or not isinstance(old, str) or not isinstance(new, str):
        return jsonify(ok=False, error="Arquivo ou conteúdo inválido."), 400
    if len(old.encode("utf-8")) > 1024 * 1024 or len(new.encode("utf-8")) > 1024 * 1024:
        return jsonify(ok=False, error="O editor abre arquivos de até 1 MB."), 400
    def diff_lines(content):
        lines = content.splitlines(keepends=True)
        if content and not content.endswith(("\n", "\r")):
            lines[-1] += "\x00GA_NO_EOL"
        return [line.rstrip("\r\n") + "\n" for line in lines]

    raw_diff = difflib.unified_diff(diff_lines(old), diff_lines(new), fromfile="a/" + path,
                                    tofile="b/" + path, lineterm="\n")
    output = []
    for line in raw_diff:
        if "\x00GA_NO_EOL" in line:
            output.append(line.replace("\x00GA_NO_EOL", "").rstrip("\n"))
            output.append("\\ No newline at end of file")
        else:
            output.append(line.rstrip("\n"))
    diff = "\n".join(output) + ("\n" if output else "")
    return jsonify(ok=True, diff=diff)


@app.route("/api/repos/<name>/history")
@login_required
def api_repo_history(name):
    branch = request.args.get("branch", "").strip()
    if not branch:
        return jsonify(ok=False, error="Branch inválida."), 400
    try:
        client, owner, _ = _repo_api_client(name)
        result = client.get(f"/repos/{owner}/{name}/commits", {"sha": branch, "per_page": 30})
        if result["status"] != 200:
            raise gh.GitHubError("Não foi possível carregar o histórico.", result["status"])
        commits = [{"sha": c["sha"], "message": c["commit"]["message"].splitlines()[0],
                    "author": (c.get("author") or {}).get("login") or c["commit"]["author"].get("name", "Autor desconhecido"),
                    "date": c["commit"]["author"].get("date"), "url": c.get("html_url")} for c in result["data"] or []]
        return jsonify(ok=True, commits=commits)
    except gh.GitHubError as exc:
        return _repo_manager_error(exc)


@app.route("/api/repos/<name>/commit", methods=["POST"])
@login_required
def api_repo_commit(name):
    data = request.get_json(silent=True) or {}
    branch = (data.get("branch") or "").strip()
    message = (data.get("message") or "").strip()[:200]
    changes = data.get("changes")
    if not branch or len(branch) > 250 or not message or not isinstance(changes, list) or not 1 <= len(changes) <= 50:
        return jsonify(ok=False, error="Informe branch, mensagem e de 1 a 50 alterações."), 400
    for change in changes:
        if not isinstance(change, dict) or not _valid_repo_file_path(change.get("path")) or change.get("action") not in ("upsert", "delete"):
            return jsonify(ok=False, error="Uma alteração contém caminho ou ação inválidos."), 400
        if change["action"] == "upsert" and (not isinstance(change.get("content"), str) or len(change["content"].encode("utf-8")) > 1024 * 1024):
            return jsonify(ok=False, error=f"Conteúdo ausente ou acima de 1 MB em {change['path']}."), 400
    if len({change["path"] for change in changes}) != len(changes):
        return jsonify(ok=False, error="Há caminhos duplicados na lista de alterações."), 400
    try:
        client, owner, _ = _repo_api_client(name)
        branch_path = gh.quote(branch, safe="")
        ref_path = f"/repos/{owner}/{name}/git/ref/heads/{branch_path}"
        ref = client.get(ref_path)
        if ref["status"] != 200:
            raise gh.GitHubError("Branch não encontrada.", ref["status"])
        parent_sha = ref["data"]["object"]["sha"]
        if data.get("expected_sha") != parent_sha:
            return jsonify(ok=False, error="A branch mudou desde que você abriu o editor. Recarregue os arquivos antes de criar o commit."), 409
        current = client.get(f"/repos/{owner}/{name}/git/commits/{parent_sha}")
        if current["status"] != 200:
            raise gh.GitHubError("Não foi possível ler o commit atual.", current["status"])
        tree_entries = []
        for change in changes:
            if change["action"] == "delete":
                tree_entries.append({"path": change["path"], "mode": "100644", "type": "blob", "sha": None})
            else:
                content = base64.b64encode(change["content"].encode("utf-8")).decode("ascii")
                blob = client.mutate("POST", f"/repos/{owner}/{name}/git/blobs", {"content": content, "encoding": "base64"})
                tree_entries.append({"path": change["path"], "mode": "100644", "type": "blob", "sha": blob["data"]["sha"]})
        tree = client.mutate("POST", f"/repos/{owner}/{name}/git/trees", {"base_tree": current["data"]["tree"]["sha"], "tree": tree_entries})
        commit = client.mutate("POST", f"/repos/{owner}/{name}/git/commits", {"message": message,
                                "tree": tree["data"]["sha"], "parents": [parent_sha]})
        client.mutate("PATCH", ref_path, {"sha": commit["data"]["sha"], "force": False})
        _invalidate_github_data()
        return jsonify(ok=True, sha=commit["data"]["sha"], url=commit["data"].get("html_url"))
    except gh.GitHubError as exc:
        return _repo_manager_error(exc)


@app.route("/api/theme", methods=["POST"])
@login_required
def api_theme():
    theme = (request.get_json(silent=True) or {}).get("theme")
    if theme not in ("light", "dark"):
        return jsonify(ok=False, error="Tema inválido."), 400
    db.set_setting("theme", theme)
    return jsonify(ok=True)


def parse_settings_form(f):
    out = {}
    user = f.get("github_user", "").strip().lstrip("@")
    if not USER_RE.match(user):
        return None, "Usuário do GitHub inválido."
    out["github_user"] = user
    token = f.get("github_token", "").strip()
    if f.get("clear_token") == "1":
        out["github_token"] = ""
    elif token:
        if len(token) < 20 or re.search(r"\s", token):
            return None, "Formato de token inválido."
        out["github_token"] = token

    def pick(name, allowed):
        got = set(f.getlist(name))
        return [k for k in allowed if k in got]

    def number(name, lo, hi, default):
        try:
            v = int(f.get(name, default))
        except (TypeError, ValueError):
            v = default
        return max(lo, min(hi, v))

    out["metrics"] = pick("metrics", an.METRIC_KEYS)
    out["cards"] = pick("cards", an.CARD_KEYS)
    out["charts"] = pick("charts", an.CHART_KEYS)
    out["rankings"] = pick("rankings", an.RANKING_KEYS)
    auto = number("auto_refresh_min", 0, 1440, 0)
    out["auto_refresh_min"] = 5 if 0 < auto < 5 else auto
    out["cache_ttl_min"] = number("cache_ttl_min", 1, 240, 10)
    out["ranking_size"] = number("ranking_size", 3, 20, 5)
    out["include_forks"] = f.get("include_forks") == "1"
    out["include_archived"] = f.get("include_archived") == "1"
    out["show_descriptions"] = f.get("show_descriptions") == "1"
    out["open_first"] = f.get("open_first") == "1"
    out["theme"] = f.get("theme") if f.get("theme") in ("light", "dark") else "light"
    out["default_sort"] = f.get("default_sort") if f.get("default_sort") in an.SORT_KEYS else "stars"
    cmp_days = number("compare_days", 0, 30, 1)
    out["compare_days"] = cmp_days if cmp_days in an.COMPARE_DAYS else 1
    return out, None


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings_page():
    cur = db.get_settings()
    if request.method == "POST":
        new, err = parse_settings_form(request.form)
        if err:
            flash(err, "danger")
            return redirect(url_for("settings_page"))
        if new["github_user"].lower() != cur["github_user"].lower() or "github_token" in new:
            db.cache_clear()
        db.save_settings(new)
        flash("Configurações salvas.", "success")
        return redirect(url_for("settings_page"))
    env_token = os.environ.get("GITHUB_TOKEN", "").strip()
    hint = mask_token(cur["github_token"]) or (mask_token(env_token) + " (.env)" if env_token else "")
    return render_template("settings.html", token_hint=hint, cards=an.CARDS, metrics=an.METRICS,
                           rankings=an.RANKINGS, charts=an.CHARTS, sorts=an.SORTS, compare=an.COMPARE)


@app.route("/settings/reset", methods=["POST"])
@login_required
def settings_reset():
    db.reset_settings()
    flash("Padrões restaurados (usuário, token e senha foram mantidos).", "success")
    return redirect(url_for("settings_page"))


@app.route("/settings/password", methods=["POST"])
@login_required
def settings_password():
    f = request.form
    if not check_password_hash(db.get_setting("password_hash"), f.get("current", "")):
        flash("Senha atual incorreta.", "danger")
    elif len(f.get("new", "")) < 8:
        flash("A nova senha precisa ter pelo menos 8 caracteres.", "danger")
    elif f.get("new") != f.get("new2"):
        flash("As novas senhas não conferem.", "danger")
    else:
        db.set_setting("password_hash", generate_password_hash(f["new"]))
        flash("Senha alterada.", "success")
    return redirect(url_for("settings_page"))


def main():
    threading.Thread(target=_scheduler_loop, daemon=True).start()
    if os.environ.get("AUTO_OPEN_BROWSER", "1").strip() == "1":
        threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()
    print(f"GitHub Analytics em http://localhost:{PORT}  (Ctrl+C para parar)")
    try:
        from waitress import serve
        serve(app, host=HOST, port=PORT, threads=8)
    except ImportError:
        app.run(host=HOST, port=PORT, debug=False, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
