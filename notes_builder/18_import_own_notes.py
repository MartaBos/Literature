#!/usr/bin/env python3
"""Add papers with notes you wrote yourself (Excel workbook or notes JSON) and rebuild the pages.
No Claude involved. The PDF is optional.

Excel (.xlsx; e.g. a Google Sheet downloaded as .xlsx), same layout as the original notes sheet:
  - sheet "Content": one row per paper, header row with (case-insensitive; other columns are ignored)
        Title | Authors | Link to paper | Notes | Folder | Subcategory | Tags | Shared by | Year | DOI | PDF | File name
      Authors   = paper id, e.g. "Moody_2022"; also the name of the paper's own sheet (required)
      Folder    = papers/<folder> (required; rows without a Folder are skipped and listed)
      Subcategory = one of that folder's subcategories in config.json (default: the folder's default)
      Tags      = comma-separated, e.g. "Journal Club, Important"
      Shared by / Year = shown as "Shared by <name> · <year>"
      DOI / Link to paper = "Open paper" link (DOI preferred)
      Notes     = your one-line opinion (shown in italics under the title)
      PDF       = path to the PDF (relative to the workbook, or absolute); copied into papers/<folder>/
      File name = file name to use in the library (default: <id>_<first words of the title>)
  - one sheet per paper, named like its Authors value: row 1 = title, then a header row with
        Section of the paper | Question | Answer | Keywords | Additional information | Main conclusion
    and one question per row. An empty Section repeats the one above; keywords are comma-separated;
    rows without both a question and an answer are skipped (counted in the output).

JSON: one paper in the page format ({"title", "link", "note", "items": [{"type": "qa", "section", "q",
  "a", "kw", "info", "concl"} | {"type": "note", "section", "text"}]}); the Content-sheet values are
  given as options (--folder is required).

Existing notes are never overwritten unless --replace (the old JSON is then moved to
notes/_replaced/). Writes notes/<folder>/<name>.json and the notes/catalog.json entry, then runs
02_build_html.py (skip with --no-build).

Usage:
  python3 -I 18_import_own_notes.py my_notes.xlsx [--only Moody_2022,Wiese_2025] [--dry-run] [--replace]
  python3 -I 18_import_own_notes.py paper_notes.json --folder general --subcategory "Computational methods" \
      [--tags "Journal Club"] [--doi 10.x/y] [--pdf paper.pdf] [--shared-by NAME --year YYYY] [--file-name NAME]
  python3 -I 18_import_own_notes.py --make-template notes_template.xlsx      # empty workbook in this layout
"""
import argparse
import datetime as dt
import importlib.util
import json
import pathlib
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
CFG = json.loads((HERE / "config.json").read_text())
PAPERS = pathlib.Path(CFG["papers_root"])
NOTES = pathlib.Path(CFG["notes_root"])
CATALOG = NOTES / "catalog.json"

# shared helpers from the JSON importer (item checks, DOI on PDF page 1)
_spec = importlib.util.spec_from_file_location("imp17", HERE / "17_import_notes.py")
imp17 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(imp17)
clean, normalise, page1_doi = imp17.clean, imp17.normalise, imp17.page1_doi

M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

CONTENT_COLS = {"title": ["title"], "id": ["authors", "author", "id", "paper", "sheet"],
                "link": ["link to paper", "link"], "note": ["notes", "note", "comment"],
                "folder": ["folder"], "subcategory": ["subcategory", "category", "topic"],
                "tags": ["tags", "tag"], "shared_by": ["shared by", "shared_by"],
                "year": ["year", "shared year", "shared_year"], "doi": ["doi"],
                "pdf": ["pdf", "pdf file", "pdf path"], "file_name": ["file name", "filename", "file_name"]}
PAPER_COLS = {"section": ["section of the paper", "section"], "q": ["question", "questions"],
              "a": ["answer", "answear", "answers"], "kw": ["keywords", "keyword"],
              "info": ["additional information", "additional info", "info"],
              "concl": ["main conclusion", "conclusion", "main conclusions"]}


