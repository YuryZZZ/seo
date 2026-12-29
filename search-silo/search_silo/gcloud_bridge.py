"""Reuse the Google Cloud sign-in and the keys already stored in Secret Manager.

`gcloud auth login` opens the browser itself. Only secrets whose names match a key this app
uses are ever read. Read-only: nothing in the cloud project is created or changed."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys

ALIASES: dict[str, list[str]] = {
    "GOOGLE_API_KEY": ["seo_silo_google_api_key", "google_api_key", "google_search_api_key"],
    "GEMINI_API_KEY": ["seo_silo_google_api_key", "gemini_api_key"],
    "OPENAI_API_KEY": ["openai_api_key"],
    "PERPLEXITY_API_KEY": ["perplexity_api_key"],
    "BRAVE_SEARCH_API_KEY": ["brave_search_api_key", "brave_api_key"],
    "SERPER_API_KEY": ["serper_api_key"],
    "SERPAPI_KEY": ["serpapi_key", "serpapi_api_key"],
    "BING_WEBMASTER_API_KEY": ["bing_webmaster_api_key"],
    "OPEN_PAGERANK_API_KEY": ["open_pagerank_api_key", "openpagerank_api_key"],
    "DATAFORSEO_LOGIN": ["dataforseo_login"],
    "DATAFORSEO_PASSWORD": ["dataforseo_password"],
    "GOOGLE_ADS_DEVELOPER_TOKEN": ["google_ads_developer_token"],
    "GOOGLE_ADS_CUSTOMER_ID": ["google_ads_customer_id"],
    "GOOGLE_ADS_LOGIN_CUSTOMER_ID": ["google_ads_login_customer_id"],
}
_PROJECT = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
_NO_WINDOW = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


class GcloudError(RuntimeError):
    pass


def available() -> bool:
    return bool(shutil.which("gcloud"))


def _run(args: list[str], timeout: float = 60) -> str:
    exe = shutil.which("gcloud")
    if not exe:
        raise GcloudError("Google Cloud CLI is not installed on this computer.")
    try:
        res = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout,
                             stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", **_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise GcloudError("Google Cloud did not answer in time.") from None
    if res.returncode:
        err = res.stderr or ""
        if re.search(r"reauth|auth login|credentials|invalid_grant", err, re.I):
            raise GcloudError("The Google Cloud sign-in has expired. Sign in again.")
        if re.search(r"PERMISSION_DENIED|does not have", err, re.I):
            raise GcloudError("This Google account may not read secrets in that project.")
        lines = [ln for ln in err.splitlines() if ln.strip()]
        raise GcloudError((lines[-1] if lines else "gcloud failed")[:200])
    return res.stdout


def account() -> str:
    return _run(["auth", "list", "--filter=status:ACTIVE", "--format=value(account)"]).strip()


def default_project() -> str:
    value = _run(["config", "get-value", "project", "--quiet"]).strip()
    return "" if value == "(unset)" else value


def login() -> None:
    _run(["auth", "login", "--brief"], timeout=600)


def check_project(project: str) -> str:
    project = (project or "").strip()
    if not _PROJECT.match(project):
        raise GcloudError("That is not a valid Google Cloud project ID.")
    return project


def match(names: list[str]) -> dict[str, str]:
    """{our key name: secret name} for the secrets we recognise. First spelling listed wins."""
    by_norm: dict[str, str] = {}
    for name in names:
        by_norm.setdefault(name.strip().lower().replace("-", "_"), name.strip())
    out: dict[str, str] = {}
    for key, spellings in ALIASES.items():
        for s in spellings:
            if s in by_norm:
                out[key] = by_norm[s]
                break
    return out


def find(project: str) -> dict[str, str]:
    project = check_project(project)
    return match(_run(["secrets", "list", f"--project={project}", "--format=value(name.basename())"]).split())


def read(project: str, secret: str) -> str:
    project = check_project(project)
    return _run(["secrets", "versions", "access", "latest", f"--secret={secret}", f"--project={project}"]).strip()
