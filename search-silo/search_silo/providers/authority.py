"""Domain authority signal. Open PageRank is a free third-party score built from
Common Crawl link data. It is a rough proxy, not Google's view of a site."""
from __future__ import annotations

import re
import urllib.parse
from typing import Any

from ..http import request_json
from .base import Provider

# A plausible host name: dot-separated labels of letters, digits and hyphens, at least one dot.
_HOST = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                   r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")


def _plausible_host(domain: str) -> bool:
    return bool(_HOST.match(domain))


class OpenPageRank(Provider):
    name = "open_pagerank"
    kind = "authority"
    required_env = ["OPEN_PAGERANK_API_KEY"]
    capabilities = ["domain_rank"]
    notes = "Free third-party proxy for link authority. For real backlink data add a paid source later."

    def ranks(self, domains: list[str]) -> list[dict[str, Any]]:
        """Ranks for plausible host names. Entries that are not host names are skipped and never
        sent; each sent name is percent-encoded."""
        self.require()
        out: list[dict[str, Any]] = []
        valid = [d for d in domains if _plausible_host(d)]
        for i in range(0, len(valid), 100):
            chunk = valid[i:i + 100]
            query = "&".join(f"domains%5B%5D={urllib.parse.quote(d, safe='')}" for d in chunk)
            data = request_json(self.name, "GET", f"https://openpagerank.com/api/v1.0/getPageRank?{query}",
                                headers={"API-OPR": self.env("OPEN_PAGERANK_API_KEY")})
            for r in data.get("response", []):
                if r.get("status_code") == 200:
                    out.append({"domain": r.get("domain"), "page_rank_decimal": r.get("page_rank_decimal"),
                                "global_rank": r.get("rank")})
        return out
