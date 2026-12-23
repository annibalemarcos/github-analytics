"""Cliente da API oficial do GitHub (REST) com paginacao, timeout, cache em SQLite e controle de rate limit."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import parse_qs, quote, urlencode, urlparse

import requests

import database as db

API = "https://api.github.com"
TIMEOUT = (6, 20)  # (conexao, leitura) em segundos
MAX_WORKERS = 6
MAX_PAGES = 50


class GitHubError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class AuthError(GitHubError):
    pass


class RateLimitError(GitHubError):
    def __init__(self, reset=None):
        self.reset = reset
        when = datetime.fromtimestamp(reset).strftime("%H:%M") if reset else "mais tarde"
        super().__init__(f"Limite de requisições da API do GitHub atingido (libera às {when}).", 403)


class NetworkError(GitHubError):
    pass


class GitHubClient:
    def __init__(self, token=None, ttl=600, bypass=False):
        self.token = token or None
        self.ttl = ttl
        self.bypass = bypass
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "github-analytics-local",
        })
        if self.token:
            self.session.headers["Authorization"] = f"Bearer {self.token}"
        self.rate = {"limit": None, "remaining": None, "reset": None}
        self.calls = 0
        self.cache_hits = 0
        self._lock = threading.Lock()

    # ------------------------------------------------------------ baixo nivel
    def _update_rate(self, r):
        try:
            with self._lock:
                self.rate = {"limit": int(r.headers["X-RateLimit-Limit"]),
                             "remaining": int(r.headers["X-RateLimit-Remaining"]),
                             "reset": int(r.headers["X-RateLimit-Reset"])}
        except (KeyError, ValueError):
            pass

    def _check_budget(self):
        with self._lock:
            rem, reset = self.rate["remaining"], self.rate["reset"]
        if rem is not None and rem <= 1 and reset and reset > time.time():
            raise RateLimitError(reset)

    def _send(self, path, params):
        last = None
        for attempt in range(3):
            try:
                with self._lock:
                    self.calls += 1
                r = self.session.get(API + path, params=params, timeout=TIMEOUT)
            except (requests.Timeout, requests.ConnectionError) as exc:
                last = exc
                time.sleep(1.2 * (attempt + 1))
                continue
            self._update_rate(r)
            if r.status_code >= 500 and attempt < 2:
                time.sleep(1.2 * (attempt + 1))
                continue
            return r
        raise NetworkError(f"Falha de rede ou timeout ao falar com o GitHub ({type(last).__name__}).")

    def get(self, path, params=None):
        """GET com cache. Retorna {'status', 'data', 'last'} (last = ultima pagina do header Link)."""
        params = dict(params or {})
        key = f"{'a' if self.token else 'n'}|{path}|{urlencode(sorted(params.items()))}"
        if not self.bypass:
            hit = db.cache_get(key, self.ttl)
            if hit is not None:
                with self._lock:
                    self.cache_hits += 1
                return hit
        self._check_budget()
        r = self._send(path, params)
        status = r.status_code
        if status == 401:
            raise AuthError("Token inválido, expirado ou sem permissão (HTTP 401).", 401)
        if status in (403, 429):
            limited = (status == 429 or r.headers.get("X-RateLimit-Remaining") == "0"
                       or "rate limit" in r.text.lower() or r.headers.get("Retry-After"))
            if limited:
                reset = int(r.headers.get("X-RateLimit-Reset") or 0) or None
                raise RateLimitError(reset)
            result = {"status": 403, "data": None, "last": None}
        elif status in (204, 404, 409):
            result = {"status": status, "data": None, "last": None}
        elif status == 200:
            try:
                data = r.json()
            except ValueError:
                raise GitHubError(f"Resposta inválida do GitHub em {path}.", status)
            last = None
            link = r.links.get("last")
            if link:
                last = int(parse_qs(urlparse(link["url"]).query).get("page", ["0"])[0]) or None
            result = {"status": 200, "data": data, "last": last}
        else:
            raise GitHubError(f"GitHub respondeu HTTP {status} em {path}.", status)
        if self.ttl > 0:
            db.cache_set(key, result)
        return result

    def mutate(self, method, path, payload=None):
        """Executa uma mutação REST sem cache e sem repetição automática."""
        if not self.token:
            raise AuthError("Configure um token do GitHub para gerenciar repositórios.", 401)
        method = method.upper()
        if method not in ("POST", "PATCH", "DELETE"):
            raise ValueError("Método de alteração inválido.")
        try:
            with self._lock:
                self.calls += 1
            response = self.session.request(method, API + path, json=payload, timeout=TIMEOUT)
        except (requests.Timeout, requests.ConnectionError) as exc:
            # A solicitação pode ter chegado ao GitHub antes do timeout. Não repetir uma mutação.
            raise NetworkError("Falha de rede ao falar com o GitHub. Verifique o estado do repositório antes de tentar novamente.") from exc
        self._update_rate(response)
        if response.status_code in (200, 201, 204):
            try:
                data = response.json() if response.content else None
            except ValueError:
                data = None
            return {"status": response.status_code, "data": data}
        if response.status_code == 401:
            raise AuthError("Token inválido ou expirado (HTTP 401).", 401)
        if response.status_code in (403, 429):
            if response.status_code == 429 or response.headers.get("X-RateLimit-Remaining") == "0" or "rate limit" in response.text.lower():
                reset = int(response.headers.get("X-RateLimit-Reset") or 0) or None
                raise RateLimitError(reset)
        try:
            detail = response.json().get("message")
        except (ValueError, AttributeError):
            detail = None
        messages = {403: "O token não tem permissão para esta operação.", 404: "Repositório não encontrado ou sem permissão.",
                    422: "O GitHub rejeitou os dados. Confira o nome e os campos informados."}
        raise GitHubError(detail or messages.get(response.status_code, f"GitHub respondeu HTTP {response.status_code}."), response.status_code)

    def count_items(self, path, params=None):
        """Conta itens de uma lista usando per_page=1 e o header Link (1 requisicao)."""
        p = dict(params or {})
        p["per_page"] = 1
        r = self.get(path, p)
        if r["status"] in (204, 404, 409):
            return 0
        if r["status"] != 200:
            return None
        return r["last"] or len(r["data"] or [])

    # ------------------------------------------------------------ repositorios
    def list_repos(self, user, include_forks=True, include_archived=True):
        login = None
        if self.token:
            me = self.get("/user")
            if me["status"] == 200:
                login = me["data"].get("login")
        if login and login.lower() == user.lower():
            path = "/user/repos"
            params = {"affiliation": "owner", "visibility": "all", "sort": "pushed", "per_page": 100}
        else:
            path = f"/users/{quote(user)}/repos"
            params = {"type": "owner", "sort": "pushed", "per_page": 100}
        raws = []
        for page in range(1, MAX_PAGES + 1):
            res = self.get(path, {**params, "page": page})
            if res["status"] == 404:
                raise GitHubError(f"Usuário '{user}' não encontrado no GitHub.", 404)
            if res["status"] != 200:
                raise GitHubError(f"Não foi possível listar os repositórios (HTTP {res['status']}).", res["status"])
            items = res["data"] or []
            raws.extend(items)
            if len(items) < 100:
                break
        raws = [r for r in raws if (include_forks or not r.get("fork")) and (include_archived or not r.get("archived"))]
        return raws, login


# ------------------------------------------------------------------ coleta
def _base_repo(raw):
    lic = raw.get("license") or {}
    return {
        "name": raw["name"], "full_name": raw.get("full_name") or raw["name"],
        "description": raw.get("description"), "url": raw.get("html_url"),
        "language": raw.get("language"),
        "stars": raw.get("stargazers_count", 0), "forks": raw.get("forks_count", 0),
        "open_issues": raw.get("open_issues_count", 0),  # a API do GitHub inclui Pull Requests nesta contagem
        "watchers": None, "releases": None, "commits": None, "contributors": None,
        "languages": [], "created_at": raw.get("created_at"), "updated_at": raw.get("updated_at"),
        "pushed_at": raw.get("pushed_at"), "private": bool(raw.get("private")), "fork": bool(raw.get("fork")),
        "archived": bool(raw.get("archived")), "default_branch": raw.get("default_branch"),
        "license": lic.get("spdx_id") if lic.get("spdx_id") not in (None, "NOASSERTION") else None,
        "traffic": "disabled", "views": None, "views_uniques": None, "clones": None, "clones_uniques": None,
        "referrers": [], "paths": [], "referrers_ok": False, "paths_ok": False, "daily": {"views": [], "clones": []},
    }


def _lang_list(data):
    total = sum(data.values()) or 1
    return [{"name": k, "bytes": v, "pct": round(v / total * 100, 1)}
            for k, v in sorted(data.items(), key=lambda kv: kv[1], reverse=True)]


def _collect_repo(client, raw, metrics, warn):
    repo = _base_repo(raw)
    owner = (raw.get("owner") or {}).get("login", "")
    base = f"/repos/{quote(owner)}/{quote(repo['name'])}"

    def run(label, fn):
        try:
            return fn()
        except RateLimitError as exc:
            warn.add(f"rate:{exc.reset or 0}")
        except GitHubError as exc:
            warn.add(f"err:{label}: {exc}")
        return None

    if "watchers" in metrics:
        d = run("watchers", lambda: client.get(base))
        if d and d["status"] == 200:
            repo["watchers"] = d["data"].get("subscribers_count")
    if "languages" in metrics:
        d = run("linguagens", lambda: client.get(base + "/languages"))
        if d and d["status"] == 200:
            repo["languages"] = _lang_list(d["data"] or {})
    if "releases" in metrics:
        repo["releases"] = run("releases", lambda: client.count_items(base + "/releases"))
    if "commits" in metrics:
        repo["commits"] = run("commits", lambda: client.count_items(base + "/commits"))
    if "contributors" in metrics:
        repo["contributors"] = run("contributors", lambda: client.count_items(base + "/contributors", {"anon": "true"}))

    if "traffic" in metrics:
        if not client.token:
            repo["traffic"] = "no_token"
        else:
            v = run("views", lambda: client.get(base + "/traffic/views"))
            if v is None:
                repo["traffic"] = "error"
            elif v["status"] != 200:
                repo["traffic"] = "forbidden"
                warn.add("traffic_forbidden")
            else:
                repo["traffic"] = "ok"
                repo["views"] = v["data"].get("count", 0)
                repo["views_uniques"] = v["data"].get("uniques", 0)
                repo["daily"]["views"] = v["data"].get("views", [])
                c = run("clones", lambda: client.get(base + "/traffic/clones"))
                if c and c["status"] == 200:
                    repo["clones"] = c["data"].get("count", 0)
                    repo["clones_uniques"] = c["data"].get("uniques", 0)
                    repo["daily"]["clones"] = c["data"].get("clones", [])
                ref = run("referrers", lambda: client.get(base + "/traffic/popular/referrers"))
                if ref and ref["status"] == 200:
                    repo["referrers"] = (ref["data"] or [])[:10]
                    repo["referrers_ok"] = True
                pth = run("páginas populares", lambda: client.get(base + "/traffic/popular/paths"))
                if pth and pth["status"] == 200:
                    repo["paths"] = (pth["data"] or [])[:10]
                    repo["paths_ok"] = True
    return repo


def _humanize(warn, token, metrics):
    out = []
    resets = [int(w.split(":")[1]) for w in warn if w.startswith("rate:")]
    if resets:
        when = datetime.fromtimestamp(max(resets)).strftime("%H:%M") if max(resets) else "mais tarde"
        out.append(f"Limite de requisições da API atingido: alguns dados ficaram em branco (libera às {when}).")
    if "traffic_forbidden" in warn:
        out.append("Traffic indisponível em alguns repositórios: o token precisa de permissão de push/administração neles.")
    errs = sorted(w[4:] for w in warn if w.startswith("err:"))
    for e in errs[:5]:
        out.append(f"Falha parcial — {e}")
    if not token:
        out.append("Sem token: limite de 60 requisições/hora e sem dados de Traffic. Configure um token em ⚙️ Configurações.")
    return out


def collect_all(user, token, metrics, include_forks, include_archived, ttl, bypass=False):
    client = GitHubClient(token, ttl=ttl, bypass=bypass)
    raws, login = client.list_repos(user, include_forks, include_archived)
    warn = set()
    metrics = set(metrics)

    def work(raw):
        try:
            return _collect_repo(client, raw, metrics, warn)
        except Exception as exc:  # um repositório com problema não derruba a coleta inteira
            warn.add(f"err:{raw.get('name')}: {exc}")
            return _base_repo(raw)

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        repos = list(pool.map(work, raws))

    if "traffic" not in metrics:
        state = "disabled"
    elif not token:
        state = "no_token"
    else:
        ok = sum(1 for r in repos if r["traffic"] == "ok")
        state = "ok" if ok == len(repos) else ("partial" if ok else "unavailable")

    return {
        "user": user, "login": login, "authenticated": bool(token),
        "collected_at": datetime.now(timezone.utc).strftime(db.FMT),
        "repos": repos, "warnings": _humanize(warn, token, metrics), "traffic_state": state,
        "rate": client.rate, "calls": client.calls, "cache_hits": client.cache_hits,
    }


def test_connection(user, token):
    """Valida usuario e token e devolve o rate limit atual. Levanta GitHubError em caso de falha."""
    c = GitHubClient(token, ttl=0, bypass=True)
    out = {"authenticated": False, "login": None, "public_repos": None, "notes": []}
    if token:
        me = c.get("/user")
        out["authenticated"] = True
        out["login"] = (me["data"] or {}).get("login")
    res = c.get(f"/users/{quote(user)}")
    if res["status"] == 404:
        raise GitHubError(f"Usuário '{user}' não encontrado no GitHub.", 404)
    if res["status"] != 200:
        raise GitHubError(f"GitHub respondeu HTTP {res['status']} ao consultar o usuário.", res["status"])
    out["public_repos"] = res["data"].get("public_repos")
    c.get("/rate_limit")
    rate = dict(c.rate)
    rate["reset_text"] = datetime.fromtimestamp(rate["reset"]).strftime("%d/%m %H:%M") if rate.get("reset") else None
    out["rate"] = rate
    if not token:
        out["notes"].append("Sem token: limite de 60 req/h e sem Traffic (views/clones).")
    elif out["login"] and out["login"].lower() != user.lower():
        out["notes"].append(f"O token pertence a '{out['login']}'. Traffic só funciona em repositórios onde ele tem permissão de push.")
    return out
