"""Find, screen, rank and fetch candidate papers (search strategy in search.yaml).

Steps:
  python scripts/discover.py harvest            # OpenAlex queries -> data/candidates/pool.json
  python scripts/discover.py screen-export 300  # top-N pool items -> screening batches for the AI agent
  (the AI agent screens batches -> data/candidates/screening/<batch>.json)
  python scripts/discover.py rank               # relevant + influential -> data/candidates/core.json
  python scripts/discover.py fetch --top 10     # download PDFs of the top N into papers/ (OpenAlex, Semantic
                                                #   Scholar, CORE, Elsevier API, your library proxy; keys and
                                                #   proxy settings from the environment)
  python scripts/discover.py ingest             # match PDFs you dropped in papers/inbox/ and rename them
  python scripts/discover.py status             # overview of the core list
  python scripts/discover.py citers             # works citing the collection (forward citations, for the gap finder)
  python scripts/discover.py gaps --min 2       # works tied to >= 2 collection papers, not screened yet -> pool +
                                                #   screening batches (then screen, rank, fetch as usual)
"""
import argparse
import json
import math
import os
import re
import shutil
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

import yaml

import citations
from openalex_client import BudgetExhausted, get  # cached, budget-aware OpenAlex access

ROOT = Path(__file__).resolve().parent.parent
CAND = ROOT / "data" / "candidates"
SCREEN = CAND / "screening"
PAPERS = ROOT / "papers"
INBOX = PAPERS / "inbox"
UA = {"User-Agent": "lit-review-explorer/0.1"}
SELECT = ("id,doi,title,publication_year,authorships,cited_by_count,fwci,type,language,primary_location,"
          "best_oa_location,open_access,abstract_inverted_index,referenced_works")
STOP = {"a", "an", "the", "of", "for", "in", "on", "and", "to", "with", "towards", "toward", "using", "based", "from", "by"}


def sid(url):
    return (url or "").rsplit("/", 1)[-1]


def abstract(inv: dict | None) -> str:
    if not inv:
        return ""
    pos = sorted((i, w) for w, idxs in inv.items() for i in idxs)
    return " ".join(w for _, w in pos)


def slug_id(w: dict) -> str:
    """Readable paper id: <firstauthor>-<year>-<two or three title words>."""
    last = (w["authors"][0].split()[-1] if w["authors"] else "anon")
    words = [x for x in re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", w["title"].lower())
                                   .encode("ascii", "ignore").decode()) if x not in STOP][:3]
    s = f"{last}-{w['year']}-{'-'.join(words)}"
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def slim(w: dict, query: str) -> dict:
    src = ((w.get("primary_location") or {}).get("source") or {})
    oa = w.get("best_oa_location") or {}
    return {
        "openalex": sid(w["id"]),
        "doi": (w.get("doi") or "").replace("https://doi.org/", "").lower(),
        "title": w.get("title") or "",
        "year": w.get("publication_year"),
        "authors": [a["author"]["display_name"] for a in (w.get("authorships") or [])[:8] if a.get("author")],
        "venue": src.get("display_name") or "",
        "source_type": src.get("type") or "",
        "type": w.get("type"),
        "cited_by": w.get("cited_by_count") or 0,
        "fwci": w.get("fwci"),
        "is_oa": (w.get("open_access") or {}).get("is_oa", False),
        "oa_pdf": oa.get("pdf_url") or "",
        "oa_landing": oa.get("landing_page_url") or "",
        "abstract": abstract(w.get("abstract_inverted_index")),
        "refs": [sid(r) for r in w.get("referenced_works") or []],
        "queries": [query],
    }


def load(name, default=None):
    p = CAND / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save(name, data):
    CAND.mkdir(parents=True, exist_ok=True)
    (CAND / name).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def collection_dois() -> set:
    dois = set()
    for p in (ROOT / "data" / "labels").glob("*.json"):
        d = json.loads(p.read_text(encoding="utf-8")).get("metadata", {}).get("doi")
        if d:
            dois.add(re.sub(r"^https?://(dx\.)?doi\.org/", "", d.lower()))
    return dois


