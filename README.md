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
| Every night | `python -m redflags daily` | Walks the notices that are open now, fetches new awards, builds with AI reading, publishes the dashboard |
| Publish | `python -m redflags publish` | Puts the dashboard on GitHub Pages |
| Report | `python -m redflags report` | Pushes logs, records and AI readings to the `run-reports` branch, for checking a run from elsewhere |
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
| `--stop-after-known N` | Stop a list after N records in a row that were already saved (the awards list shows the newest first) |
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

A record already saved is fetched again when its row on the list has changed
(a new version, a moved closing date, a new status); the old row is kept in
its `.json` note under `history`.

## Only the open notices, every night

The portal lists about 1,400 open notices at a time, against more than 120,000
closed ones. To follow the open ones only:

```
py -m redflags scrape --lists eproc manual --status Active
py -m redflags scrape --lists awards --max-pages 100
py -m redflags build
```

The first command takes a few hours the first time. The second collects the
latest 1,000 awards, which the flags that compare buyers and categories need.

After that, `py -m redflags daily` does the nightly update in one go:

1. walks the open (Active) e-procurement and manual lists, saving new notices
   and fetching again any whose row changed;
2. walks the awards list from the newest until 30 awards in a row are ones
   already saved (`daily:` in the settings);
3. builds, with the AI reading below;
4. publishes the dashboard to GitHub Pages (skip with `--no-publish`);
5. pushes a run report to the `run-reports` branch (below).

`scripts\daily.bat` also runs `git pull` first, so code changes pushed to
the branch this folder follows are picked up the next night without anyone
touching the computer. **Anything pushed to that branch runs on this computer
the next night.** Delete the `git pull` line to stop that.

A notice saved while open that is missing from the latest complete walk of
the open list is shown as Closed, with a note saying when it left the list.

### Run it automatically (Windows Task Scheduler)

`scripts\daily.bat` runs the nightly job and writes a log to `logs\`.

1. Open **Task Scheduler** and choose **Create Basic Task**.
2. Name it `promise.lk red flags`, choose **Daily**, and a time when the
   computer is on (for example 01:00).
3. Choose **Start a program**, browse to `scripts\daily.bat` in this folder,
   and set **Start in** to this folder (for example
   `C:\redflags\Government-Procurement-Review`).
4. Finish, then open the task's **Properties**: tick **Run whether user is
   logged on or not**, and on **Conditions** untick **Start the task only if
   the computer is on AC power** for a laptop.

Check `logs\` the next morning. The computer has to be on and on a Sri Lankan
network at that time.

### Checking a run from elsewhere

After each nightly run the job replaces the `run-reports` branch with one
commit holding:

- the last 14 nightly logs;
- `data/notices.json`, `data/awards.json` and `data/flags.json`;
- the AI readings (`data/ai/`), including each reply as the model gave it;
- the probe report, if there is one;
- `summary.json`: how many procurements, how many flagged, by flag.

Bidding documents and saved portal pages stay on the computer. Anything that
looks like an API key is removed before the push. Because this repository is
public, so is this branch; everything in it comes from public portal pages.

To look at the latest report from any computer:

```
git fetch origin run-reports
git show origin/run-reports:summary.json
```

`py -m redflags report` pushes a report by hand, for example after a `probe`
or a manual `scrape`. Set `publish: push_reports: false` to stop the pushes.

### AI reading of the documents

Keyword search misses sections that are worded differently, and cannot read
scanned PDFs. So `build` also has a language model read every notice's
documents. It is set under `ai:` in `config/settings.yaml`; the default is
Qwen4-35B-A3B through [OpenRouter](https://openrouter.ai).

The model only finds things; the flag rules still decide every flag:

- every finding must quote the document, and a finding whose quote is not in
  the document's text is dropped (the log says how many);
- a required section counts as present if either the keyword search or the
  model found it, so the model can never remove a section and hide a red flag;
- for values such as the fee or bid validity, the model's checked finding is
  used in place of the keyword one;
- scanned PDFs are sent as page pictures (the first 12 pages); findings from
  them cannot be checked against text and say so on the dashboard;
- each notice is read once, and again only when its documents change
  (readings are kept in `data/ai/`).

To switch it on, create an OpenRouter account, add credit, create a key, and
save it on the computer that runs the job (Command Prompt, once):

```
setx OPENROUTER_API_KEY "the-key-you-were-given"
```

Close and reopen Command Prompt afterwards. The key is never written into the
code or the settings. Reading all open notices once costs a few dollars at
current prices; each night after that, cents. To use Qwen Cloud or a model
running on this computer with Ollama instead, change `base_url`, `model` and
`api_key_env` (examples are in the settings file). `--no-ai` builds without it.

The documents are public, but they are sent to the AI service to be read.

### The dashboard on GitHub Pages

`py -m redflags publish` (and `daily`) push the dashboard to the `gh-pages`
branch of this repository, replacing the previous copy. Once, in the
repository on GitHub: **Settings → Pages → Build and deployment → Deploy from
a branch**, branch `gh-pages`, folder `/ (root)`. The page is then at
`https://veriteit.github.io/Government-Procurement-Review/`.

Pushing uses this computer's git sign-in; on Windows, Git Credential Manager
asks once the first time. **The page is public.** It names procuring entities
and suppliers beside red flags, and carries the warning that the limits are
provisional until `thresholds.provisional` is set to `false`.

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
- **Without the AI reading, scanned documents are not read** and keyword
  search works in English only. With it, scans (first 12 pages) and Sinhala
  and Tamil documents are read, but how well Qwen reads Sinhala and Tamil has
  not yet been checked on real notices.
- **Facts taken from documents can be wrong.** They are found by pattern
  matching or by the AI reading, and each one carries the sentence it came
  from so that it can be checked.
- **The dashboard is a single file** rebuilt on each run. There is no server
  and no accounts; earlier list rows of a changed notice are kept in its saved
  note but not shown.
- Check the portal's terms of use and `robots.txt` (saved by `probe`) before a
  full crawl, and keep the pace slow.

## Tests

```
python -m pytest
```

The scraper test starts the stand-in portal and drives Chrome through it; it
is skipped if Chrome cannot be started. The AI tests use a stand-in model
service (`tests/fake_llm.py`), so they need no key and cost nothing. Set `CHROMEDRIVER` and `CHROME_BINARY`
to point at specific executables if needed.

## Layout

```
config/settings.yaml        portal addresses, pacing, methods, limits
redflags/scraper/           Selenium crawler and the page parser
redflags/documents.py       text and facts from bidding documents (keyword search)
redflags/ai.py              AI reading of the documents, with quote checks
redflags/publish.py         puts the dashboard on GitHub Pages
scripts/daily.bat           the nightly job, for Windows Task Scheduler
redflags/flags/             flag catalogue and rules
redflags/pipeline.py        saved pages -> records -> flags -> dashboard
dashboard/template.html     the dashboard page
sample_data/                the sample set and the script that builds it
tests/                      tests and the stand-in portal
```
