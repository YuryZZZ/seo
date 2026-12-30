"""Server access-log analysis: which search and AI crawlers actually visit a site, which
pages they fetch, and what status codes they get back.

robots.txt (see ai_visibility) says who is allowed; the access log shows who comes.
User agents are self-declared and can be spoofed, so verify important bots separately.
"""
from __future__ import annotations

import gzip
import json
import math
import re
import urllib.parse
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Iterable

from .ai_visibility import AI_BOTS

NOTE = "User agents can be spoofed; verify important bots by reverse DNS or published IP ranges."

_CLF_TIME = "%d/%b/%Y:%H:%M:%S %z"
_QUOTED = r'"((?:[^"\\]|\\.)*)"'
# Combined Log Format; Common Log Format is the same line without the referrer and user agent.
_ACCESS = re.compile(
    r"^(\S+) \S+ \S+ \[([^\]]+)\] " + _QUOTED + r" (\d{3}) (\d+|-)(?: " + _QUOTED + " " + _QUOTED + r")?\s*$"
)

# First key present (and non-empty) wins.
_JSON_KEYS = {
    "time": ("time", "timestamp", "@timestamp"),
    "method": ("method",),
    "path": ("path", "uri", "request_uri", "url"),
    "status": ("status", "status_code"),
    "bytes": ("bytes", "body_bytes_sent", "size"),
    "user_agent": ("user_agent", "http_user_agent", "ua"),
    "ip": ("remote_addr", "ip", "client_ip"),
}

# Longest tokens first, so a more specific token always wins over a shorter one it contains.
_BOTS_LONGEST_FIRST = sorted(AI_BOTS, key=lambda b: len(b[0]), reverse=True)
_ROLES = ("search", "user", "training")


def _to_int(value: Any, default: int | None = 0) -> int | None:
    if isinstance(value, bool):
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    try:
        result = int(value)
        if not math.isfinite(result):
            return default
        return result
    except (TypeError, ValueError, OverflowError):
        return default


def _parse_time(value: Any) -> datetime | None:
    if value is None or isinstance(value, bool) or value == "":
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().isdigit()):
        try:
            ts = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(ts):
            return None
        if ts > 1e11:  # epoch milliseconds
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    try:
        return datetime.strptime(text, _CLF_TIME)
    except ValueError:
        pass
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _clean_path(raw: str) -> str | None:
    """Absolute-form request targets (GET http://host/x HTTP/1.1) reduce to path and query.

    Returns None when the request target is malformed (e.g. invalid IPv6 URL).
    """
    if raw.lower().startswith(("http://", "https://")):
        try:
            p = urllib.parse.urlsplit(raw)
        except ValueError:
            return None
        return (p.path or "/") + (f"?{p.query}" if p.query else "")
    return raw


def _record(ip: str, time: datetime | None, method: str, path: str, status: int,
            size: int, user_agent: str) -> dict[str, Any]:
    return {"ip": ip, "time": time, "method": method, "path": path, "status": status,
            "bytes": size, "user_agent": user_agent}


def _parse_json(text: str) -> dict[str, Any] | None:
    try:
        obj = json.loads(text)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None

    def pick(field: str) -> Any:
        for key in _JSON_KEYS[field]:
            if obj.get(key) not in (None, ""):
                return obj[key]
        return None

    raw_path, status = pick("path"), _to_int(pick("status"), None)
    if raw_path is None or status is None:
        return None
    path = _clean_path(str(raw_path))
    if path is None:
        return None
    return _record(
        ip=str(pick("ip") or ""),
        time=_parse_time(pick("time")),
        method=str(pick("method") or "").upper(),
        path=path,
        status=status,
        size=_to_int(pick("bytes"), 0) or 0,
        user_agent=str(pick("user_agent") or ""),
    )


def _parse_access(text: str) -> dict[str, Any] | None:
    m = _ACCESS.match(text)
    if not m:
        return None
    request = m.group(3).split()
    if len(request) < 2:  # e.g. "-" for a request nginx could not read
        return None
    path = _clean_path(request[1])
    if path is None:
        return None
    return _record(
        ip=m.group(1),
        time=_parse_time(m.group(2)),
        method=request[0].upper(),
        path=path,
        status=int(m.group(4)),
        size=_to_int(m.group(5), 0) or 0,
        user_agent=m.group(7) or "",
    )