# ---------- harvest ----------
def cmd_harvest(args):
    cfg = yaml.safe_load((ROOT / "search.yaml").read_text(encoding="utf-8"))
    f = cfg["filters"]
    pool = {}
    for theme in cfg["themes"]:
        for q in theme["queries"]:
            flt = f'title_and_abstract.search:{q},language:{f["language"]},type:{"|".join(f["types"])}'
            got, cursor = 0, "*"
            while got < f["per_query"] and cursor:
                res = get("works", filter=flt, sort="cited_by_count:desc", per_page=min(200, f["per_query"]),
                          cursor=cursor, select=SELECT)
                for w in res["results"][:f["per_query"] - got]:
                    k = sid(w["id"])
                    if k not in pool and w.get("title"):
                        pool[k] = slim(w, q)
                        pool[k]["themes"] = []
                    elif k in pool:
                        pool[k]["queries"].append(q)
                    if k in pool and theme["id"] not in pool[k]["themes"]:
                        pool[k]["themes"].append(theme["id"])
                got += len(res["results"])
                cursor = res["meta"].get("next_cursor") if res["results"] else None
                time.sleep(0.2)
            print(f"  [{theme['id']}] {q}: {res['meta']['count']} matches, pool now {len(pool)}")

    # Seeds: papers the user already knows are relevant (by DOI or title), always part of the pool.
    seeds = cfg.get("seeds") or {}
    found = []
    for doi in seeds.get("dois", []):
        w = get(f"works/doi:{doi}", select=SELECT)
        found.append(w if w else None) if w else print(f"  seed not found: {doi}")
    for title in seeds.get("titles", []):
        try:
            res = get("works", search=title, per_page=5, select=SELECT).get("results", [])
        except BudgetExhausted:
            raise
        except RuntimeError:  # a flaky search for one seed should not abort the harvest
            res = []
        best = max(res, key=lambda w: SequenceMatcher(None, (w.get("title") or "").lower(), title.lower()).ratio(), default=None)
        if best and SequenceMatcher(None, (best.get("title") or "").lower(), title.lower()).ratio() > 0.8:
            found.append(best)
        else:
            print(f"  seed not found: {title[:70]}")
    for w in filter(None, found):
        k = sid(w["id"])
        if k not in pool:
            pool[k] = {**slim(w, "seed"), "themes": []}
        pool[k]["seed"] = True
    seed_ids = [k for k, w in pool.items() if w.get("seed")]
    print(f"  seeds: {len(seed_ids)} found")

    # Backward snowballing: works cited by several seeds.
    cocited = {}
    for k in seed_ids:
        for r in pool[k]["refs"]:
            cocited[r] = cocited.get(r, 0) + 1
    extra = [r for r, n in cocited.items() if n >= f.get("seed_cocitation", 2) and r not in pool]
    for i in range(0, len(extra), 50):
        for w in get("works", filter="openalex:" + "|".join(extra[i:i + 50]), per_page=50, select=SELECT)["results"]:
            if w.get("title"):
                pool[sid(w["id"])] = {**slim(w, f"cited by {cocited[sid(w['id'])]} seeds"), "themes": [], "cocited": True}
    print(f"  works cited by >= {f.get('seed_cocitation', 2)} seeds: {len(extra)} added, pool now {len(pool)}")

    # Influence within the field: how often a work is cited by the other works in the pool.
    local = {}
    for w in pool.values():
        for r in w["refs"]:
            if r in pool:
                local[r] = local.get(r, 0) + 1
    this_year = date.today().year
    for k, w in pool.items():
        w["local_citations"] = local.get(k, 0)
        w["citations_per_year"] = round(w["cited_by"] / max(1, this_year - (w["year"] or this_year) + 0.5), 2)
    save("pool.json", {"harvested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       "search_version": cfg["version"], "themes": cfg["themes"], "works": pool})
    print(f"pool: {len(pool)} works -> data/candidates/pool.json")


def prelim(w):
    return w["local_citations"] * 3 + math.log1p(w["citations_per_year"]) * 4 + len(w["queries"])


# ---------- screening export ----------
def cmd_screen_export(args):
    pool = load("pool.json")["works"]
    have = collection_dois()
    screened = set()
    for p in SCREEN.glob("*.json"):
        screened |= set(json.loads(p.read_text(encoding="utf-8")))
    ranked = [w for w in sorted(pool.values(), key=prelim, reverse=True)
              if w["openalex"] not in screened and w["doi"] not in have]
    if args.per_theme:  # seeds + the top unscreened works of every theme, so small themes get screened too
        todo = [w for w in ranked if w.get("seed") or w.get("cocited")]
        seen = {w["openalex"] for w in todo}
        for theme in yaml.safe_load((ROOT / "search.yaml").read_text(encoding="utf-8"))["themes"]:
            for w in [w for w in ranked if theme["id"] in w.get("themes", [])][:args.per_theme]:
                if w["openalex"] not in seen:
                    seen.add(w["openalex"])
                    todo.append(w)
    else:
        todo = ranked[:args.n]
    write_batches(todo, args.batch)


def write_batches(todo: list, size: int, note=lambda w: ""):
    SCREEN.mkdir(parents=True, exist_ok=True)
    themes = yaml.safe_load((ROOT / "search.yaml").read_text(encoding="utf-8"))["themes"]
    n_batches = 0
    for i in range(0, len(todo), size):
        n_batches += 1
        name = f"batch-{len(list(SCREEN.glob('batch-*.txt'))) + 1:02d}"
        lines = [f"# screening {name}: {len(todo[i:i + size])} works",
                 "# themes: " + "; ".join(f"{t['id']} = {t['name']}" for t in themes), ""]
        for w in todo[i:i + size]:
            ab = " ".join(w["abstract"].split()[:180]) or "(no abstract available)"
            tag = " [known relevant paper]" if w.get("seed") else ""
            lines += [f"[{w['openalex']}] {w['title']} ({w['year']}) | {w['venue'] or '?'} ({w['source_type'] or '?'}){tag}{note(w)}", ab, ""]
        (SCREEN / f"{name}.txt").write_text("\n".join(lines), encoding="utf-8")
        print(f"  wrote data/candidates/screening/{name}.txt")
    print(f"{len(todo)} works in {n_batches} batches")


# ---------- rank ----------
def pct_rank(values: dict) -> dict:
    """Percentile rank (0..1) of each key's value; None counts as lowest."""
    items = sorted(values.items(), key=lambda kv: (kv[1] is not None, kv[1] or 0))
    n = max(1, len(items) - 1)
    return {k: i / n for i, (k, _) in enumerate(items)}


def cmd_rank(args):
    search = yaml.safe_load((ROOT / "search.yaml").read_text(encoding="utf-8"))
    cfg, theme_order = search["ranking"], [t["id"] for t in search["themes"]]
    pool = load("pool.json")["works"]
    verdicts = {}
    for p in sorted(SCREEN.glob("*.json")):
        verdicts.update(json.loads(p.read_text(encoding="utf-8")))
    rel = {k: pool[k] for k, v in verdicts.items() if k in pool and v.get("score", 0) >= cfg["min_relevance"]}
    # Recompute local citations inside the relevant set: influence among the papers on the topic.
    local = {k: 0 for k in rel}
    for w in rel.values():
        for r in w["refs"]:
            if r in local:
                local[r] += 1
    W = cfg["weights"]
    pl, pc, pf = pct_rank(local), pct_rank({k: w["citations_per_year"] for k, w in rel.items()}), \
        pct_rank({k: w["fwci"] for k, w in rel.items()})
    scored = []
    for k, w in rel.items():
        s = W["local_citations"] * pl[k] + W["citations_per_year"] * pc[k] + W["fwci"] * pf[k]
        s *= 1.0 if verdicts[k]["score"] >= 3 else 0.9
        s += cfg.get("seed_bonus", 0) if w.get("seed") else 0  # named by the user
        scored.append((s, k))
    scored.sort(reverse=True)
    cut = [s for s, _ in scored]
    conf_min = cut[int(len(cut) * (1 - cfg["conference_min_percentile"]))] if cut else 1
    # Core list: journal (or top conference) articles only; books and e-book platforms stay background.
    # OpenAlex types many proceedings papers "conference-paper", often without a source type.
    def is_conf(w):
        return w["source_type"] == "conference" or w["type"] == "conference-paper"
    eligible = [(s, k) for s, k in scored
                if (rel[k]["type"] in ("article", "review") and rel[k]["source_type"] in ("journal", "conference")
                    or rel[k]["type"] == "conference-paper")
                and (not is_conf(rel[k]) or s >= conf_min)]

    # Theme quotas: primary theme = the most specific theme the paper was found under.
    def theme_of(k):  # the screener's theme if given, else the first theme the paper was found under
        if verdicts[k].get("theme") in theme_order:
            return verdicts[k]["theme"]
        return next((t for t in theme_order if t in rel[k].get("themes", [])), theme_order[-1])
    chosen, per_theme = [], {t: 0 for t in theme_order}
    for t in theme_order:  # pass 1: guarantee a minimum per theme
        for s, k in [x for x in eligible if theme_of(x[1]) == t][:cfg["min_per_theme"]]:
            chosen.append((s, k)); per_theme[t] += 1
    for s, k in eligible:  # pass 2: fill by influence, capped per theme
        if len(chosen) >= cfg["core_size"]:
            break
        if (s, k) not in chosen and per_theme[theme_of(k)] < cfg["max_per_theme"]:
            chosen.append((s, k)); per_theme[theme_of(k)] += 1
    chosen.sort(reverse=True)

    have, prev = collection_dois(), {c["openalex"]: c for c in load("core.json", {}).get("papers", [])}
    core = []
    for s, k in chosen:
        w = rel[k]
        old = prev.get(k, {})
        core.append({
            "rank": len(core) + 1, "openalex": k, "id": old.get("id") or slug_id(w), "doi": w["doi"],
            "theme": theme_of(k), "seed": bool(w.get("seed")),
            "title": w["title"], "year": w["year"], "authors": w["authors"][:4], "venue": w["venue"],
            "source_type": w["source_type"], "cited_by": w["cited_by"], "citations_per_year": w["citations_per_year"],
            "fwci": w["fwci"], "local_citations": local[k], "influence": round(s, 3),
            "relevance": verdicts[k]["score"], "reason": verdicts[k].get("reason", ""),
            "oa_pdf": w["oa_pdf"], "oa_landing": w["oa_landing"], "is_oa": w["is_oa"],
            "status": "in collection" if w["doi"] in have else old.get("status", "candidate"),
        })
    save("core.json", {"ranked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       "screened": len(verdicts), "relevant": len(rel),
                       "themes": {t["id"]: t["name"] for t in search["themes"]}, "papers": core})
    print(f"screened {len(verdicts)}, relevant {len(rel)}; core list of {len(core)} -> data/candidates/core.json")
    print("per theme:", ", ".join(f"{t} {n}" for t, n in per_theme.items()))
    cmd_status(args)


# ---------- fetch PDFs ----------
# Sources, tried in order per paper: OpenAlex locations, Semantic Scholar, CORE (repository copies),
# Elsevier full-text API (institutional access), your university's library proxy. API keys are only read from the environment:
# S2_API_KEY (optional, max 1 request/s), CORE_API_KEY (free, core.ac.uk/services/api), ELSEVIER_API_KEY (dev.elsevier.com, needs full-text/TDM access).
# Library proxy (EZproxy style), for papers your university subscribes to. Log in to the proxy in your browser, then set
# LIBPROXY_URL (its login prefix, e.g. https://login.ezproxy.uni.edu/login?url=, or a template with {doi} or {url}) and
# LIBPROXY_COOKIE (the proxy's session cookie from the browser's dev tools, e.g. ezproxy=AbC123). The cookie is only sent
# to hosts under the proxy's domain (default: the proxy host minus its first label; override with LIBPROXY_DOMAIN).
# Requests through the proxy are spaced LIBPROXY_DELAY seconds apart (default 10): publishers can suspend a whole
# university's access when they see bulk downloading.
CITATION_PDF = re.compile(r'<meta[^>]+name=["\']citation_pdf_url["\'][^>]+content=["\']([^"\']+)', re.I)


LOGIN_FORM = re.compile(rb'<input[^>]+type=["\']?password', re.I)


def http_get(url: str, headers: dict | None = None, tries: int = 3, opener=None) -> bytes:
    """GET with a short retry on dropped connections, 429 and 5xx (other HTTP errors are final)."""
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={**UA, **(headers or {})})
            with (opener.open if opener else urllib.request.urlopen)(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500 or i == tries - 1:
                raise
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            if i == tries - 1:
                raise
        time.sleep(3 * (i + 1))


def download_pdf(url: str, dest: Path, headers: dict | None = None, min_pages: int = 1, opener=None) -> str:
    try:
        data = http_get(url, {"Accept": "application/pdf, text/html;q=0.5", **(headers or {})}, opener=opener)
        if not data.startswith(b"%PDF"):
            # Repository and open-access landing pages name their PDF in a citation_pdf_url meta tag.
            m = CITATION_PDF.search(data[:300_000].decode("utf-8", "ignore"))
            if not m:
                return "login page (not signed in)" if LOGIN_FORM.search(data) else "not a PDF (landing page or bot check)"
            data = http_get(urllib.parse.urljoin(url, m.group(1).replace("&amp;", "&")), {"Accept": "application/pdf"},
                            opener=opener)
    except Exception as e:  # noqa: BLE001 - report any network failure per paper
        return f"failed ({type(e).__name__}{' ' + str(e.code) if isinstance(e, urllib.error.HTTPError) else ''})"
    if not data.startswith(b"%PDF"):
        return "not a PDF (landing page or bot check)"
    if min_pages > 1:
        import pymupdf
        if pymupdf.open(stream=data, filetype="pdf").page_count < min_pages:
            return "first page only (no full-text entitlement)"
    dest.write_bytes(data)
    return f"ok ({len(data) // 1024} KB)"


def s2_pdf_urls(papers: list) -> dict:
    """{doi: open-access url} from one Semantic Scholar batch request (up to 500 DOIs)."""
    dois = [c["doi"] for c in papers if c["doi"]]
    key = {"x-api-key": os.environ["S2_API_KEY"]} if os.environ.get("S2_API_KEY") else {}
    out = {}
    for i in range(0, len(dois), 500):
        if i:
            time.sleep(1.1)  # the S2 key allows at most 1 request per second
        chunk = dois[i:i + 500]
        try:
            req = urllib.request.Request(
                "https://api.semanticscholar.org/graph/v1/paper/batch?fields=openAccessPdf",
                data=json.dumps({"ids": [f"DOI:{d}" for d in chunk]}).encode(),
                headers={**UA, **key, "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                res = json.load(r)
        except Exception as e:  # noqa: BLE001 - Semantic Scholar is optional
            print(f"  (Semantic Scholar unavailable: {type(e).__name__})")
            return out
        out.update({d: ((x or {}).get("openAccessPdf") or {}).get("url") or "" for d, x in zip(chunk, res)})
    return {d: u for d, u in out.items() if u}


def core_pdf_urls(doi: str) -> list:
    headers = {"Authorization": f"Bearer {os.environ['CORE_API_KEY']}"} if os.environ.get("CORE_API_KEY") else {}
    url = "https://api.core.ac.uk/v3/search/works/?" + urllib.parse.urlencode({"q": f'doi:"{doi}"', "limit": 5})
    try:
        res = json.loads(http_get(url, headers))
    except Exception:  # noqa: BLE001 - CORE is optional (and rate-limited without a key)
        return []
    return [w["downloadUrl"] for w in res.get("results", []) if w.get("downloadUrl")]


class _ProxyCookie(urllib.request.BaseHandler):
    """Adds the proxy session cookie to requests for hosts under the proxy's domain (not to redirects elsewhere)."""
    handler_order = 600  # after HTTPCookieProcessor, so it joins the cookies the proxied sites set

    def __init__(self, domain: str, cookie: str):
        self.domain, self.cookie = domain, cookie

    def http_request(self, req):
        host = (urllib.parse.urlsplit(req.full_url).hostname or "").lower()
        if host == self.domain or host.endswith("." + self.domain):
            req.add_unredirected_header("Cookie", "; ".join(filter(None, [req.get_header("Cookie"), self.cookie])))
        return req

    https_request = http_request


def library_proxy() -> dict | None:
    """{url(doi), opener, domain, delay} for the library proxy, or None when LIBPROXY_URL/LIBPROXY_COOKIE are unset."""
    base, cookie = os.environ.get("LIBPROXY_URL", "").strip(), os.environ.get("LIBPROXY_COOKIE", "").strip()
    if not (base and cookie):
        return None
    host = (urllib.parse.urlsplit(base).hostname or "").lower()
    parent = host.split(".", 1)[-1]
    domain = (os.environ.get("LIBPROXY_DOMAIN") or (parent if "." in parent else host)).lower().lstrip(".")
    import http.cookiejar
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
                                         _ProxyCookie(domain, cookie))

    def url(doi: str) -> str:
        if "{doi}" in base:
            return base.replace("{doi}", doi)
        target = f"https://doi.org/{doi}"
        return base.replace("{url}", urllib.parse.quote(target, safe="")) if "{url}" in base else base + target

    return {"url": url, "opener": opener, "domain": domain,
            "delay": float(os.environ.get("LIBPROXY_DELAY", 10)), "last": 0.0}


def cmd_fetch(args):
    core = load("core.json")
    PAPERS.mkdir(exist_ok=True)
    wanted = set(args.ranks) if args.ranks else set(range(1, args.top + 1))
    todo = []
    for c in [c for c in core["papers"] if c["rank"] in wanted]:
        if args.ranks:
            c["pilot"] = True
        if c["status"] == "in collection" or (PAPERS / f"{c['id']}.pdf").exists():
            c["status"] = "in collection" if c["status"] == "in collection" else "pdf ready"
        else:
            todo.append(c)
    s2 = s2_pdf_urls(todo) if todo else {}
    els_key = os.environ.get("ELSEVIER_API_KEY")
    proxy = library_proxy() if todo else None
    if proxy:
        print(f"  library proxy on: {proxy['url']('<doi>')} (cookie sent to *.{proxy['domain']})")
    for c in todo:
        dest = PAPERS / f"{c['id']}.pdf"

        def candidates():  # lazily, so later sources are only queried when earlier ones fail
            locs = get(f"works/{c['openalex']}", select="locations").get("locations", [])
            for u in [c["oa_pdf"]] + [l.get("pdf_url") for l in locs]:
                yield "openalex", u, {}, 1
            for l in locs:  # open-access landing pages without a direct PDF link
                if l.get("is_oa"):
                    yield "openalex", l.get("landing_page_url"), {}, 1
            yield "semantic scholar", s2.get(c["doi"]), {}, 1
            if c["doi"]:
                for u in core_pdf_urls(c["doi"]):
                    yield "core", u, {}, 1
            if els_key and c["doi"].startswith("10.1016/"):  # without entitlement Elsevier returns page 1 only
                yield ("elsevier", f"https://api.elsevier.com/content/article/doi/{c['doi']}",
                       {"X-ELS-APIKey": els_key}, 2)
            if proxy and c["doi"]:  # publishers may serve a first-page preview when the university is not entitled
                yield "library proxy", proxy["url"](c["doi"]), {}, 2

        result, source, tried = "no PDF found", "", set()
        for source, url, headers, min_pages in candidates():
            if not url or url in tried:
                continue
            tried.add(url)
            if source == "library proxy":
                time.sleep(max(0.0, proxy["last"] + proxy["delay"] - time.time()))
                result = download_pdf(url, dest, headers, min_pages, proxy["opener"])
                proxy["last"] = time.time()
                if result.startswith("login page"):
                    print("  ! the library proxy asks for a login (LIBPROXY_COOKIE expired or wrong);"
                          " proxy skipped for the rest of this run")
                    proxy = None
            else:
                result = download_pdf(url, dest, headers, min_pages)
            if result.startswith("ok"):
                break
            time.sleep(0.5)
        ok = result.startswith("ok")
        c["status"] = "pdf ready" if ok else "manual download"
        c["fetch_note"] = f"{result} via {source}" if ok else result
        print(f"  #{c['rank']:>2} {c['id']}: {c['fetch_note']}")
    save("core.json", core)
    cmd_status(args)


# ---------- ingest manually downloaded PDFs ----------
def cmd_ingest(args):
    import pymupdf
    core = load("core.json")
    INBOX.mkdir(parents=True, exist_ok=True)
    pending = [c for c in core["papers"] if c["status"] not in ("in collection", "pdf ready")]
    for pdf in sorted(INBOX.glob("*.pdf")):
        doc = pymupdf.open(pdf)
        text = " ".join(doc[i].get_text() for i in range(min(2, doc.page_count)))
        low = re.sub(r"\s+", " ", text.lower())
        def bare_doi(c):
            return re.sub(r"^https?://(dx\.)?doi\.org/", "", (c["doi"] or "").lower())
        match = next((c for c in pending if bare_doi(c) and bare_doi(c) in low), None)
        if not match:  # fall back to the title on the first pages
            def overlap(c):  # autojunk off: it would junk spaces and common letters in a long text
                t = re.sub(r"\s+", " ", c["title"].lower())
                return SequenceMatcher(None, t, low[:3000], autojunk=False).find_longest_match(
                    0, len(t), 0, min(len(low), 3000)).size, len(t)
            match = max(pending, key=lambda c: overlap(c)[0] / max(1, overlap(c)[1]), default=None)
            size = overlap(match)[0] if match else 0
            if not match or size < 0.8 * len(match["title"]):
                print(f"  ? {pdf.name}: no match in the core list (left in inbox)")
                continue
        doc.close()
        dest = PAPERS / f"{match['id']}.pdf"
        shutil.move(str(pdf), dest)
        match["status"] = "pdf ready"
        pending.remove(match)
        print(f"  #{match['rank']:>2} {pdf.name} -> papers/{dest.name}")
    save("core.json", core)
    cmd_status(args)


# ---------- gap finder ----------
# Forward citations: works that cite papers of the collection. Together with the reference lists of the collection
# (backward) they show the works most tied to it that are not in it yet (scripts/citations.py, References & gaps tab).
def cmd_citers(args):
    coll, _, _ = citations.load_collection()
    ids = {p["openalex"]: pid for pid, p in coll.papers.items() if p.get("openalex")}
    keys, works, seen = sorted(ids), {}, set()
    for i in range(0, len(keys), 50):  # OpenAlex allows up to 100 OR-ed values in a filter
        chunk, cursor = keys[i:i + 50], "*"
        while cursor:
            res = get("works", refresh=args.refresh, filter="cites:" + "|".join(chunk), per_page=200,
                      cursor=cursor, select=SELECT)
            for w in res.get("results", []):
                k = sid(w["id"])
                seen.add(k)
                if k in ids or coll.match(k, w.get("doi"), w.get("title")) or not w.get("title"):
                    continue
                cited = {ids[r] for r in map(sid, w.get("referenced_works") or []) if r in ids}
                works.setdefault(k, {**slim(w, "citer"), "cites": set()})["cites"] |= cited
            cursor = res.get("meta", {}).get("next_cursor") if res.get("results") else None
            time.sleep(0.2)
        print(f"  papers {i + 1}-{i + len(chunk)}: {len(seen)} citing works so far")
    this_year = date.today().year
    keep = {}
    for k, w in works.items():
        if len(w["cites"]) >= args.min:
            w["cites"] = sorted(w["cites"])
            w["citations_per_year"] = round(w["cited_by"] / max(1, this_year - (w["year"] or this_year) + 0.5), 2)
            keep[k] = w
    save("citers.json", {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "min": args.min,
                         "citing_works": len(seen), "works": dict(sorted(keep.items(), key=lambda kv: -len(kv[1]["cites"])))})
    print(f"{len(seen)} works cite the collection; {len(keep)} cite >= {args.min} of its papers -> data/candidates/citers.json")


def cmd_gaps(args):
    coll, oa_by, _ = citations.load_collection()
    works, _ = citations.outside_works(coll, oa_by)
    todo = citations.gaps(works, args.min)
    todo = todo[:args.top] if args.top else todo
    print(f"{len(todo)} works tied to >= {args.min} collection papers, not in it and not screened yet")
    for w in todo:
        print(f"  {w['gap']:.0f}  cited by {len(w['cited_in'])}, cites {len(w['cites'])}  [{w['openalex']}] "
              f"{(w.get('title') or '')[:70]} ({w.get('year')})")
    if args.dry_run or not todo:
        return
    pool_data = load("pool.json") or {"works": {}}
    pool, citers = pool_data["works"], (load("citers.json") or {}).get("works", {})
    missing = [w["openalex"] for w in todo if w["openalex"] not in pool and w["openalex"] not in citers]
    fetched = {}
    for i in range(0, len(missing), 50):
        for w in get("works", filter="openalex:" + "|".join(missing[i:i + 50]), per_page=50, select=SELECT)["results"]:
            fetched[sid(w["id"])] = slim(w, "gap")
    this_year, batch, added = date.today().year, [], 0
    for w in todo:
        k = w["openalex"]
        if k not in pool:
            base = fetched.get(k) or ({kk: v for kk, v in citers[k].items() if kk != "cites"} if k in citers else None)
            if not base:
                print(f"  not found in OpenAlex: {k}")
                continue
            base.update(themes=[], local_citations=0, queries=[],
                        citations_per_year=round(base["cited_by"] / max(1, this_year - (base["year"] or this_year) + 0.5), 2))
            pool[k], added = base, added + 1
        pool[k]["gap"] = {"cited_by": len(w["cited_in"]), "cites": len(w["cites"])}
        q = f"gap: cited by {len(w['cited_in'])}, cites {len(w['cites'])} collection papers"
        pool[k]["queries"] = [x for x in pool[k]["queries"] if not x.startswith("gap")] + [q]
        batch.append(pool[k])
    save("pool.json", pool_data)
    print(f"added {added} works to data/candidates/pool.json")
    write_batches(batch, args.batch, note=lambda w: f" [gap: cited by {w['gap']['cited_by']}, cites {w['gap']['cites']} of the collection's papers]")
    print("next: screen the new batches into data/candidates/screening/<batch>.json, then run rank")


def cmd_status(args):
    core = load("core.json")
    if not core:
        print("no core list yet")
        return
    # A candidate is "in collection" once it is labeled: by its id, or by DOI.
    have, changed = collection_dois(), False
    for c in core["papers"]:
        doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", (c["doi"] or "").lower())
        if c["status"] != "in collection" and ((ROOT / "data" / "labels" / f"{c['id']}.json").exists()
                                               or (doi and doi in have)):
            c["status"], changed = "in collection", True
    if changed:
        save("core.json", core)
    counts = {}
    for c in core["papers"]:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    print("core list status:", ", ".join(f"{v} {k}" for k, v in counts.items()))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("harvest")
    s = sub.add_parser("screen-export")
    s.add_argument("n", type=int, nargs="?", default=300)
    s.add_argument("--batch", type=int, default=60)
    s.add_argument("--per-theme", type=int, default=0, help="instead of the global top N: top N per theme")
    sub.add_parser("rank")
    f = sub.add_parser("fetch")
    f.add_argument("--top", type=int, default=10)
    f.add_argument("--ranks", type=int, nargs="+", help="fetch these ranks instead of the top N (marks them as pilot)")
    sub.add_parser("ingest")
    sub.add_parser("status")
    c = sub.add_parser("citers", help="works citing the collection -> data/candidates/citers.json")
    c.add_argument("--min", type=int, default=2, help="keep works citing at least this many collection papers")
    c.add_argument("--refresh", action="store_true", help="ignore the OpenAlex cache (new citations since last run)")
    g = sub.add_parser("gaps", help="unscreened works tied to the collection -> pool + screening batches")
    g.add_argument("--min", type=int, default=2, help="minimum links: collection papers citing it + cited by it")
    g.add_argument("--top", type=int, default=0, help="only the N strongest gaps")
    g.add_argument("--batch", type=int, default=60)
    g.add_argument("--dry-run", action="store_true", help="only list them")
    args = ap.parse_args()
    {"harvest": cmd_harvest, "screen-export": cmd_screen_export, "rank": cmd_rank, "fetch": cmd_fetch,
     "ingest": cmd_ingest, "status": cmd_status, "citers": cmd_citers, "gaps": cmd_gaps}[args.cmd](args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except BudgetExhausted as e:
        sys.exit(f"stopped: {e}")
