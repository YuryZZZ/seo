"""Search Silo desktop app: a local web page for connections, sites, runs and reports.

    python -m search_silo.app             open the app in the browser
    python -m search_silo.app run         run every saved site once, no window (for the daily schedule)

Standard library only. Listens on 127.0.0.1. Every request is checked for a local Host name, and
every API call needs the token embedded in the page, so other websites cannot drive the app."""
from __future__ import annotations

import glob
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from . import auth, envfile, gcloud_bridge, jobs, selfcheck
from .errors import NotConfigured, ProviderError
from .http import redact
from .models import utcnow
from .oauth import KINDS, OAuth, parse_google_client
from .page_audit import domain_of
from .providers import bing as bing_mod
from .providers.keyword_volume import GEO_IDS, LANGUAGE_IDS
from .registry import ENGINES, UNAVAILABLE, Registry
from .report_html import build_report
from .store import Store
from .vault import Vault

PORT = 8765
WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_BODY = 1_000_000
TASK_NAME = "Search Silo daily"
_NO_WINDOW = {"creationflags": 0x08000000} if sys.platform == "win32" else {}

# how: oauth = browser sign-in popup; key = provider page + native prompt; generated; builtin
CONNECTIONS: list[dict[str, Any]] = [
    {"id": "google_search_console", "title": "Google Search Console", "how": "oauth", "checks": ["gsc"], "cost": "Free",
     "gives": "Clicks, impressions and positions for your own sites, including AI features"},
    {"id": "bing", "title": "Bing Webmaster Tools", "how": "oauth", "checks": ["bing"], "cost": "Free",
     "env": [["BING_WEBMASTER_API_KEY", "API key", True]], "page": "https://www.bing.com/webmasters/",
     "gives": "Bing queries and pages for your own sites"},
    {"id": "google_ads", "title": "Google Ads Keyword Planner", "how": "oauth", "checks": ["ads_keywords"],
     "cost": "Free with an Ads account", "page": "https://ads.google.com/aw/apicenter",
     "env": [["GOOGLE_ADS_DEVELOPER_TOKEN", "Developer token", True], ["GOOGLE_ADS_CUSTOMER_ID", "Customer ID (digits only)", False]],
     "gives": "Search volumes from Google"},
    {"id": "google_api", "title": "Google page speed and entities", "how": "key", "checks": ["psi", "crux", "kg"], "cost": "Free",
     "env": [["GOOGLE_API_KEY", "Google API key", True]], "page": "https://console.cloud.google.com/apis/credentials",
     "gives": "PageSpeed, Chrome UX Report and Knowledge Graph"},
    {"id": "serper", "title": "Serper", "how": "key", "checks": ["serper"], "cost": "Paid per search",
     "env": [["SERPER_API_KEY", "API key", True]], "page": "https://serper.dev/api-keys", "gives": "Google results"},
    {"id": "serpapi", "title": "SerpApi", "how": "key", "checks": ["serpapi", "features"], "cost": "Uses plan quota",
     "env": [["SERPAPI_KEY", "API key", True]], "page": "https://serpapi.com/manage-api-key",
     "gives": "Google, Bing, DuckDuckGo and Yahoo results, plus AI Overviews"},
    {"id": "brave", "title": "Brave Search", "how": "key", "checks": ["brave"], "cost": "Paid per search",
     "env": [["BRAVE_SEARCH_API_KEY", "API key", True]], "page": "https://api-dashboard.search.brave.com/app/keys",
     "gives": "Brave results"},
    {"id": "dataforseo", "title": "DataForSEO", "how": "key", "checks": ["dfs_keywords", "backlinks"], "cost": "Paid per request",
     "env": [["DATAFORSEO_LOGIN", "API login", False], ["DATAFORSEO_PASSWORD", "API password", True]],
     "page": "https://app.dataforseo.com/api-access", "gives": "Search volumes and competitor backlinks"},
    {"id": "open_pagerank", "title": "Open PageRank", "how": "key", "checks": ["opr"], "cost": "Free",
     "env": [["OPEN_PAGERANK_API_KEY", "API key", True]], "page": "https://www.domcop.com/openpagerank/",
     "gives": "Authority score for competing domains"},
    {"id": "openai", "title": "ChatGPT search (OpenAI)", "how": "key", "checks": ["openai"], "cost": "Paid per question",
     "env": [["OPENAI_API_KEY", "API key", True]], "page": "https://platform.openai.com/api-keys",
     "gives": "Whether ChatGPT-style answers cite you"},
    {"id": "perplexity", "title": "Perplexity", "how": "key", "checks": ["perplexity"], "cost": "Paid per question",
     "env": [["PERPLEXITY_API_KEY", "API key", True]], "page": "https://www.perplexity.ai/settings/api",
     "gives": "Whether Perplexity answers cite you"},
    {"id": "gemini", "title": "Gemini with Google Search", "how": "key", "checks": ["gemini"], "cost": "Paid per question",
     "env": [["GEMINI_API_KEY", "API key", True]], "page": "https://aistudio.google.com/apikey",
     "gives": "Whether Gemini answers cite you"},
    {"id": "indexnow", "title": "IndexNow", "how": "generated", "checks": ["indexnow"], "cost": "Free",
     "env": [["INDEXNOW_KEY", "Site key", True]], "gives": "Tells Bing and others about new pages"},
    {"id": "duckduckgo", "title": "DuckDuckGo instant answers", "how": "builtin", "checks": ["ddg"], "cost": "Free",
     "gives": "Instant answers; no account needed"},
]
BY_ID = {c["id"]: c for c in CONNECTIONS}
FREE_CHECKS = [c.attr for c in selfcheck.CHECKS if c.cost == "free" and c.call]


