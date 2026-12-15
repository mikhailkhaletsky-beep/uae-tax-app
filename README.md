# UAE CT Database

Public English-language database of UAE corporate tax legislation (working title).
Static website: no server, no database, no build step on the host. The finished site is the `public/` folder.

## Scope

- Federal Decree-Law No. 47 of 2022, in four editions (the version log of the Law lists them):
  the current consolidated text (as amended by FDL 60/2023, 40/2024 and 28/2025), copied from the UAE Legislation portal
  (`sources/manual/L-01_EN-UAELEG.txt`), and three earlier editions rebuilt from it by `tools/model.py` (`derive_edition`):
  as amended by FDL 60/2023 and 40/2024, as amended by FDL 60/2023, and the original 2022 text. Replaced articles are taken
  from the original English text of 2022 (`sources/pdf/L-01_EN-2022-MOF.pdf`); the rules are in the `derive` entries of `tools/acts_data.py`.
- The amending Decree-Laws No. 60 of 2023 (official English text), No. 40 of 2024 and No. 28 of 2025 (machine translations of the
  Arabic originals, `sources/manual/L-03_EN.txt`, `L-04_EN.txt`). They are reachable from the version log of the Law, not from the side panel (`nav=False`).
- Cabinet Decisions made under the Law (17 acts).
- Ministerial Decisions of the Ministry of Finance (34 acts, English only; `tools/acts_mof.py`).
- Federal Tax Authority acts (English only; `tools/acts_fta.py`): FTA Decisions (14 loaded, No. 16 of 2023 listed as pending),
  24 guides (Corporate Tax Guides and Top-up Tax Guides) and 15 Public Clarifications (CTP001-CTP014 and TAXP010) and 3 Tax Bulletins. Guides and Public Clarifications are
  parsed from the PDF layout by `tools/guideparse.py` into headings, paragraphs, tables and footnotes; the result is cached in
  `sources/parsed/` (`python3 tools/parse_guides.py -f` makes the caches again, a few minutes; `python3 tools/parse_guides.py CTGFSI1_EN-FTA -f`
  makes one). A guide with an unusual layout gets its own settings in `GUIDE_CFG` in `tools/acts_fta.py`: `qbox` (question boxes), `boxtables`
  (tables drawn inside shaded Example boxes, footnotes in cells included), `figs` (drawings the text cannot express are cut out of the PDF page
  as pictures in `site/img/`, with a text version under each) and `fixes` (a few words of the PDF replaced where its layout cannot be read,
  e.g. a formula written as a fraction), `tablefixes` (a table header written over two rows) and `boxjoin` (a paragraph inside a box that goes on
  in the box of the next page). Settings are read only for that guide, so the other guides are parsed as before.
- FTA Private Clarifications (sub-folder of FTA acts): compilations "Summary of FTA Private Clarifications" published by the FTA, one act per
  compilation, listed in `PRIVATE` in `tools/acts_fta.py` (1 loaded: issued up to May 2026; 28 topics, 85 questions and answers, 129 notes).
  Each topic is a section of the act; the Related acts widget under an article of the Law links to the topic that cites it
  (for example Article 17 -> Family Foundations). Under an article of the Law a compilation gets one link, to the first topic that concerns
  the article (`backrefs_html` in `tools/build.py`); under articles of Cabinet and Ministerial Decisions all topics that cite the article are listed.
- Related acts: Federal Decree-Law No. 28 of 2022 (Tax Procedures) and Cabinet Decision No. 74 of 2023 (its Executive Regulation).

Watch list (not loaded): Cabinet Decision 209 of 2025 and the expected decision under Article 49 bis.

## Folders

