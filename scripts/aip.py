"""Journal AIP scores (aggregate impact percentile) from a JCR-based xlsx, matched to the papers' journals.

Set `aip.file` in project.yaml to the xlsx. Its "overview" sheet has one row per journal: ISSN, full
journal title and an AIP column per year (a header row with "AIP" above the year columns). A paper gets
the AIP of the latest year that has a value. The sheet of the latest year (named after the year, with
issn/eissn columns) maps electronic ISSNs to the print ISSN of the overview.

The xlsx is large (~20 MB of XML), so it is read with a streaming parser and the result is cached in
data/aip.json; the cache is rebuilt only when the xlsx changes.

Journals are matched on the OpenAlex ISSN-L, then all OpenAlex ISSNs of the journal, then the normalised
journal title.

Usage:
  python scripts/aip.py        # (re)build the cache if needed and print the score per paper
"""
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

from project_config import ROOT, load_project

CACHE = ROOT / "data" / "aip.json"
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
ISSN_RE = re.compile(r"^\d{4}-\d{3}[\dX]$")


def norm_title(s: str) -> str:
    s = (s or "").lower().replace("&", " and ")
    return " ".join(w for w in re.findall(r"[a-z0-9]+", s) if w != "the")


def col_letters(ref: str) -> str:
    return re.sub(r"\d", "", ref)


class Workbook:
    def __init__(self, path):
        self.z = zipfile.ZipFile(path)
        rels = ET.fromstring(self.z.read("xl/_rels/workbook.xml.rels"))
        targets = {r.get("Id"): r.get("Target") for r in rels}
        wb = ET.fromstring(self.z.read("xl/workbook.xml"))
        self.sheets = {s.get("name"): "xl/" + targets[s.get(REL_NS + "id")].lstrip("/").removeprefix("xl/")
                       for s in wb.iter(NS + "sheet")}
        self.strings = []
        if "xl/sharedStrings.xml" in self.z.namelist():
            for _, el in ET.iterparse(self.z.open("xl/sharedStrings.xml")):
                if el.tag == NS + "si":
                    self.strings.append("".join(t.text or "" for t in el.iter(NS + "t")))
                    el.clear()

    def rows(self, sheet: str):
        """Yield each row as {column letters: value string}, streaming."""
        for _, el in ET.iterparse(self.z.open(self.sheets[sheet])):
            if el.tag != NS + "row":
                continue
            row = {}
            for c in el.iter(NS + "c"):
                v, t = c.find(NS + "v"), c.get("t")
                if v is not None and v.text is not None:
                    row[col_letters(c.get("r"))] = self.strings[int(v.text)] if t == "s" else v.text
                elif t == "inlineStr":
                    row[col_letters(c.get("r"))] = "".join(x.text or "" for x in c.iter(NS + "t"))
            yield row
            el.clear()


def number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def read_xlsx(path) -> dict:
    wb = Workbook(path)
    journals, header, years = {}, None, {}
    for row in wb.rows("overview"):
        if not years:
            if "AIP" in row.values():
                header = row
                continue
            if header:
                # Year columns under the "AIP" header, up to the next group header (JIF, AIS, ...)
                cols = sorted(set(header) | set(row), key=lambda c: (len(c), c))
                in_aip = False
                for c in cols:
                    if c in header:
                        in_aip = header[c] == "AIP"
                    if in_aip and re.fullmatch(r"\d{4}", (row.get(c) or "").strip()):
                        years[c] = int(row[c])
                if not years:
                    sys.exit(f"aip: no year columns under 'AIP' in the overview sheet of {path.name}")
            continue
        issn = (row.get("A") or "").strip().upper()
        if not ISSN_RE.match(issn):
            continue
        aip, year = None, None
        for c, y in sorted(years.items(), key=lambda x: -x[1]):
            aip = number(row.get(c))
            if aip is not None:
                year = y
                break
        journals[issn] = {"title": (row.get("B") or "").strip(), "aip": round(aip, 1) if aip is not None else None,
                          "year": year}

    # Electronic ISSN -> print ISSN, from the sheet of the latest year
    eissn = {}
    latest = str(max(years.values()))
    if latest in wb.sheets:
        cols = {}
        for row in wb.rows(latest):
            if not cols:
                cols = {v.strip().lower(): c for c, v in row.items()}
                continue
            p, e = (row.get(cols.get("issn"), "") or "").strip().upper(), (row.get(cols.get("eissn"), "") or "").strip().upper()
            if ISSN_RE.match(p) and ISSN_RE.match(e) and p in journals:
                eissn[e] = p
    return {"journals": journals, "eissn": eissn, "years": sorted(set(years.values()))}


def load_index(report: list | None = None) -> dict | None:
    """The cached AIP index, rebuilt when the xlsx changed. None when no xlsx is configured."""
    cfg = load_project().get("aip") or {}
    if not cfg.get("file"):
        return None
    path = ROOT / cfg["file"]
    if not path.exists():
        if report is not None:
            report.append(f"warning AIP: {cfg['file']} (aip.file in project.yaml) not found")
        return None
    stamp = {"file": cfg["file"], "size": path.stat().st_size, "mtime": int(path.stat().st_mtime)}
    if CACHE.exists():
        idx = json.loads(CACHE.read_text(encoding="utf-8"))
        if idx.get("stamp") == stamp:
            return idx
    print(f"reading AIP scores from {cfg['file']} (large file, takes a few seconds)...")
    idx = {"stamp": stamp, **read_xlsx(path)}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")
    return idx


def lookup(idx: dict, issns: list, name: str) -> dict | None:
    """{aip, year, journal, match} for a journal given its ISSNs (ISSN-L first) and name, or None."""
    journals, eissn = idx["journals"], idx["eissn"]
    for i in issns:
        i = (i or "").strip().upper()
        j = journals.get(i) or journals.get(eissn.get(i, ""))
        if j and j["aip"] is not None:
            return {"aip": j["aip"], "year": j["year"], "journal": j["title"], "match": "issn"}
    key = norm_title(name)
    if key:
        if "names" not in idx:
            idx["names"] = {}
            for i, j in journals.items():
                idx["names"].setdefault(norm_title(j["title"]), i)
        j = journals.get(idx["names"].get(key, ""))
        if j and j["aip"] is not None:
            return {"aip": j["aip"], "year": j["year"], "journal": j["title"], "match": "title"}
    return None


def main():
    idx = load_index()
    if idx is None:
        sys.exit("no AIP file: set aip.file in project.yaml")
    print(f"{len(idx['journals'])} journals, years {idx['years'][0]}-{idx['years'][-1]}, {len(idx['eissn'])} eISSNs")
    for f in sorted((ROOT / "data" / "openalex").glob("*.json")):
        oa = json.loads(f.read_text(encoding="utf-8"))
        src = oa.get("sources", {}).get(oa["work"].get("source", ""), {})
        issns = [src.get("issn_l") or ""] + [i for i in src.get("issn", []) if i != src.get("issn_l")]
        hit = lookup(idx, issns, src.get("name") or oa["work"].get("venue", ""))
        print(f"{oa['paper_id'][:40]:41} " + (f"{hit['aip']:5.1f} ({hit['year']}, via {hit['match']}) {hit['journal']}"
                                               if hit else f"    ? {oa['work'].get('venue', '')}"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
