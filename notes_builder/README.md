# Literature paper-notes pages

One flashcard-style "Paper notes" HTML page per literature subfolder. Notes for new papers are
written automatically every **Wednesday at 04:00** (server time, Europe/Zagreb).

```
~/literature/
├── papers/<folder>/*.pdf                         ← the papers (not in the repository)
├── papers/<folder>/paper_notes_<folder>.html     ← the page for that folder
├── papers/_superseded_preprints/                 ← preprints replaced by their peer-reviewed version (ignored)
├── notes/<folder>/<pdf name>.json                ← notes for one paper (editable)
├── notes/catalog.json                            ← per paper: subcategory, tags, shared by, links, source note
├── notes/comments.json                           ← "My comments" per paper
├── notes/_failed/*.log                           ← papers whose notes failed (retried next week)
└── notes_builder/                                ← this folder: scripts, template, config, batches/
```

## The pages

Each page groups its papers into coloured **subcategories** (topic chips). A paper's header shows:

- its subcategory and its **tags** as badges (e.g. "Basics", "Important", "Damir's paper",
  "External notes", "Journal Club");
- **"Shared by <name> · <year>"** when someone shared the paper;
- **"Open paper"** (DOI of the peer-reviewed version) and, when a preprint was replaced, **"Preprint"**;
- a **⚠ source note** when the notes are not from the full peer-reviewed text (preprint used because
  the journal version is not accessible, or abstract only);
- **"PDF missing"** with the exact file name to save it as, for catalogued papers without a PDF.

Page controls:

- **Search** in questions, answers, keywords and conclusions, and in **author names**: papers with a
  matching author are listed first (matched part highlighted), then the matching questions.
- **Topic chips**, **Study** (flashcards; keys 1 / 2 / space), "known" progress.
- **Sort**: default order, author A→Z / Z→A, year newest / oldest first.
- **Tags ▾**: tick tags (and "Shared by <name>"); mode **Only** (papers with any ticked tag) or
  **Except** (all papers without them). Combines with the topic chips.
- **★** in the lists for papers with a tag listed in `config.json` → `"star_tags"`
  (`["Basics", "Damir's paper"]`); a catalog entry can force it with `"star": true` / `false`.
- **Theme** (light / dark) and **Font** (Literata / Verdana).
- **My comments** box at the end of each paper (see below), followed by the paper's **authors**.

Sort, tag filter, font, theme and "known" progress are remembered in the browser (localStorage).
"Important" papers are listed first.

## What happens each Wednesday

`run_weekly.sh` (cron) takes a lock, logs to `logs/weekly_YYYY-MM-DD.log` and runs:

1. **`01_generate_notes.py`**: finds every PDF (or `.txt` source) under `papers/` with no JSON in
   `notes/` yet, "Important" papers first, at most `max_new_papers_per_run` (25) per run. For each
   it runs Claude Code headless (`claude -p`, Read tool only: it can read the paper but cannot run
   commands, edit files or go online) with `prompt.md`, and saves the checked reply as
   `notes/<folder>/<pdf name>.json` (section / question / answer / keywords / additional information /
   main conclusion). The cost per paper is in the log.
2. **`19_fetch_authors.py`**: adds the author list (`"authors"` in `notes/catalog.json`) for papers
   that have none: from the DOI's metadata (Crossref / DataCite via doi.org), otherwise from the
   `citation_author` tags of the paper's link. Lists already in the catalog are never changed.
3. **`02_build_html.py`**: rebuilds every page from `template.html` plus the notes, the catalog and
   the comments.

Failed papers get a log in `notes/_failed/` and are tried again the next week. If the Claude plan's
usage limit is reached, the run stops and the remaining papers wait for the next run.

## Things you can do by hand

All commands from `~/literature/notes_builder`.