# ---------- reading .xlsx with the standard library ----------
def col_index(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_xlsx(path):
    """{sheet name (stripped): [[cell text, ...], ...]}"""
    z = zipfile.ZipFile(path)
    names = set(z.namelist())
    shared = []
    if "xl/sharedStrings.xml" in names:
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(M + "si"):
            shared.append("".join(t.text or "" for t in si.iter(M + "t")))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    out = {}
    for s in ET.fromstring(z.read("xl/workbook.xml")).find(M + "sheets"):
        target = rels[s.get(R + "id")].lstrip("/")
        target = target if target.startswith("xl/") else "xl/" + target
        rows = []
        for row in ET.fromstring(z.read(target)).iter(M + "row"):
            cells = {}
            for c in row.findall(M + "c"):
                t, v = c.get("t"), c.find(M + "v")
                if t == "s" and v is not None:
                    val = shared[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(M + "t"))
                else:
                    val = v.text if v is not None else ""
                    if val and re.fullmatch(r"-?\d+\.0", val):
                        val = val[:-2]  # 2026.0 -> 2026
                cells[col_index(c.get("r"))] = val or ""
            if cells:
                rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
        out[s.get("name").strip()] = rows
    return out


def header_map(row, wanted):
    """column index per field, from a header row (case/space-insensitive)"""
    norm = [clean(x).lower().rstrip(":") for x in row]
    found = {}
    for field, aliases in wanted.items():
        for i, h in enumerate(norm):
            if h in aliases:
                found[field] = i
                break
    return found


def get(row, cols, field):
    i = cols.get(field)
    return clean(row[i]) if i is not None and i < len(row) else ""


def paper_items(rows):
    """(title from row 1, items) from a paper sheet"""
    hdr = next((i for i, r in enumerate(rows[:6]) if "q" in header_map(r, PAPER_COLS)
                and "a" in header_map(r, PAPER_COLS)), None)
    if hdr is None:
        raise ValueError("no header row with Question and Answer in the first 6 rows")
    title = clean(rows[0][0]) if hdr > 0 and rows[0] else ""   # row 1 is the title unless it is the header
    if title.lower() in {x for v in PAPER_COLS.values() for x in v}:   # a leftover column name, not a title
        title = ""
    cols = header_map(rows[hdr], PAPER_COLS)
    items, section, raw = [], "", 0
    for r in rows[hdr + 1:]:
        if not any(clean(x) for x in r):
            continue
        raw += 1
        section = get(r, cols, "section") or section
        items.append({"type": "qa", "section": section or "Notes", "q": get(r, cols, "q"),
                      "a": get(r, cols, "a"),
                      "kw": [k for k in re.split(r"[,;]", get(r, cols, "kw")) if clean(k)],
                      "info": get(r, cols, "info"), "concl": get(r, cols, "concl")})
    return title, items, raw


# ---------- one paper ----------
def slug(text, n=6):
    words = re.findall(r"[A-Za-z0-9]+", text)
    return "_".join(words[:n])


def check_place(folder, subcategory):
    fcfg = CFG["folders"].get(folder)
    if fcfg is None and not (PAPERS / folder).is_dir():
        raise ValueError(f"unknown folder '{folder}' (known: {', '.join(CFG['folders'])})")
    if not subcategory:
        return (fcfg or {}).get("category", "")
    valid = list((fcfg or {}).get("subcategories", {})) + list(CFG.get("categories", {}))
    if subcategory not in valid:
        raise ValueError(f"subcategory '{subcategory}' not in folder '{folder}' (valid: {'; '.join(valid)})")
    return subcategory


def add_paper(p, items, raw_count, source_file, a, catalog):
    """p: dict with id, title, link, note, folder, subcategory, tags, shared_by, year, doi, pdf, file_name"""
    pid = p["id"]
    subcat = check_place(p["folder"], p["subcategory"])
    clean_items = normalise(items)
    n_qa = sum(i["type"] == "qa" for i in clean_items)
    if not clean_items:
        raise ValueError("no usable questions (need both a question and an answer)")
    stem = re.sub(r"\.pdf$", "", p["file_name"], flags=re.I) if p["file_name"] else \
        (pathlib.Path(p["pdf"]).stem if p["pdf"] and not p["title"] else f"{pid}_{slug(p['title'])}".rstrip("_"))
    stem = re.sub(r"[^\w.-]+", "_", stem)
    out = NOTES / p["folder"] / f"{stem}.json"
    key = f"{p['folder']}/{stem}"

    pdf_src = None
    if p["pdf"]:
        pdf_src = pathlib.Path(p["pdf"])
        if not pdf_src.is_absolute():
            pdf_src = pathlib.Path(source_file).resolve().parent / pdf_src
        if not pdf_src.is_file() or pdf_src.read_bytes()[:5] != b"%PDF-":
            raise ValueError(f"PDF not found or not a PDF: {pdf_src}")
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", p["doi"], flags=re.I).lower()
    if not doi:
        m = re.search(r"doi\.org/(10\.\d{4,9}/\S+)", p["link"])
        doi = m.group(1).lower() if m else ""
    if pdf_src:
        d1 = page1_doi(pdf_src)
        if d1 and doi and not doi.startswith(d1) and d1 != doi:
            print(f"  WARNING {pid}: DOI {doi} differs from the PDF's page 1 ({d1})")
        doi = doi or d1
    link = f"https://doi.org/{doi}" if doi else p["link"]

    print(f"{'(dry run) ' if a.dry_run else ''}{key}: {n_qa} questions"
          f"{f', {raw_count - len(clean_items)} rows skipped (no question or no answer)' if raw_count - len(clean_items) else ''}"
          f" | {subcat} | tags {p['tags'] or '-'} | shared {p['shared_by'] or '-'} | PDF {'yes' if pdf_src else 'no'} | {link or 'no link'}")
    if out.exists() and not a.replace:
        print(f"  skipped: notes already exist ({out.name}); use --replace to overwrite (old file is kept)")
        return False
    if a.dry_run:
        return True

    if out.exists():
        keep = NOTES / "_replaced" / dt.date.today().isoformat()
        keep.mkdir(parents=True, exist_ok=True)
        shutil.move(str(out), keep / out.name)
        print(f"  old notes moved to {keep / out.name}")
    if pdf_src:
        dest = PAPERS / p["folder"] / f"{stem}.pdf"
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copyfile(pdf_src, dest)
    out.parent.mkdir(parents=True, exist_ok=True)
    record = {"id": pid, "title": p["title"], "link": link, "category": None, "note": p["note"],
              "source_pdf": f"papers/{p['folder']}/{stem}.pdf" if pdf_src else "",
              "added": dt.date.today().isoformat(), "generated_by": "own notes (imported)",
              "imported_from": str(pathlib.Path(source_file).resolve()), "source_note": "",
              "items": clean_items}
    out.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    entry = {**catalog.get(key, {}), "title": p["title"], "category": subcat, "link": link,
             "provided_link": p["link"] or link, "pdf_from": "own notes import" if pdf_src else "no PDF",
             "shared_by": p["shared_by"], "shared_year": p["year"]}
    tags = [t.strip() for t in p["tags"].split(",") if t.strip()]
    if tags:
        entry["tags"] = tags
    catalog[key] = entry
    return True


def from_xlsx(a, catalog):
    book = read_xlsx(a.file)
    content = book.get("Content")
    if not content:
        raise SystemExit("no sheet named 'Content'")
    hdr = next((i for i, r in enumerate(content[:6]) if "id" in header_map(r, CONTENT_COLS)), None)
    if hdr is None:
        raise SystemExit("Content sheet: no header row with an 'Authors' (paper id) column in the first 6 rows")
    cols = header_map(content[hdr], CONTENT_COLS)
    if "folder" not in cols:
        raise SystemExit("Content sheet: add a 'Folder' column (and optionally Subcategory, Tags, Shared by, Year, DOI, PDF)")
    only = {x.strip() for x in a.only.split(",")} if a.only else None
    done, problems, skipped = 0, [], []
    for r in content[hdr + 1:]:
        pid = get(r, cols, "id")
        if not pid or (only and pid not in only):
            continue
        p = {f: get(r, cols, f) for f in CONTENT_COLS}
        if not p["folder"]:
            skipped.append(pid)
            continue
        sheet = book.get(pid)
        if sheet is None:
            problems.append(f"{pid}: no sheet named '{pid}'")
            continue
        try:
            title, items, raw = paper_items(sheet)
            p["title"] = p["title"] or title
            done += int(add_paper(p, items, raw, a.file, a, catalog))
        except ValueError as e:
            problems.append(f"{pid}: {e}")
    if skipped:
        print(f"no Folder given, not imported: {', '.join(skipped)}")
    return done, problems


def from_json(a, catalog):
    if not a.folder:
        raise SystemExit("--folder is required for a JSON file")
    src = json.loads(pathlib.Path(a.file).read_text(encoding="utf-8"))
    title = clean(src.get("title"))
    pid = clean(src.get("id")) or (a.file_name and "_".join(a.file_name.split("_")[:2])) or slug(title, 2)
    p = {"id": pid, "title": title, "link": clean(src.get("link")), "note": clean(src.get("note")),
         "folder": a.folder, "subcategory": a.subcategory, "tags": a.tags, "shared_by": a.shared_by,
         "year": a.year, "doi": a.doi, "pdf": a.pdf, "file_name": a.file_name}
    items = src.get("items") or []
    try:
        return int(add_paper(p, items, len(items), a.file, a, catalog)), []
    except ValueError as e:
        return 0, [f"{pid}: {e}"]


# ---------- empty template workbook ----------
def make_template(path):
    def sheet(rows):
        xml = []
        for ri, row in enumerate(rows, 1):
            cells = "".join(
                f'<c r="{chr(65 + ci)}{ri}" t="inlineStr"><is><t xml:space="preserve">{escape(v)}</t></is></c>'
                for ci, v in enumerate(row) if v)
            xml.append(f'<row r="{ri}">{cells}</row>')
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<worksheet xmlns="{M[1:-1]}"><sheetData>{"".join(xml)}</sheetData></worksheet>')
    content = [["Content"],
               ["Title", "Authors", "Link to paper", "Notes", "Folder", "Subcategory", "Tags", "Shared by",
                "Year", "DOI", "PDF", "File name"],
               ["SCAFE: a software suite for analysis of transcribed cis-regulatory elements in single cells",
                "Moody_2022", "", "Example row: replace or delete", "regulatiory_genomics",
                "Transcription initiation & promoters", "Journal Club", "", "", "10.1093/bioinformatics/btac644",
                "", ""]]
    paper = [["SCAFE: a software suite for analysis of transcribed cis-regulatory elements in single cells"],
             ["Section of the paper", "Question", "Answer", "Keywords", "Additional information", "Main conclusion"],
             ["Abstract", "What does SCAFE stand for?", "Single Cell Analysis of Five-prime Ends.", "SCAFE", "", ""]]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                   '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                   '</Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   '</Relationships>')
        z.writestr("xl/workbook.xml",
                   f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="{M[1:-1]}" '
                   f'xmlns:r="{R[1:-1]}"><sheets><sheet name="Content" sheetId="1" r:id="rId1"/>'
                   '<sheet name="Moody_2022" sheetId="2" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                   '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
                   '</Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", sheet(content))
        z.writestr("xl/worksheets/sheet2.xml", sheet(paper))
    print("wrote", path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file", nargs="?", help=".xlsx workbook or notes .json")
    ap.add_argument("--make-template", metavar="XLSX", help="write an empty workbook in the expected layout")
    ap.add_argument("--only", default="", help="xlsx: comma-separated paper ids to import")
    ap.add_argument("--dry-run", action="store_true", help="check and show what would be imported")
    ap.add_argument("--replace", action="store_true", help="overwrite existing notes (old file moved to notes/_replaced/)")
    ap.add_argument("--no-build", action="store_true", help="do not rebuild the pages")
    for opt in ("folder", "subcategory", "tags", "shared-by", "year", "doi", "pdf", "file-name"):
        ap.add_argument("--" + opt, default="", help="JSON input: " + opt.replace("-", " "))
    a = ap.parse_args()
    if a.make_template:
        return make_template(a.make_template)
    if not a.file:
        ap.error("give an .xlsx or .json file (or --make-template)")

    catalog = json.loads(CATALOG.read_text()) if CATALOG.exists() else {}
    suffix = pathlib.Path(a.file).suffix.lower()
    if suffix == ".xlsx":
        done, problems = from_xlsx(a, catalog)
    elif suffix == ".json":
        done, problems = from_json(a, catalog)
    else:
        raise SystemExit("file must be .xlsx or .json (Google Sheets: File > Download > Microsoft Excel)")
    for pr in problems:
        print("NOT imported:", pr)
    print(f"{'would import' if a.dry_run else 'imported'}: {done} paper(s); problems: {len(problems)}")
    if a.dry_run or not done:
        return 1 if problems else 0
    CATALOG.write_text(json.dumps(catalog, ensure_ascii=False, indent=1) + "\n")
    if not a.no_build:
        subprocess.run([sys.executable, "-I", str(HERE / "02_build_html.py")], check=True)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
