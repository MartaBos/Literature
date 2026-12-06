#!/usr/bin/env python3
"""Add author lists to notes/catalog.json (field "authors": ["Given Family", ...]).

The pages show the authors at the end of each paper's page, and the search bar finds
papers by author name.

For every catalog entry without "authors":
  * DOI link (https://doi.org/...)  -> CSL-JSON metadata from doi.org (Crossref, DataCite)
  * other link                      -> <meta name="citation_author"> tags of that page
  * no link, or nothing found       -> reported; set "authors" in the catalog by hand
Entries that already have "authors" are never changed, so hand-set lists stay.

Usage: python3 -I 19_fetch_authors.py [--only SUBSTRING] [--dry-run] [--refresh]
  --only     only entries whose key contains SUBSTRING
  --dry-run  print what would be added, do not write the catalog
  --refresh  look up again also entries that already have authors
"""
import argparse
import html
import json
import pathlib
import re
import time
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
CATALOG = HERE.parent / "notes" / "catalog.json"
UA = "literature-notes-script/1.0"


def get(url, accept, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(5 * (i + 1))  # 429 / 5xx: wait and retry
        except Exception:
            time.sleep(5 * (i + 1))
    return None


def from_doi(doi):
    txt = get("https://doi.org/" + urllib.parse.quote(doi, safe="/"),
              "application/vnd.citationstyles.csl+json")
    if not txt:
        return []
    try:
        meta = json.loads(txt)
    except json.JSONDecodeError:
        return []
    out = []
    for a in meta.get("author") or []:
        name = a.get("literal") or " ".join(x for x in (a.get("given"), a.get("family")) if x)
        if name.strip():
            out.append(" ".join(name.split()))
    return out


def from_page(url):
    txt = get(url, "text/html")
    if not txt:
        return []
    found = re.findall(r'<meta\s+name="citation_author"\s+content="([^"]+)"', txt, flags=re.I)
    out = []
    for n in found:
        n = html.unescape(n).strip()
        if "," in n:  # "Family, Given" -> "Given Family"
            fam, giv = [x.strip() for x in n.split(",", 1)]
            n = f"{giv} {fam}"
        out.append(" ".join(n.split()))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()

    cat = json.loads(CATALOG.read_text(encoding="utf-8"))
    added, missing = 0, []
    for key, c in cat.items():
        if args.only not in key or (c.get("authors") and not args.refresh):
            continue
        link = c.get("link") or ""
        m = re.match(r"https?://(?:dx\.)?doi\.org/(.+)", link)
        authors = from_doi(urllib.parse.unquote(m.group(1))) if m else (from_page(link) if link else [])
        time.sleep(0.5)
        if not authors:
            missing.append(key)
            continue
        c["authors"] = authors
        added += 1
        print(f"{key}: {len(authors)} authors ({authors[0]} … {authors[-1]})")

    if not args.dry_run and added:
        CATALOG.write_text(json.dumps(cat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"added: {added}{' (dry run, not written)' if args.dry_run else ''}")
    for k in missing:
        print("no authors found, set by hand:", k)


if __name__ == "__main__":
    main()
