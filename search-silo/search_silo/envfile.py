"""Load KEY=VALUE environment files without ever printing or returning a value from them.

Rules:
- a variable already set in the environment (non-empty) is never overwritten;
- when several files define a name, the earlier file in the list wins;
- only names in `allow` are loaded (the CLI passes KNOWN_KEYS, so unrelated secrets in a
  shared .env never enter the process);
- missing or unreadable files are skipped silently;
- the report holds file paths and variable names only.

Standard library only, Python 3.10.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any

ENV_FILE_VAR = "SEARCH_SILO_ENV_FILE"
DEFAULT_PATHS = [".env"]

# Every environment variable name the package reads: the required_env lists, the
# self.env(...) calls and the os.getenv(...) calls under search_silo/, plus the loader's own
# variable. K_SERVICE and GCE_METADATA_HOST are platform signals that auth.py reads.
KNOWN_KEYS: set[str] = {
    # SERP and search providers
    "SERPER_API_KEY", "SERPAPI_KEY", "BRAVE_SEARCH_API_KEY", "BING_WEBMASTER_API_KEY",
    "GOOGLE_API_KEY", "INDEXNOW_KEY", "OPEN_PAGERANK_API_KEY",
    # AI answer engines
    "PERPLEXITY_API_KEY", "PERPLEXITY_MODEL", "OPENAI_API_KEY", "OPENAI_SEARCH_MODEL",
    "GEMINI_API_KEY", "GEMINI_SEARCH_MODEL",
    # search volume and backlinks
    "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD",
    "GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CUSTOMER_ID", "GOOGLE_ADS_LOGIN_CUSTOMER_ID",
    "GOOGLE_ADS_API_VERSION", "KEYWORDS_EVERYWHERE_API_KEY",
    # package settings
    "SEARCH_SILO_DB", "SEARCH_SILO_API_TOKEN", "SEARCH_SILO_BRIEFS_DIR", ENV_FILE_VAR,
    # cloud / Vertex AI / Frontier LLM / Langflow / Langfuse / OAuth
    "VERTEX_PROJECT", "VERTEX_LOCATION", "GCP_PROJECT", "GOOGLE_CLOUD_PROJECT",
    "STATELESS_LLM_PROXY_API_KEY", "STATELESS_LLM_PROXY_URL",
    "LANGFLOW_URL", "LANGFLOW_API_KEY", "DEFAULT_LANGFLOW_FLOW_ID",
    "LANGFUSE_HOST", "LANGFUSE_BASE_URL", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY",
    "SEO_LANGFUSE_HOST", "SEO_LANGFUSE_BASE_URL",
    "SEO_LANGFUSE_PUBLIC_KEY", "SEO_LANGFUSE_SECRET_KEY",
    "VAULT_ENCRYPTION_KEY", "SESSION_SECRET_KEY", "ALLOWED_GOOGLE_EMAILS",
    "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "MS_CLIENT_ID", "MS_CLIENT_SECRET",
    "BING_CLIENT_ID", "BING_CLIENT_SECRET", "OAUTH_BROKER_BASE_URL", "PUBLIC_BASE_URL",
    "GCS_BRIEF_BUCKET",
    # platform signals read by search_silo.auth
}

_LINE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
_INLINE_COMMENT = re.compile(r"\s#")


def _value(raw: str) -> str | None:
    """Value of one assignment; raw is everything after '='. A quoted value is taken up to its
    closing quote, and anything after that is ignored. An unquoted value loses an inline
    ' #comment', where the space may be the one right after '='. None when a quote is unclosed."""
    lead = raw.lstrip()
    if lead[:1] in ("'", '"'):
        end = lead.find(lead[0], 1)
        if end == -1:
            return None
        return lead[1:end]
    found = _INLINE_COMMENT.search(raw)
    if found:
        raw = raw[:found.start()]
    return raw.strip()


def parse(text: str) -> dict[str, str]:
    """Parse KEY=VALUE lines. Blank lines and lines starting with '#' are ignored, a leading
    'export ' is allowed, and lines whose key is not a plain identifier are skipped.
    When a key repeats, the last assignment wins."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _LINE.match(stripped)
        if match is None:
            continue
        value = _value(match.group(2))
        if value is None:
            continue
        out[match.group(1)] = value
    return out


def _read(path: str) -> dict[str, str] | None:
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return parse(fh.read())
    except (OSError, ValueError):   # missing, a directory, or not UTF-8: skipped
        return None


def _default_paths(environ: Any) -> list[str]:
    raw = environ.get(ENV_FILE_VAR, "") or ""
    parts = [p for p in raw.split(os.pathsep) if p.strip()]
    return parts or list(DEFAULT_PATHS)


def load(paths: list[str] | None = None, environ: Any = os.environ,
         allow: set[str] | None = None) -> dict[str, Any]:
    """Load the files into `environ` and report what happened, by name only.

    paths:   files to read in order; None means $SEARCH_SILO_ENV_FILE (os.pathsep separated)
             or ./.env when that is unset.
    environ: a mapping to update (os.environ by default; any dict works).
    allow:   if given, only these names are loaded.

    Returns {"files_read": [paths], "loaded": [names set now],
             "skipped_already_set": [names left alone]}. The two name lists never overlap."""
    if paths is None:
        paths = _default_paths(environ)
    files_read: list[str] = []
    loaded: list[str] = []
    skipped: list[str] = []
    decided: set[str] = set()          # names settled by an earlier file or by the environment
    for path in paths:
        values = _read(path)
        if values is None:
            continue
        files_read.append(path)
        for name, value in values.items():
            if allow is not None and name not in allow:
                continue
            if name in decided:
                continue
            decided.add(name)
            if environ.get(name):      # set and non-empty: the real environment wins
                skipped.append(name)
            else:
                environ[name] = value
                loaded.append(name)
    return {"files_read": files_read, "loaded": sorted(loaded), "skipped_already_set": sorted(skipped)}


def split_argv(argv: list[str]) -> tuple[list[str] | None, list[str]]:
    """Take every '--env-file PATH' and '--env-file=PATH' out of argv, wherever it appears.
    Returns (paths or None when none were given, the remaining arguments). A '--env-file' with no
    path after it stays in the remaining arguments, so argparse reports the mistake."""
    paths: list[str] = []
    rest: list[str] = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--env-file" and i + 1 < len(argv):
            paths.append(argv[i + 1])
            i += 2
            continue
        if tok.startswith("--env-file=") and len(tok) > len("--env-file="):
            paths.append(tok[len("--env-file="):])
        else:
            rest.append(tok)
        i += 1
    return (paths or None), rest


def startup(argv: list[str] | None = None, environ: Any = os.environ) -> tuple[dict[str, Any], list[str]]:
    """Entry-point helper: read --env-file options, load the files with KNOWN_KEYS, and return
    (report, remaining argv). Call it once, before anything else reads the environment."""
    args = sys.argv[1:] if argv is None else list(argv)
    paths, rest = split_argv(args)
    return load(paths, environ=environ, allow=KNOWN_KEYS), rest