| Want to | Do |
|---|---|
| Add a paper | Put the PDF in `papers/<folder>/`, named `Author_Year_Journal_topic.pdf` (the id is the first two parts). |
| Get notes now | `./run_weekly.sh` (up to 25), or all waiting papers, 3 at a time: `(flock -n 9 && python3 -I 01_generate_notes.py --limit 0 --jobs 3 && python3 -I 02_build_html.py) 9>.lock` |
| Notes for one paper | `python3 -I 01_generate_notes.py --only <path to pdf>` then `python3 -I 02_build_html.py` |
| See what would be processed | `python3 -I 01_generate_notes.py --dry-run` |
| Fix or add notes | Edit `notes/<folder>/<name>.json`, then `python3 -I 02_build_html.py`. Existing JSONs are never regenerated. |
| Regenerate one paper's notes | Move its JSON out of `notes/` (keep it), then run the notes again. |
| Add an opinion line | `"note"` in the paper's JSON (shown in italics under the title). |
| Change a subcategory | `"category"` in `notes/catalog.json` (or in the JSON, which takes precedence). |
| Add / rename subcategories | `config.json` → `folders.<folder>.subcategories` (name → colour: mex blue, emb orange, gen green, dam pink, oth purple, ali yellow), then `02_build_html.py`. |
| Tags, stars, shared by | `notes/catalog.json`: `"tags"`, `"star"`, `"shared_by"`, `"shared_year"`; stars by tag: `config.json` → `"star_tags"`. |
| Extra instruction for one paper | `"prompt_extra"` in its catalog entry (appended to the prompt; e.g. to keep Methods short when a run is cut off by a false-positive safety stop). |
| Authors | Added automatically by `19_fetch_authors.py` (weekly, or by hand, then `02_build_html.py`). Papers it cannot find (no DOI, no link) are printed; set `"authors": ["Given Family", ...]` in the catalog by hand. `--refresh` looks them up again. |
| Mark incomplete sources | `"source_note"` in its catalog entry (shown with ⚠ under the title). |
| New folder | Create it under `papers/` (it gets its own page); add a label and subcategories in `config.json` → `folders`. Folders starting with `_` are ignored. |
| Choose the model | `config.json` → `"claude_model"`; `null` = Claude Code default. |
| Check the pages | `./check_pages.sh` (`node --check` on every page script + paper counts). |

## Adding papers

Rule: when a preprint has a peer-reviewed version, the peer-reviewed version is used. If it is not
accessible, the preprint (or the abstract) is used and the catalog entry gets a `source_note`.

### From a list of links

```bash
# links one per line in batches/<batch>_links.txt
python3 -I 10_resolve_links.py batches/<batch>_links.txt                 # -> <batch>_resolved.json
python3 -I 12_check_published_versions.py batches/<batch>_resolved.json  # second search for journal versions
# batches/<batch>_assign.tsv: n, folder, subcategory, filename, doi_override
python3 -I 11_download_papers.py <batch> [--shared-by NAME --year YYYY]  # PDFs + catalog + <batch>_download_report.tsv
python3 -I 02_build_html.py
```

`11_download_papers.py` only keeps real PDFs, takes a PMC copy only when PMC's own record has
exactly the wanted DOI (PMC also files preprints under the journal DOI), never overwrites, and is
safe to re-run. Papers it cannot get are listed in the report for manual download.

### From a shared Google Drive folder ("anyone with the link")

```bash
python3 -I 14_fetch_drive_folder.py <folder id> batches/<batch>_files [--no-subfolders] \
    | tee batches/<batch>_identified.tsv          # downloads PDFs, reads the DOI (page 1 first), Crossref check
# batches/<batch>_assign.tsv: source, folder, subcategory, filename, doi, tags
python3 -I 15_add_local_pdfs.py <batch> [--shared-by NAME --year YYYY]
python3 -I 02_build_html.py
```

Check DOIs against `notes/catalog.json` first to skip papers already in the library; file names
in shared folders do not always match the paper (year, first author).

### With prepared notes (no Claude usage)

A notes JSON in the page format plus the PDF:

```bash
python3 -I 17_import_notes.py <notes.json> <paper.pdf> <folder> "<subcategory>" <filename.pdf> \
    [--tags "External notes"] [--shared-by NAME --year YYYY]
python3 -I 02_build_html.py
```