def parse_line(line: str) -> dict[str, Any] | None:
    """Parse one access-log line (Combined, Common or JSON lines). None if unparseable.

    Returns {"ip","time","method","path","status","bytes","user_agent"}; `time` is a
    timezone-aware datetime or None when the line carries no usable timestamp.
    """
    text = (line or "").strip()
    if not text:
        return None
    if text.startswith("{"):
        return _parse_json(text)
    return _parse_access(text)


def classify(user_agent: str) -> dict[str, str] | None:
    """Return {"bot","operator","role"} for a known AI or search crawler, else None."""
    ua = (user_agent or "").lower()
    if not ua:
        return None
    for token, operator, role in _BOTS_LONGEST_FIRST:
        if token.lower() in ua:
            return {"bot": token, "operator": operator, "role": role}
    return None


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def analyse(lines: Iterable[str]) -> dict[str, Any]:
    """Aggregate crawler activity over any iterable of log lines, streaming.

    Blank lines are skipped and not counted. Only counters, per-bot path counters and
    the error-path counter are kept in memory, never the lines themselves.
    """
    total = parsed = 0
    first: datetime | None = None
    last: datetime | None = None
    bots: dict[str, dict[str, Any]] = {}
    bot_paths: dict[str, Counter] = {}
    errors: Counter = Counter()

    for raw in lines:
        if not raw or not raw.strip():
            continue
        total += 1
        rec = parse_line(raw)
        if rec is None:
            continue
        parsed += 1
        t = rec["time"]
        if t is not None:
            first = t if first is None or t < first else first
            last = t if last is None or t > last else last

        hit = classify(rec["user_agent"])
        if hit is None:
            continue
        token = hit["bot"]
        st = bots.get(token)
        if st is None:
            st = bots[token] = {"operator": hit["operator"], "role": hit["role"], "hits": 0,
                                "status": {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0},
                                "last": None, "bytes": 0}
            bot_paths[token] = Counter()
        path = rec["path"].split("?", 1)[0] or "/"
        st["hits"] += 1
        bucket = f"{rec['status'] // 100}xx"
        if bucket in st["status"]:
            st["status"][bucket] += 1
        st["bytes"] += rec["bytes"]
        if t is not None and (st["last"] is None or t > st["last"]):
            st["last"] = t
        bot_paths[token][path] += 1
        if rec["status"] >= 400:
            errors[(path, rec["status"])] += 1

    by_role = {role: 0 for role in _ROLES}
    out_bots: dict[str, Any] = {}
    for token, st in sorted(bots.items(), key=lambda kv: -kv[1]["hits"]):
        by_role[st["role"]] = by_role.get(st["role"], 0) + st["hits"]
        top = sorted(bot_paths[token].items(), key=lambda kv: (-kv[1], kv[0]))[:10]
        out_bots[token] = {
            "operator": st["operator"],
            "role": st["role"],
            "hits": st["hits"],
            "status": st["status"],
            "unique_paths": len(bot_paths[token]),
            "top_paths": [{"path": p, "hits": n} for p, n in top],
            "last_seen": _iso(st["last"]),
            "bytes": st["bytes"],
        }

    error_pages = sorted(errors.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))[:20]
    return {
        "lines": total,
        "parsed": parsed,
        "unparsed": total - parsed,
        "period": {"first": _iso(first), "last": _iso(last)},
        "bots": out_bots,
        "by_role": by_role,
        "never_seen": [token for token, _, _ in AI_BOTS if token not in bots],
        "error_pages_for_bots": [{"path": p, "status": s, "hits": n} for (p, s), n in error_pages],
        "note": NOTE,
    }


def analyse_file(path: str) -> dict[str, Any]:
    """Analyse a plain-text or gzip-compressed (.gz) access log file."""
    opener = gzip.open if str(path).lower().endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
        return analyse(fh)