class UserError(Exception):
    """A message that is safe and useful to show in the page."""


class App:
    def __init__(self, folder: str | None = None, port: int = PORT) -> None:
        self.vault = Vault(folder)
        self.oauth = OAuth(self.vault)
        self.port = port
        self.token = secrets.token_urlsafe(32)
        self.reg = Registry()
        self.lock = threading.RLock()
        self.busy: dict[str, str] = {}          # connection id -> what is happening
        self.messages: dict[str, str] = {}      # connection id -> last problem
        self.tests: dict[str, dict[str, Any]] = {}
        self.run: dict[str, Any] | None = None
        self.stop = threading.Event()
        self.cloud: dict[str, Any] = {"available": gcloud_bridge.available(), "account": None, "project": "",
                                      "found": None, "busy": "", "message": ""}
        self._own_env: set[str] = set()
        self.apply_keys()
        auth.TOKEN_SOURCES[:] = [self.oauth.google_source]
        bing_mod.TOKEN_SOURCE = self._bing_token

    # ---- keys
    def apply_keys(self) -> None:
        saved = {k: v for k, v in self.vault.section("keys").items() if k in envfile.KNOWN_KEYS}
        for name in self._own_env - set(saved):
            os.environ.pop(name, None)
        os.environ.update(saved)
        self._own_env = set(saved)

    def _bing_token(self) -> str | None:
        try:
            return self.oauth.token("bing")
        except NotConfigured:
            if os.getenv("BING_WEBMASTER_API_KEY"):
                return None
            raise

    def save_keys(self, values: dict[str, str]) -> list[str]:
        clean = {k: str(v).strip() for k, v in values.items() if k in envfile.KNOWN_KEYS and str(v).strip()}
        if clean:
            self.vault.put("keys", clean)
            self.apply_keys()
            for conn in CONNECTIONS:           # old test results no longer describe the new key
                if any(e[0] in clean for e in conn.get("env", [])):
                    for check in conn["checks"]:
                        self.tests.pop(check, None)
                    self.messages.pop(conn["id"], None)
        return sorted(clean)

    # ---- state (names and flags only, never a value)
    def connection_state(self, conn: dict[str, Any]) -> dict[str, Any]:
        cid = conn["id"]
        have = [bool((os.getenv(e[0]) or "").strip()) for e in conn.get("env", [])]
        out = {k: conn[k] for k in ("id", "title", "how", "gives", "cost")}
        signed = self.oauth.info(cid) if conn["how"] == "oauth" else None
        ok = bool(signed and not signed["broken"])
        if conn["how"] == "builtin":
            connected = True
        elif cid == "bing":
            connected = ok or all(have)
        elif cid == "google_ads":
            connected = ok and all(have)
        elif conn["how"] == "oauth":
            connected = ok
        else:
            connected = all(have)
        out.update(connected=connected, signed_in=ok, sign_in_broken=bool(signed and signed["broken"]),
                   keys_present=bool(have) and all(have), has_keys=bool(have), page=conn.get("page"),
                   needs_client=conn["how"] == "oauth" and not self.oauth.client(KINDS[cid]["family"]),
                   expires_at=signed.get("expires_at") if signed else None,
                   busy=self.busy.get(cid, ""), message=self.messages.get(cid, ""),
                   tests=[{"name": c, **self.tests[c]} for c in conn["checks"] if c in self.tests])
        if cid == "indexnow" and connected:
            out["public_key"] = os.getenv("INDEXNOW_KEY")     # IndexNow keys are public by design
        return out

    def state(self) -> dict[str, Any]:
        client = self.oauth.client("google") or {}
        with self.lock:
            return {
                "connections": [self.connection_state(c) for c in CONNECTIONS],
                "google_client": {"set": bool(client), "project_id": client.get("project_id", "")},
                "bing_redirect": self.redirect("bing"), "cloud": dict(self.cloud),
                "env_file": self.env_file_names(), "protection": self.vault.protection,
                "sites": self.sites(), "run": self.run, "history": self.history(),
                "schedule": self.vault.get("settings", "schedule"), "can_schedule": sys.platform == "win32",
                "options": {"countries": sorted(GEO_IDS), "languages": sorted(LANGUAGE_IDS), "engines": ENGINES,
                            "steps": jobs.STEP_ORDER},
                "unavailable": UNAVAILABLE,
            }

    # ---- connecting
    def redirect(self, family: str) -> str:
        host = "127.0.0.1" if family == "google" else "localhost"
        return f"http://{host}:{self.port}/oauth/{family}/callback"

    def sign_in(self, cid: str) -> dict[str, Any]:
        if cid not in KINDS:
            raise UserError("This service has no browser sign-in.")
        family = KINDS[cid]["family"]
        if not self.oauth.client(family):
            raise UserError("The one-time setup for this sign-in is not done yet.")
        self.messages.pop(cid, None)
        return {"url": self.oauth.start(cid, self.redirect(family))}

    def finish_sign_in(self, family: str, query: dict[str, str]) -> str:
        kind = self.oauth.finish(family, query)
        self.messages.pop(kind, None)
        checks = [c for c in BY_ID[kind]["checks"] if c in FREE_CHECKS]
        if checks:
            self.background(kind, "Checking the connection", lambda: self.test(checks))
        return kind

    def background(self, cid: str, label: str, work) -> None:
        with self.lock:
            if cid in self.busy:
                raise UserError("Already working on that one.")
            self.busy[cid] = label
            self.messages.pop(cid, None)

        def go():
            try:
                work()
            except (UserError, NotConfigured, ProviderError, gcloud_bridge.GcloudError, ValueError) as exc:
                self.messages[cid] = redact(str(exc))[:300]
            except Exception as exc:
                self.messages[cid] = f"Something went wrong ({type(exc).__name__})."
            finally:
                with self.lock:
                    self.busy.pop(cid, None)
        threading.Thread(target=go, daemon=True).start()

    def prompt(self, title: str, fields: list[list]) -> dict[str, str]:
        res = subprocess.run([sys.executable, "-m", "search_silo.keyprompt", title, json.dumps(fields, allow_nan=False)],
                             capture_output=True, text=True, timeout=900, cwd=ROOT, encoding="utf-8", **_NO_WINDOW)
        try:
            data = json.loads(res.stdout or "{}")
        except ValueError:
            data = {}
        if "values" not in data:
            raise UserError("The key window could not open on this computer. Use a .env file instead.")
        return data["values"]

    def add_keys(self, cid: str) -> dict[str, Any]:
        conn = BY_ID[cid]
        fields = conn.get("env")
        if not fields or conn["how"] == "generated":
            raise UserError("This service does not use a key.")

        def work():
            values = self.prompt(conn["title"], fields)
            if not self.save_keys(values):
                raise UserError("Nothing was saved.")
            free = [c for c in conn["checks"] if c in FREE_CHECKS]
            if free:
                self.test(free)
        self.background(cid, "Waiting for the key window", work)
        return {"url": conn.get("page")}

    def bing_client(self) -> None:
        def work():
            v = self.prompt("Bing sign-in client", [["client_id", "Client ID", False], ["client_secret", "Client secret", True]])
            if not v.get("client_id") or not v.get("client_secret"):
                raise UserError("Both the client ID and the client secret are needed.")
            self.oauth.set_client("bing", v)
        self.background("bing", "Waiting for the key window", work)

    def google_client(self, text: str | None) -> dict[str, Any]:
        if text is None:
            pattern = os.path.join(os.path.expanduser("~"), "Downloads", "client_secret*.json")
            for path in sorted(glob.glob(pattern), key=os.path.getmtime, reverse=True):
                try:
                    with open(path, encoding="utf-8") as fh:
                        client = parse_google_client(fh.read(100_000))
                except (OSError, ValueError):
                    continue
                self.oauth.set_client("google", client)
                return {"file": os.path.basename(path)}
            raise UserError("No Google client file found in your Downloads folder.")
        self.oauth.set_client("google", parse_google_client(text))
        return {"file": "the file you chose"}

    def disconnect(self, cid: str) -> dict[str, Any]:
        conn = BY_ID[cid]
        revoked = self.oauth.disconnect(cid) if cid in KINDS and self.oauth.info(cid) else None
        names = [e[0] for e in conn.get("env", [])]
        self.vault.drop("keys", names)
        self.apply_keys()
        for c in conn["checks"]:
            self.tests.pop(c, None)
        self.messages.pop(cid, None)
        left = [n for n in names if os.getenv(n)]
        if left:
            self.messages[cid] = "Still set outside the app, in the environment or a .env file."
        return {"revoked": revoked}

    def generate_indexnow(self) -> None:
        self.save_keys({"INDEXNOW_KEY": secrets.token_hex(16)})

    # ---- keys that already exist elsewhere
    def _env_values(self) -> dict[str, str]:
        found: dict[str, str] = {}
        for path in (os.path.join(ROOT, ".env"), os.path.join(os.path.dirname(ROOT), ".env")):
            for name, value in (envfile._read(path) or {}).items():
                if name in envfile.KNOWN_KEYS and not name.startswith("SEARCH_SILO_") and value.strip():
                    found.setdefault(name, value)
        return found

    def env_file_names(self) -> list[str]:
        saved = set(self.vault.names("keys"))
        return sorted(n for n in self._env_values() if n not in saved)

    def import_env(self) -> list[str]:
        saved = set(self.vault.names("keys"))
        return self.save_keys({k: v for k, v in self._env_values().items() if k not in saved})

    def cloud_job(self, label: str, work) -> None:
        with self.lock:
            if self.cloud["busy"]:
                raise UserError("Google Cloud is already busy.")
            self.cloud.update(busy=label, message="")

        def go():
            try:
                work()
            except (gcloud_bridge.GcloudError, UserError) as exc:
                self.cloud["message"] = redact(str(exc))
            except Exception as exc:
                self.cloud["message"] = f"Something went wrong ({type(exc).__name__})."
            finally:
                self.cloud["busy"] = ""
        threading.Thread(target=go, daemon=True).start()

    def cloud_check(self, login: bool) -> None:
        def work():
            if login:
                gcloud_bridge.login()
            self.cloud["account"] = gcloud_bridge.account() or None
            self.cloud["project"] = self.vault.get("settings", "cloud_project") or gcloud_bridge.default_project()
        self.cloud_job("Finish signing in in the browser" if login else "Checking the sign-in", work)

    def cloud_find(self, project: str) -> None:
        project = gcloud_bridge.check_project(project)

        def work():
            self.cloud["found"] = None
            found = gcloud_bridge.find(project)
            self.vault.put("settings", {"cloud_project": project})
            self.cloud.update(project=project, found=sorted(found))
        self.cloud_job("Looking for stored keys", work)

    def cloud_import(self, names: list[str]) -> None:
        project = self.cloud["project"]

        def work():
            found = gcloud_bridge.find(project)
            values, failed = {}, []
            for name in names:
                if name in found:
                    try:
                        values[name] = gcloud_bridge.read(project, found[name])
                    except gcloud_bridge.GcloudError:
                        failed.append(name)
            done = self.save_keys(values)
            self.cloud["message"] = f"{len(done)} keys saved." + (f" Could not read: {', '.join(failed)}." if failed else "")
        self.cloud_job("Bringing in the keys", work)

    # ---- testing
    def test(self, checks: list[str]) -> None:
        for name, res in selfcheck.run_checks(self.reg, only=checks)["results"].items():
            if res["status"] == "skipped":
                self.tests.pop(name, None)
                continue
            text = "; ".join(res.get("problems") or []) or res.get("note") or ""
            self.tests[name] = {"status": res["status"], "detail": text[:240], "at": utcnow()}

    def test_connections(self, ids: list[str], free_only: bool) -> None:
        for cid in ids:
            checks = [c for c in BY_ID[cid]["checks"] if c != "indexnow" and (not free_only or c in FREE_CHECKS)]
            if checks and self.connection_state(BY_ID[cid])["connected"] and cid not in self.busy:
                self.background(cid, "Testing", lambda c=checks: self.test(c))

    # ---- sites
    @property
    def sites_path(self) -> str:
        return os.path.join(self.vault.folder, "sites.json")

    def sites(self) -> list[dict[str, Any]]:
        try:
            with open(self.sites_path, encoding="utf-8") as fh:
                return json.load(fh)["sites"]
        except (OSError, ValueError, KeyError):
            return []

    def _write_sites(self, sites: list[dict[str, Any]]) -> None:
        jobs.validate_config({"sites": sites})
        os.makedirs(self.vault.folder, exist_ok=True)
        tmp = self.sites_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"sites": sites}, fh, indent=2, ensure_ascii=False, allow_nan=False)
        os.replace(tmp, self.sites_path)

    def save_site(self, raw: dict[str, Any]) -> None:
        text = str(raw.get("domain") or "").strip()
        domain = domain_of(text if "//" in text else "https://" + text)
        if not domain or "." not in domain:
            raise UserError("Enter the site's address, for example example.com.")
        site: dict[str, Any] = {"domain": domain}
        for key in ("search_console_site", "bing_site", "country", "language"):
            if str(raw.get(key) or "").strip():
                site[key] = str(raw[key]).strip()
        site["keywords"] = list(dict.fromkeys(k.strip() for k in raw.get("keywords") or [] if str(k).strip()))
        site["engines"] = raw.get("engines") or ["google"]
        site["steps"] = raw.get("steps") or list(jobs.STEP_ORDER)
        site["use_search_console_queries"] = int(raw.get("use_search_console_queries") or 0)
        site["site_audit_limit"] = int(raw.get("site_audit_limit") or 50)
        with self.lock:
            others = [s for s in self.sites() if s["domain"] != domain and s["domain"] != raw.get("was")]
            self._write_sites(others + [site])

    def delete_site(self, domain: str) -> None:
        with self.lock:
            self._write_sites([s for s in self.sites() if s["domain"] != domain])

    def properties(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {"google": [], "bing": []}
        try:
            out["google"] = [s["siteUrl"] for s in self.reg.gsc.list_sites()
                             if s.get("permissionLevel") != "siteUnverifiedUser"]
        except (NotConfigured, ProviderError):
            pass
        try:
            out["bing"] = [s["Url"] for s in self.reg.bing.list_sites() if s.get("Url")]
        except (NotConfigured, ProviderError):
            pass
        return out

    # ---- runs
    def data_path(self, *parts: str) -> str:
        return os.path.join(self.vault.folder, *parts)

    def db_for(self, domain: str) -> str:
        return jobs.db_path_for(self.data_path("data", "silo.db"), domain)

    def estimate(self, site: dict[str, Any]) -> dict[str, Any]:
        """Upper bound on requests to services that charge or use quota, before anything runs."""
        kws = len(site.get("keywords") or []) + int(site.get("use_search_console_queries") or 0)
        steps, reg, lines = set(site.get("steps") or []), self.reg, []
        if "research" in steps:
            n = sum(1 for e in site["engines"] if reg._route(e))
            lines.append({"what": "result pages", "requests": kws * n})
        if "serp_features" in steps and reg.features.is_configured():
            lines.append({"what": "AI Overview checks", "requests": kws})
        if "ai_citations" in steps:
            lines.append({"what": "AI answers", "requests": kws * sum(1 for p in reg.answer_engines() if p.is_configured())})
        if "volumes" in steps and kws and reg.dfs_keywords.is_configured():
            lines.append({"what": "search volume lookups", "requests": -(-kws // 1000)})
        if "backlinks" in steps and reg.backlinks.is_configured():
            lines.append({"what": "backlink lookups", "requests": 21})
        lines = [x for x in lines if x["requests"]]
        return {"keywords": kws, "lines": lines, "total": sum(x["requests"] for x in lines)}

    def run_sites(self, domains: list[str], ready: threading.Event | None = None) -> dict[str, Any]:
        """Run the sites one step at a time so progress is visible and a run can be stopped."""
        sites = [s for s in self.sites() if s["domain"] in domains]
        with self.lock:
            if self.run and self.run["running"]:
                if ready:
                    ready.set()
                raise UserError("A run is already in progress.")
            if not sites:
                if ready:
                    ready.set()
                raise UserError("Add a site first.")
            self.stop.clear()
            self.run = {"running": True, "started_at": utcnow(), "stopped": False, "sites": [
                {"domain": s["domain"], "steps": [{"name": n, "status": "waiting", "detail": ""}
                                                  for n in jobs.STEP_ORDER if n in s["steps"]]} for s in sites]}
            if ready:
                ready.set()
        try:
            for site, view in zip(sites, self.run["sites"]):
                path = self.db_for(site["domain"])
                os.makedirs(os.path.dirname(path), exist_ok=True)
                store = Store(path)
                try:
                    for step in view["steps"]:
                        if self.stop.is_set():
                            self.run["stopped"] = True
                            step.update(status="skipped", detail="stopped")
                            continue
                        step["status"] = "running"
                        res = jobs.run_site({**site, "steps": [step["name"]]}, store, self.reg, self.data_path("briefs"))
                        got = res["steps"][step["name"]]
                        step.update(status=got["status"], detail=redact(got["detail"]))
                finally:
                    store.close()
        finally:
            for view in self.run["sites"]:
                for step in view["steps"]:
                    if step["status"] in ("running", "waiting"):
                        step.update(status="error", detail="the run ended early")
            self.run.update(running=False, finished_at=utcnow())
            self._remember_run(self.run)
        return self.run

    def start_run(self, domains: list[str]) -> None:
        if self.run and self.run["running"]:
            raise UserError("A run is already in progress.")
        if not self.sites():
            raise UserError("Add a site first.")

        ready = threading.Event()

        def go():
            try:
                self.run_sites(domains, ready=ready)
            except UserError:
                ready.set()
        threading.Thread(target=go, daemon=True).start()
        ready.wait(2.0)

    def _remember_run(self, run: dict[str, Any]) -> None:
        items = [{"started_at": run["started_at"], "finished_at": run["finished_at"], "stopped": run["stopped"],
                  "sites": run["sites"]}] + self.history()
        with open(self.data_path("runs.json"), "w", encoding="utf-8") as fh:
            json.dump(items[:30], fh, allow_nan=False)

    def history(self) -> list[dict[str, Any]]:
        try:
            with open(self.data_path("runs.json"), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return []

    def known_site(self, domain: str) -> dict[str, Any]:
        for s in self.sites():
            if s["domain"] == domain:
                return s
        raise UserError("That site is not in the app.")

    def report(self, domain: str) -> str | None:
        site = self.known_site(domain)
        path = self.db_for(site["domain"])
        if not os.path.exists(path):
            return None
        store = Store(path)
        try:
            html = build_report(store, site["domain"])
            return re.sub(r"Run: python -m [^<]*", "Start a run to fill this in.", html)   # app users have no command line
        finally:
            store.close()

    def briefs(self, domain: str) -> list[str]:
        folder = self.data_path("briefs", self.known_site(domain)["domain"])
        return sorted(os.path.basename(p) for p in glob.glob(os.path.join(glob.escape(folder), "*.json")))

    def brief(self, domain: str, name: str) -> bytes:
        if name not in self.briefs(domain):
            raise UserError("That brief does not exist.")
        with open(self.data_path("briefs", domain, name), "rb") as fh:
            return fh.read()

    # ---- automatic schedule (Windows Task Scheduler: daily or every N minutes)
    def set_schedule(self, at: str | None, every_minutes: int | None = None) -> None:
        if sys.platform != "win32":
            raise UserError("The automatic schedule is available on Windows only.")
        saved: str | None = None
        if every_minutes is not None:
            if not isinstance(every_minutes, int) or every_minutes < 5 or every_minutes > 1440:
                raise UserError("Choose an interval between 5 and 1440 minutes (for example 15).")
            saved = f"every:{every_minutes}"
        elif at and at.startswith("every:"):
            try:
                mins = int(at.split(":", 1)[1])
            except ValueError:
                raise UserError("Choose a valid interval such as every:15.") from None
            if mins < 5 or mins > 1440:
                raise UserError("Choose an interval between 5 and 1440 minutes (for example 15).")
            every_minutes = mins
            saved = f"every:{mins}"
        elif at:
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
                raise UserError("Choose a time such as 07:00, or an interval such as every:15.")
            saved = at

        if saved:
            script = os.path.join(ROOT, "Run Search Silo now.cmd")
            if every_minutes is not None:
                args = ["schtasks", "/Create", "/F", "/SC", "MINUTE", "/MO", str(every_minutes),
                        "/TN", TASK_NAME, "/TR", f'"{script}"']
            else:
                args = ["schtasks", "/Create", "/F", "/SC", "DAILY", "/TN", TASK_NAME,
                        "/TR", f'"{script}"', "/ST", saved]
        else:
            args = ["schtasks", "/Delete", "/F", "/TN", TASK_NAME]
        res = subprocess.run(args, capture_output=True, text=True, timeout=30, **_NO_WINDOW)
        if res.returncode and saved:
            raise UserError("Windows did not accept the schedule: " + (res.stderr or "").strip()[:160])
        self.vault.put("settings", {"schedule": saved})


# ---------------------------------------------------------------- web server

CALLBACK = """<!doctype html><html lang="en"><meta charset="utf-8"><title>{title}</title>
<link rel="stylesheet" href="/app.css"><body class="callback"><main><h1>{title}</h1><p>{text}</p></main>
<script src="/callback.js"></script></body></html>"""
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; "
       "frame-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
REPORT_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; frame-ancestors 'self'; sandbox"
FILES = {"/app.js": "text/javascript", "/app.css": "text/css", "/callback.js": "text/javascript"}


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "SearchSilo"
        sys_version = ""

        def log_message(self, *args):      # request lines can hold sign-in codes
            pass

        def send(self, status: int, body: bytes | str, ctype: str = "text/html", csp: str = CSP, extra=None) -> None:
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Security-Policy", csp)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def reply(self, data: Any, status: int = 200) -> None:
            self.send(status, json.dumps(data, default=str, allow_nan=False), "application/json")

        def local(self) -> bool:
            if self.headers.get("Host") in (f"127.0.0.1:{app.port}", f"localhost:{app.port}"):
                return True
            self.send(403, "Forbidden", "text/plain")
            return False

        def trusted(self) -> bool:
            if secrets.compare_digest(self.headers.get("X-Silo-Token") or "", app.token):
                return True
            self.reply({"error": "This page is out of date. Reload it."}, 403)
            return False

        def do_GET(self) -> None:
            if not self.local():
                return
            raw_path = self.path if isinstance(self.path, str) else ""
            if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_path):
                return self.reply({"error": "Malformed request path."}, 400)
            try:
                url = urllib.parse.urlsplit(raw_path)
            except ValueError:
                return self.reply({"error": "Malformed request path."}, 400)
            path = urllib.parse.unquote(url.path)
            query = dict(urllib.parse.parse_qsl(url.query))
            try:
                if path == "/":
                    with open(os.path.join(WEB, "index.html"), encoding="utf-8") as fh:
                        return self.send(200, fh.read().replace("{{TOKEN}}", app.token))
                if path in FILES:
                    with open(os.path.join(WEB, path[1:]), "rb") as fh:
                        return self.send(200, fh.read(), FILES[path])
                if path == "/ping":
                    return self.reply({"app": "search-silo"})
                m = re.fullmatch(r"/oauth/(google|bing)/callback", path)
                if m:
                    return self.callback(m.group(1), query)
                m = re.fullmatch(r"/report/([A-Za-z0-9.-]+)", path)
                if m:
                    html = app.report(m.group(1))
                    return self.send(200, html or "<p>No data yet.</p>", csp=REPORT_CSP)
                if path.startswith("/api/"):
                    if not self.trusted():
                        return None
                    if path == "/api/state":
                        return self.reply(app.state())
                    if path == "/api/properties":
                        return self.reply(app.properties())
                    m = re.fullmatch(r"/api/briefs/([A-Za-z0-9.-]+)(?:/([A-Za-z0-9._-]+))?", path)
                    if m and m.group(2):
                        return self.send(200, app.brief(m.group(1), m.group(2)), "application/json")
                    if m:
                        return self.reply(app.briefs(m.group(1)))
                self.send(404, "Not found", "text/plain")
            except UserError as exc:
                self.reply({"error": str(exc)}, 400)
            except Exception as exc:
                self.reply({"error": f"Something went wrong ({type(exc).__name__})."}, 500)

        def callback(self, family: str, query: dict[str, str]) -> None:
            try:
                kind = app.finish_sign_in(family, query)
                title, text, status = "Connected", f"{BY_ID[kind]['title']} is connected. You can close this window.", 200
            except (ValueError, ProviderError, NotConfigured) as exc:
                title, text, status = "Not connected", redact(str(exc)), 400
            self.send(status, CALLBACK.format(title=_esc(title), text=_esc(text)))

        def do_POST(self) -> None:
            if not self.local() or not self.trusted():
                return
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if size > MAX_BODY:
                    raise UserError("That is too large.")
                body = json.loads(self.rfile.read(size) or b"{}")
                if not isinstance(body, dict):
                    raise UserError("Unexpected request.")
                action = ACTIONS.get(self.path)
                if not action:
                    return self.reply({"error": "Not found"}, 404)
                self.reply(action(app, body) or {"ok": True})
            except (UserError, gcloud_bridge.GcloudError, NotConfigured, ProviderError, ValueError, RuntimeError) as exc:
                self.reply({"error": redact(str(exc))[:300]}, 400)
            except Exception as exc:
                self.reply({"error": f"Something went wrong ({type(exc).__name__})."}, 500)

    return Handler


def _conn(body: dict[str, Any]) -> str:
    if body.get("id") not in BY_ID:
        raise UserError("Unknown service.")
    return body["id"]


def _quit(app: App, body: dict[str, Any]) -> None:
    app.stop.set()
    threading.Timer(0.4, lambda: app.server.shutdown()).start()


ACTIONS: dict[str, Any] = {
    "/api/sign-in": lambda a, b: a.sign_in(_conn(b)),
    "/api/add-key": lambda a, b: a.add_keys(_conn(b)),
    "/api/disconnect": lambda a, b: a.disconnect(_conn(b)),
    "/api/generate-key": lambda a, b: a.generate_indexnow(),
    "/api/google-client": lambda a, b: a.google_client(b.get("text")),
    "/api/bing-client": lambda a, b: a.bing_client(),
    "/api/import-env": lambda a, b: {"saved": a.import_env()},
    "/api/cloud/sign-in": lambda a, b: a.cloud_check(True),
    "/api/cloud/check": lambda a, b: a.cloud_check(False),
    "/api/cloud/find": lambda a, b: a.cloud_find(str(b.get("project") or "")),
    "/api/cloud/import": lambda a, b: a.cloud_import([str(n) for n in b.get("names") or []]),
    "/api/test": lambda a, b: a.test_connections([_conn(b)] if b.get("id") else list(BY_ID), not b.get("id")),
    "/api/site": lambda a, b: a.save_site(b),
    "/api/site/delete": lambda a, b: a.delete_site(str(b.get("domain"))),
    "/api/estimate": lambda a, b: a.estimate(a.known_site(str(b.get("domain")))),
    "/api/run": lambda a, b: a.start_run([str(b["domain"])] if b.get("domain") else [s["domain"] for s in a.sites()]),
    "/api/run/stop": lambda a, b: a.stop.set(),
    "/api/schedule": lambda a, b: a.set_schedule(b.get("at"), b.get("every_minutes")),
    "/api/quit": _quit,
}


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"    # on Windows that flag would let two apps share the port


def _already_open(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=2) as resp:
            return json.loads(resp.read()).get("app") == "search-silo"
    except Exception:
        return False


def serve(app: App) -> None:
    app.server = _Server(("127.0.0.1", app.port), make_handler(app))
    app.server.serve_forever(poll_interval=0.3)
    app.server.server_close()


def main(argv: list[str] | None = None) -> int:
    _, args = envfile.startup(argv)
    if args == ["run"]:
        app = App()
        try:
            run = app.run_sites([s["domain"] for s in app.sites()])
        except UserError as exc:
            print(exc)
            return 2
        bad = [f"{s['domain']}: {t['name']}: {t['detail']}" for s in run["sites"] for t in s["steps"] if t["status"] == "error"]
        print("\n".join(bad) or "Finished without errors.")
        return 1 if bad else 0
    if args and args != ["--no-browser"]:
        print(__doc__)
        return 2
    url = f"http://127.0.0.1:{PORT}/"
    if _already_open(PORT):
        webbrowser.open(url)
        return 0
    app = App()
    try:
        app.server = _Server(("127.0.0.1", PORT), make_handler(app))
    except OSError:
        print(f"Port {PORT} is used by another program. Close it and start Search Silo again.")
        return 1
    print(f"Search Silo is open at {url}\nKeep this window open while you use it. Close it to stop the app.")
    if not args:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        app.server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    app.server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