It normalises the items, checks the DOI (PDF page 1 against the notes' link, then Crossref), copies
the PDF and writes the notes JSON and catalog entry; the weekly job then skips the paper.

### With your own notes from Excel or JSON (no Claude usage, PDF optional)

`18_import_own_notes.py` turns notes you wrote yourself into notes JSONs, catalog entries and rebuilt
pages in one step.

**Excel layout** (e.g. a Google Sheet downloaded via *File → Download → Microsoft Excel (.xlsx)*):

- Sheet **`Content`**: one row per paper under a header row. Columns (any order, extra columns ignored):

  | Column | Required | Meaning |
  |---|---|---|
  | `Authors` | yes | paper id, e.g. `Moody_2022`; also the name of the paper's own sheet |
  | `Folder` | yes | `amexicanus`, `drerio`, `general`, `regulatiory_genomics`, `signaling` (rows without it are skipped) |
  | `Title` | | paper title (else row 1 of the paper's sheet) |
  | `Subcategory` | | one of the folder's subcategories in `config.json` (else the folder default) |
  | `Tags` | | comma-separated, e.g. `Journal Club, Important` |
  | `Shared by`, `Year` | | shown as "Shared by <name> · <year>" |
  | `DOI` or `Link to paper` | | the "Open paper" link (DOI preferred) |
  | `Notes` | | one-line opinion shown under the title |
  | `PDF` | | path to the PDF (relative to the workbook or absolute); copied into the library |
  | `File name` | | library file name (default `<id>_<first words of the title>`) |

- **One sheet per paper**, named like its `Authors` value: row 1 = title (optional), then the header
  row `Section of the paper | Question | Answer | Keywords | Additional information | Main conclusion`,
  then one question per row. An empty Section repeats the one above; keywords are comma-separated;
  rows without a question or without an answer are skipped and counted.

```bash
python3 -I 18_import_own_notes.py --make-template my_notes.xlsx    # empty workbook with one example paper
python3 -I 18_import_own_notes.py my_notes.xlsx --dry-run          # check: what would be imported, problems
python3 -I 18_import_own_notes.py my_notes.xlsx                    # import all rows + rebuild the pages
python3 -I 18_import_own_notes.py my_notes.xlsx --only Moody_2022,Wiese_2025
```

**JSON** (one paper in the page format, see `notes/<folder>/*.json`): the Content values become options.

```bash
python3 -I 18_import_own_notes.py paper.json --folder general --subcategory "Computational methods" \
    [--tags "Journal Club"] [--doi 10.x/y] [--pdf paper.pdf] [--shared-by NAME --year YYYY] [--file-name NAME]
```

Existing notes are never overwritten; `--replace` overwrites and moves the old JSON to
`notes/_replaced/<date>/`. A wrong folder or subcategory stops that paper with the list of valid
names. With a PDF, its page-1 DOI is compared with the given DOI (warning if they differ).
`--no-build` skips the page rebuild. (`17_import_notes.py` does the same for one JSON plus a required PDF, with a Crossref check.)

### Without access to the full text

```bash
python3 -I 16_make_abstract_source.py <folder> <stem> <doi>   # abstract -> papers/<folder>/<stem>.txt + source_note
```

A `<stem>.txt` without a PDF of the same name is used as an abstract-only source (at least 3
questions). A catalog entry with `"fulltext_txt": true` marks a full-text `.txt` instead. When the PDF
arrives later, save it as `<stem>.pdf`, move the old notes JSON aside and remove the `source_note`.

## "My comments" (notes server)

Comments are saved while typing by a small local server into `notes/comments.json`; every save is
also appended to `notes/comments_history.jsonl`. The pages embed the last saved comments, so pages
opened any other way (GitHub Pages, as a file) show them read-only.

- Start / show the link: `./start_notes_server.sh` (also started by cron `@reboot`); it prints
  `http://localhost:21060/?t=<key>`.
- VS Code: Command Palette → *Forward a Port* → `21060`, then open the link in a browser. A cookie
  remembers the key.
- Security (shared server): listens on 127.0.0.1 only, needs the private key in `.server_token`
  (mode 600); comments files and built pages are mode 600.
- Stop: `kill "$(cat .server.pid)"`; log: `logs/server.log`.

## Schedule (cron)

```
0 4 * * 3  <home>/literature/notes_builder/run_weekly.sh
@reboot    <home>/literature/notes_builder/start_notes_server.sh
```

Check with `crontab -l`. The server has to be up on Wednesday at 04:00; a missed run is caught up
the next week. The Claude binary is found at run time (`claude` on PATH, else the newest VS Code
extension binary), so extension updates don't break it. Headless runs use the same Claude login as
VS Code; an authentication error in the log means logging in again there.

## One-time code tasks

`run_task_once.sh tasks/<task>.md` runs headless Claude on a written task with Read/Edit/Write and
only `00_make_template.py`, `02_build_html.py` and `./check_pages.sh` as allowed commands. It backs up
the files it may change, then rebuilds and checks the pages (scripts parse, paper counts unchanged,
no other file touched). Pass: local commit, not pushed. Fail or no usage left: files restored, the
attempt saved as `logs/task_<task>_attempt.patch`. Started from a one-time cron line, which it removes.

## Known limits

- PDFs over 18 MB cannot be opened by Claude's Read tool; their text is extracted with
  `mutool draw -F txt` into `work/text/` and read instead (figures not included).
- Long replies need `CLAUDE_CODE_MAX_OUTPUT_TOKENS=32000` (set by the script).
- Headless runs count toward the Claude plan's usage (about $0.5–1.5 per paper); large batches are
  spread over several weeks.
- Some runs are cut off by a false-positive safety stop; a retry or a `prompt_extra` usually helps.
- The server has no institutional journal access, and some publishers and Zenodo block scripts;
  such PDFs are downloaded by hand into a shared Drive folder and added with `14_` + `15_`.
- `13_verify_pdfs.py` is a loose check; the reliable check is PMC's `.json` record or page 1 via `mutool`.

## Files here

| File | Purpose |
|---|---|
| `config.json` | paths, folders (label, default subcategory, subcategories → colour), star tags, model, limits, server port |
| `prompt.md` | note-writing instructions and style examples given to Claude per paper |
| `00_make_template.py` | `reference/example_paper_notes.html` → `template.html` (exact text replacements) |
| `template.html` | page template (generated; do not edit by hand) |
| `01_generate_notes.py` | papers without notes → `notes/<folder>/*.json` |
| `02_build_html.py` | notes + catalog + comments → `papers/<folder>/paper_notes_<folder>.html` |
| `run_weekly.sh` | weekly cron entry point (lock, log, 01 + 19 + 02) |
| `10_resolve_links.py` | links → DOIs, metadata, published versions of preprints |
| `11_download_papers.py` | download PDFs to their folders, write catalog entries |
| `12_check_published_versions.py` | second search for journal versions (PubMed, OpenAlex) |
| `13_verify_pdfs.py` | quick DOI-in-PDF check |
| `14_fetch_drive_folder.py` | download a shared Drive folder's PDFs and identify them |
| `15_add_local_pdfs.py` | file downloaded PDFs into folders + catalog (tags, shared by) |
| `16_make_abstract_source.py` | abstract-only source for papers without full-text access |
| `17_import_notes.py` | import a paper with prepared notes (JSON + PDF) |
| `18_import_own_notes.py` | import your own notes from Excel or JSON, PDF optional, and rebuild |
| `19_fetch_authors.py` | author lists for catalog entries (DOI metadata or page tags) |
| `serve_notes.py`, `start_notes_server.sh` | local server for the pages and "My comments" |
| `check_pages.sh` | page check (script syntax + paper counts) |
| `run_task_once.sh`, `tasks/` | one-time code tasks |
| `reference/example_paper_notes.html` | the original example page the design comes from |
| `batches/` | one set of files per batch (links, resolved, assign, identified, download report) |

## GitHub

`~/literature` is the repository https://github.com/MartaBos/Literature (public, with GitHub Pages:
https://martabos.github.io/Literature/). Nothing is pushed automatically. Not in the repository
(`.gitignore`): PDFs, paper `.txt` sources, downloaded batch files, `work/`, `logs/`, `notes/_failed/`,
the server key, pid and lock files.

```bash
cd ~/literature && git add -A && git commit -m "Update notes" && \
git -c credential.helper= -c "credential.helper=!$GH auth git-credential" push    # GH = path to the gh CLI
```