| Folder | What it holds |
|---|---|
| `public/` | The generated website. This is what Cloudflare publishes. Do not edit by hand. |
| `site/` | CSS, JavaScript and icon copied to `public/assets/`. |
| `tools/` | The generator: `acts_data.py` (registry of acts and editions; `acts_mof.py` and `acts_fta.py` add Ministerial and FTA acts), `textparse.py`, `guideparse.py` and `model.py` (PDF text to structured articles and sections), `build.py` (site), `qa.py` (checks). |
| `sources/pdf/` | Source PDFs exactly as downloaded from mof.gov.ae, tax.gov.ae and uaelegislation.gov.ae (`L-01_EN-MOF.pdf`, the Ministry's consolidated text of 13 Jan 2026, is kept only for cross-checking and is not published). File name = `<act id>_<language>-<publisher>.pdf`. |
| `sources/urls.json` | Original address of every source PDF. |
| `sources/manual/` | Texts prepared by hand: the consolidated Law copied from the UAE Legislation portal, and machine translations (Cabinet Decision 10 of 2024, Federal Decree-Laws 40 of 2024 and 28 of 2025), whose English texts are not published. |

## Rebuild the site

Needs Python 3, `pdftotext` (package `poppler-utils`) and, only to re-read guide PDFs (`tools/parse_guides.py`), `pdfplumber`.
The parsed guides are cached in `sources/parsed/`, so `build.py` itself needs no packages when the caches are fresh.

```
python3 tools/qa.py       # structural checks of the parsed texts
python3 tools/build.py    # writes ./public
```

## Add or update an act

1. Put the PDF in `sources/pdf/` and its address in `sources/urls.json`.
2. Add the act or the new edition in `tools/acts_data.py` (the previous edition stays as an archived one: `current=False`).
3. Run `qa.py`, then `build.py`, check the page, commit and push. Cloudflare publishes automatically (about one to two minutes).

### Lists and definitions in acts (`tools/textparse.py`)

`pdftotext` loses the structure of lists, so the parser checks the markers by their sequence (`fix_lists`): a list starts with 1, a or (i);
"(i)" is a roman numeral (a new sub-list) only when "(ii)" follows it, otherwise it is the letter after (h); a marker that fits no list and
stands in the middle of a sentence ("... paragraphs (f), (h) and (i) of Clause (1)", "... Clause (8) of this Article") is glued back to the
paragraph above. A definition whose meaning is split into sub-items ("Means any of the following: a. ... b. ...") keeps them as `items`
inside its row (`(term, text, note, items)` after `attach_notes`), so the next definitions are still recognised. Two-column tables of
definitions (term | meaning, as in Cabinet Decision 142 of 2024) are read by column; a term that wraps onto several lines stays whole.

Footnotes (`split_footnotes`) are found by their text ("... amended as per ...", "... includes the following transitional provision:"),
or as a bare number above the text; the left margin of each page is measured first, because some PDFs are set with a wide margin.
A note that quotes a provision goes on over blank lines in numbered paragraphs. Headings "Article 4 (bis) - Title" (a title that wraps onto the
next line is joined) become their own article "4 bis".

## Add a new edition of an FTA guide

1. Put the new PDF in `sources/pdf/` under its own key (for example `CTGTGR1-2026_EN-FTA.pdf`), keeping the old file, and add its address to `sources/urls.json`.
2. Add one row `(key without "_EN-FTA", "yyyy-mm")` for the guide's code in `GUIDE_EDITIONS` in `tools/acts_fta.py`; add layout settings to `GUIDE_CFG` if needed.
3. Run `qa.py`, then `build.py`, check the page and the comparison, commit and push.

The newest edition is the current one; the older ones stay at `/acts/<guide>/v/<edition>/`. The FTA renumbers sections between editions, so
`tools/guidecmp.py` matches them by title (and renamed ones by their text): each section heading links to its counterpart in the other edition, and
the comparison page shows changed, new and removed sections (footnotes and diagrams are not compared).

## Comparisons

Every comparison is a table in two columns: the previous text on the left (removed words struck through in red), the current text on the right
(added words in green). It is made for the editions of one act and, from `repeals` in the registry, for an act and the act that replaced it
(`/acts/<new>/compare-with/<old>/`). The page of the act in force links to it, and so does the page of the repealed act. So to publish a replacement,
give the new act `repeals=[<old id>]` and the old one `repealed_by`; nothing else is needed.

## Add a new compilation of FTA Private Clarifications

The FTA publishes new compilations from time to time (the file "Summary of FTA Private Clarifications ...").

1. Put the PDF in `sources/pdf/` as `FTAP-<yyyy>-<mm>_EN-FTA.pdf` and add its original address to `sources/urls.json` under the same key (without `.pdf`).
2. Add one row to `PRIVATE` in `tools/acts_fta.py`: `(key "yyyy-mm", publication month "yyyy-mm", "Month yyyy" (clarifications issued up to), official title)`.
3. If the new file has a topic that is not yet in `PRIVATE_TOPICS`, add it there; then run `python3 tools/parse_guides.py FTAP-<yyyy>-<mm>_EN-FTA`, `qa.py`, `build.py`, check the page, commit and push.

A new compilation becomes a separate act in the sub-folder `FTA Private Clarifications`; the earlier ones stay as they are (newest first). Every legal reference
in the footnotes becomes a link, so the topics of a compilation appear automatically under the articles they cite in Related acts.

## Side panel order

Inside every sub-section of the side panel the acts are sorted by date, newest first; repealed (cancelled) acts always come last in their sub-section
(`sidebar_html` and the Related acts widget in `tools/build.py`).

## Hosting

Cloudflare Workers (static assets), project `uae-tax-app`, connected to this repository and published at https://corp.uaetax.app. `wrangler.jsonc` points the Worker at `public/` and serves `public/404.html` for unknown addresses.

## Weekly check

A scheduled task looks at the official listings once a week (Monday morning, Dubai time) and reports acts that are not yet in
`tools/acts_data.py` or `watch/seen.json`. It only flags; nothing is loaded until the new act is reviewed and added.
The check covers the Law, Cabinet and Ministerial Decisions, FTA Decisions, Guides, Public Clarifications and the compilations of
FTA Private Clarifications (a new or replaced "Summary of FTA Private Clarifications" file is reported).
