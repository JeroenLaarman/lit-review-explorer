"""Shared OpenAlex access for discover.py and enrich_openalex.py.

- Every successful response is cached in data/openalex_cache/, so repeated or interrupted runs don't
  spend the daily request budget twice. Delete the folder (or use refresh=True) to force fresh data.
- Optional API key: set the environment variable OPENALEX_API_KEY (free account at openalex.org)
  for a higher daily budget. The key is only read from the environment, never stored in the project.
- When the daily budget is used up, a BudgetExhausted error explains when it resets.
"""
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.openalex.org"
UA = {"User-Agent": "lit-review-explorer/0.1"}
CACHE = Path(__file__).resolve().parent.parent / "data" / "openalex_cache"


class BudgetExhausted(RuntimeError):
    pass


def get(path: str, refresh: bool = False, **params) -> dict:
    """GET an OpenAlex endpoint; returns {} on 404."""
    key = hashlib.sha1((path + "?" + urllib.parse.urlencode(sorted(params.items()))).encode()).hexdigest()
    cached = CACHE / f"{key}.json"
    if cached.exists() and not refresh:
        return json.loads(cached.read_text(encoding="utf-8"))

    if os.environ.get("OPENALEX_API_KEY"):
        params = {**params, "api_key": os.environ["OPENALEX_API_KEY"]}
    url = f"{API}/{path}?" + urllib.parse.urlencode(params)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                data = json.load(r)
            CACHE.mkdir(parents=True, exist_ok=True)
            cached.write_text(json.dumps(data), encoding="utf-8")
            return data
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}
            if e.code == 429:
                body = json.loads(e.read() or b"{}")
                if "budget" in str(body).lower():
                    hours = round(body.get("retryAfter", 0) / 3600, 1)
                    raise BudgetExhausted(
                        f"OpenAlex daily budget used up (resets in ~{hours} h, at midnight UTC). Cached results "
                        "are kept, so re-running later continues where this stopped. A free API key "
                        "(OPENALEX_API_KEY) raises the limit.") from None
            elif e.code < 500:
                raise
        except urllib.error.URLError:
            pass
        time.sleep(2 ** attempt)
    raise RuntimeError(f"OpenAlex request failed: {url.split('api_key=')[0]}")
