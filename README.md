# Procurement red-flag tracker for promise.lk

Collects public procurement notices and awards from Sri Lanka's e-Government
Procurement portal ([promise.lk](https://promise.lk)), reads the bidding
documents attached to them, checks each procurement against a set of red
flags, and builds a dashboard of the ones that deserve a question.

It is meant for companies, advocacy groups and civil-society organisations
that want to query a notice or an award and ask the procuring entity to
explain it. **A red flag is a reason to ask, not proof of wrongdoing.**

This is a first working version. Read [What is not done yet](#what-is-not-done-yet)
before relying on it.

## What it does

| Step | Command | What happens |
|---|---|---|
| Look | `python -m redflags probe` | Opens each public list once, saves the pages and writes a report on how they are built |
| Collect | `python -m redflags scrape` | Walks the e-procurement list, the manual notices list and the awards list with Selenium, saves every notice and award page, and downloads the bidding documents that are public |
| Build | `python -m redflags build` | Reads the saved pages and documents, works out the red flags, writes `dashboard/dist/index.html` |
| Both | `python -m redflags run` | Collect, then build |
| Preview | `python -m redflags demo` | Builds the dashboard from the bundled sample data, no portal needed |

Only public pages are used. Nothing logs in, and a document link that answers
with a login page is recorded as "not public" and left alone.

## See it now, without the portal

```
pip install -r requirements.txt
python -m redflags demo
```

Then open `dashboard/dist/index.html` in a browser. The sample data holds one
real procurement (the national identity card stock tender, notice
2025092255182 and award AW14165) and 55 invented ones, marked DEMO, with
fictional organisations, so that every flag has something to show.

## Running it against promise.lk

**The portal has to be reached from a Sri Lankan network.** From cloud servers
overseas every connection to promise.lk is dropped, so the scraper must run on
an office computer in Sri Lanka or on a server hosted there. A foreign VPN
will not work.

You need Python 3.10 or newer and Google Chrome. Selenium downloads the
matching browser driver by itself the first time it runs.

Windows (Command Prompt, in the folder where this repository was downloaded):

```
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

py -m redflags probe
py -m redflags scrape --limit 20
py -m redflags build
```

macOS or Linux:

```
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python -m redflags probe
python -m redflags scrape --limit 20
python -m redflags build
```

Do these in order the first time:

1. **`probe`** visits each list once and writes `data/probe/report.txt` plus
   the saved pages beside it. The scraper was written without sight of the
   live portal, so this report is how it gets tuned: send the `data/probe`
   folder back to whoever maintains the code.
2. **`scrape --limit 20`** collects 20 records from each list as a trial.
   Check `data/notices.json` and `data/awards.json` after `build`.
3. **`scrape`** with no limit collects everything. It can be stopped with
   Ctrl+C and started again; records already saved are skipped. The portal
   holds over 100,000 notices, so a full first run takes days at the default
   pace of one page every 2.5 seconds. Use `--lists` and `--status` to take it
   in parts, for example `--lists manual awards --status Active`.

Useful options for `scrape` and `run`:

| Option | Meaning |
|---|---|
| `--lists eproc manual awards` | Which lists to walk (default: all three) |
| `--status Active Closed` | Which notice statuses to walk (default: both) |
| `--limit N` | Stop each list after N new records |
| `--max-pages N` | Stop each list after N pages |
| `--no-documents` | Skip downloading bidding documents |
| `--refresh` | Fetch records again even if already saved |
| `--show` | Show the browser window, to watch what it does |
| `--delay 4` | Seconds to wait between pages (default 2.5; do not go lower) |

Everything collected goes under `data/`, which is not committed to git:

```
data/raw/<list>/list/      every list page, as HTML
data/raw/<list>/detail/    every notice or award page, as HTML, with a .json note beside it
data/documents/<ref>/      the bidding documents for each notice
data/notices.json          notices as records
data/awards.json           awards as records
data/flags.json            every procurement with its flags and evidence
```

Because the raw pages are kept, `build` can be run again after the parser or
the flag limits change, without visiting the portal.

## The red flags

Flag numbers and names follow the Open Contracting Partnership's
[Red flags in public procurement](https://www.open-contracting.org/resources/red-flags-in-public-procurement-a-guide-to-using-data-to-detect-and-mitigate-risks/)
guide (2024), which lists 73. A field review of promise.lk found 23 that its
public data can support: 12 from fields shown on the portal and 11 more from
the attached bidding documents. The other 50 need data the portal does not
publish, such as individual bids, contracts and payments.

This version works out 15 of the 23 and gathers the evidence for one more:

| Flag | Name | Data | Status |
|---|---|---|---|
| R003 | The submission period is too short | portal | worked out |
| R006 | Unreasonable prequalification requirements | portal, documents | evidence gathered for a person to judge |
| R013 | High use of non competitive methods | portal | worked out |
| R014 | Short time between tender advertising and bid opening | portal | worked out |
| R018 | Single bid received | portal | worked out |
| R019 | Low number of bidders for item category | portal | worked out |
| R040 | High share of buyer's contracts | portal | worked out |
| R045 | Bidder is not listed in business registries | portal | not yet: needs a company register lookup |
| R046 | Bidder is debarred or on sanctions list | portal | worked out once `config/debarred_suppliers.csv` is filled in |
| R049 | Direct awards below threshold | portal | worked out |
| R061 | Decision period extremely short | portal | worked out |
| R062 | Decision period extremely long | portal | worked out |
| R002 | Manipulation of procurement thresholds | documents | not yet: needs estimated values |
| R004 | Failure to adequately advertise the request for bids | documents | worked out |
| R005 | Key tender information and documents are not available | documents | worked out |
| R007 | Unreasonable technical specifications | documents | not yet: needs text comparison across tenders |
| R008 | Unreasonable participation fees | documents | worked out |
| R011 | Splitting purchases to avoid procurement thresholds | documents | worked out, using similar titles as a stand-in for values |
| R016 | Tender value is higher or lower than average | documents | not yet: needs estimated values |
| R021 | High use of discretionary evaluation criteria | documents | worked out |
| R039 | Unanswered bidder questions | documents | not possible: clarifications are not published |
| R043 | Bidder has same contact information as project official | documents | not possible: bidder contacts are not published |
| R047 | Supplier is not traceable on the web | documents | not yet: needs a web search step |

For every procurement each flag ends as one of: **red flag**, **needs a human
read**, **clear**, **no data** (a field the rule needs was not published) or
**not applicable**. The dashboard shows the evidence behind each flag and a
question to put to the procuring entity.

Definitions, reasons and questions are in `redflags/flags/catalogue.py`; the
rules are in `redflags/flags/engine.py`.

## Limits: set these before using any finding

`config/settings.yaml` holds every number the flags depend on: the minimum
bidding period for each procurement method, the highest acceptable fee for
bidding documents, what counts as an extremely short or long decision, the
value above which competition is required, and so on.

**The values shipped here are placeholders.** They must be replaced with the
figures from the Procurement Guidelines 2024 and the Procurement Manual. Until
`thresholds.provisional` is set to `false` the dashboard carries a warning.

The same file maps the portal's procurement method names to a class (open,
limited, direct). Add a pattern there when the portal uses a name that is not
recognised.

## What is not done yet

- **The scraper has only been probed against the live portal, not run in
  full.** It was built against a stand-in site (`tests/mock_portal.py`), then
  adjusted after a first `probe` in December 2026: lists that take a long time
  to fill, the status filter, and the award pop-up's table of lots. A trial
  `scrape --limit 20` is the next check. It finds tables by their headings and
  fields by their labels rather than by fixed positions.
- **Scanned documents are not read.** A PDF with no text layer is marked as
  needing OCR and its flags stay at "no data".
- **Documents are read in English only.**
- **Facts taken from documents can be wrong.** They are found by pattern
  matching, and each one carries the sentence it came from so that it can be
  checked.
- **The dashboard is a single file** rebuilt on each run. There is no server,
  no accounts and no history of changes to a notice.
- Check the portal's terms of use and `robots.txt` (saved by `probe`) before a
  full crawl, and keep the pace slow.

## Tests

```
python -m pytest
```

The scraper test starts the stand-in portal and drives Chrome through it; it
is skipped if Chrome cannot be started. Set `CHROMEDRIVER` and `CHROME_BINARY`
to point at specific executables if needed.

## Layout

```
config/settings.yaml        portal addresses, pacing, methods, limits
redflags/scraper/           Selenium crawler and the page parser
redflags/documents.py       text and facts from bidding documents
redflags/flags/             flag catalogue and rules
redflags/pipeline.py        saved pages -> records -> flags -> dashboard
dashboard/template.html     the dashboard page
sample_data/                the sample set and the script that builds it
tests/                      tests and the stand-in portal
```
