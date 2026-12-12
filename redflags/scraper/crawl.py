"""Walk the public promise.lk lists with Selenium and save what is found.

Only public pages are visited: there is no login step anywhere in this file,
and a download that answers with a web page instead of a file is recorded as
"not public" and skipped.

Nothing is interpreted here. Each list page and each notice or award page is
saved as HTML under ``<out>/raw`` and each attachment under
``<out>/documents``; `redflags.scraper.parse` reads those files afterwards, so
parsing can be repeated and improved without visiting the portal again.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

import requests
from selenium.common.exceptions import (
    JavascriptException,
    NoSuchWindowException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from ..util import clean, read_json, safe_name, write_json
from . import parse
from .browser import make_driver

# Marks the main results table and its rows so the saved HTML and the live
# page can be matched row for row.
MARK_ROWS_JS = r"""
const want = arguments[0];
const tables = Array.from(document.querySelectorAll('table')).filter(t => !t.closest('.modal'));
let best = null, bestRows = [];
for (const t of tables) {
  const rows = Array.from(t.querySelectorAll('tr')).filter(tr => {
    if (tr.closest('table') !== t) return false;
    const tds = Array.from(tr.children).filter(c => c.tagName === 'TD');
    return tds.length >= 2 && tr.offsetParent !== null;
  });
  if (rows.length > bestRows.length) { best = t; bestRows = rows; }
}
document.querySelectorAll('[data-rf-main],[data-rf-row],[data-rf-open]').forEach(e => {
  e.removeAttribute('data-rf-main'); e.removeAttribute('data-rf-row'); e.removeAttribute('data-rf-open');
});
if (!best) return [];
best.setAttribute('data-rf-main', '1');
const out = [];
bestRows.forEach((tr, i) => {
  tr.setAttribute('data-rf-row', String(i));
  const clickables = Array.from(tr.querySelectorAll('a,button,input[type=button],input[type=submit],[role=button]'));
  const label = el => (el.innerText || el.value || el.title || el.getAttribute('aria-label') || '').trim().toLowerCase();
  let pick = null;
  for (const w of want) { pick = clickables.find(el => label(el) === w); if (pick) break; }
  if (!pick) for (const w of want) { pick = clickables.find(el => label(el).includes(w)); if (pick) break; }
  if (!pick && clickables.length === 1) pick = clickables[0];
  if (!pick && tr.getAttribute('onclick')) pick = tr;
  let href = '';
  if (pick) {
    pick.setAttribute('data-rf-open', String(i));
    const raw = pick.getAttribute('href') || '';
    if (raw && !raw.startsWith('#') && !raw.toLowerCase().startsWith('javascript')) href = pick.href || '';
  }
  out.push({index: i, text: tr.innerText.replace(/\s+/g, ' ').trim().slice(0, 400), href: href, has_control: !!pick});
});
return out;
"""

FIND_NEXT_JS = r"""
const texts = arguments[0], pageNo = arguments[1];
const disabled = el => {
  for (let e = el, i = 0; e && i < 3; e = e.parentElement, i++) {
    const cls = (e.className && e.className.baseVal !== undefined ? e.className.baseVal : e.className || '') + '';
    if (e.disabled || /\bdisabled\b/i.test(cls) || e.getAttribute('aria-disabled') === 'true') return true;
  }
  return false;
};
const visible = el => el.offsetParent !== null;
const all = Array.from(document.querySelectorAll('a,button,input[type=button],li[role=button],span[role=button]'))
  .filter(el => !el.closest('[data-rf-main]') && !el.closest('.modal') && visible(el));
const label = el => (el.innerText || el.value || '').trim().toLowerCase();
const meta = el => ((el.className && el.className.baseVal === undefined ? el.className : '') + ' ' + (el.id || '') + ' ' +
  (el.getAttribute('rel') || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.title || '')).toLowerCase();
let cands = all.filter(el => texts.includes(label(el)) || /\bnext\b/.test(meta(el)) ||
  (el.parentElement && /\bnext\b/.test(meta(el.parentElement)) && el.parentElement.tagName === 'LI'));
cands = cands.filter(el => !/prev/.test(meta(el)) && !/prev/.test(label(el)));
const live = cands.filter(el => !disabled(el));
if (live.length) return live[0];
if (cands.length) return null;            // a Next control exists but is disabled: last page
const pager = all.filter(el => el.closest('[class*=pagin],[class*=pager],nav'));
const numbered = pager.filter(el => label(el) === String(pageNo + 1) && !disabled(el));
return numbered.length ? numbered[0] : null;
"""

MODAL_JS = r"""
const ms = Array.from(document.querySelectorAll('.modal, [role=dialog], .ui-dialog, .swal2-popup'))
  .filter(m => m.offsetParent !== null || getComputedStyle(m).display !== 'none')
  .filter(m => getComputedStyle(m).visibility !== 'hidden' && m.innerText.trim().length > 0);
return ms.length ? ms[ms.length - 1] : null;
"""

FIND_BY_TEXT_JS = r"""
const texts = arguments[0], root = arguments[1] || document;
const label = el => (el.innerText || el.value || '').trim().toLowerCase();
return Array.from(root.querySelectorAll('a,button,input[type=button],[role=tab],[role=button],li'))
  .filter(el => el.offsetParent !== null && texts.includes(label(el)));
"""

HREFLESS_DOWNLOADS_JS = r"""
const root = arguments[0] || document;
return Array.from(root.querySelectorAll('a,button,input[type=button]')).filter(el => {
  const t = (el.innerText || el.value || el.title || '').toLowerCase();
  const h = (el.getAttribute('href') || '').trim().toLowerCase();
  return t.includes('download') && (!h || h.startsWith('#') || h.startsWith('javascript')) && el.offsetParent !== null;
});
"""


# DataTables writes both "No data available" and "Loading..." into the same
# cell, so the text decides which one it is.
EMPTY_TABLE_JS = r"""
return Array.from(document.querySelectorAll('td.dataTables_empty'))
  .some(td => td.offsetParent !== null && !td.closest('.modal') && !/loading|processing|please wait/i.test(td.innerText));
"""

# Rows of the results table as it is now, so a reload can be recognised by
# those rows leaving the page (DataTables builds new rows for new data).
MARK_STALE_JS = r"""
document.querySelectorAll('tr[data-rf-row]').forEach(tr => tr.setAttribute('data-rf-stale', '1'));
"""

LOADING_JS = r"""
return !!document.querySelector('tr[data-rf-stale]') || !!(window.jQuery && window.jQuery.active) ||
  Array.from(document.querySelectorAll('.dataTables_processing')).some(el => el.offsetParent !== null);
"""

SET_SELECT_JS = r"""
const s = arguments[0];
s.value = arguments[1];
s.dispatchEvent(new Event('change', {bubbles: true}));
"""

SELECTED_TEXT_JS = r"""
const s = arguments[0];
return s.selectedIndex >= 0 ? s.options[s.selectedIndex].textContent : '';
"""

# The 'show N entries' control of a paged table inside ``root``, when that
# table has more than one page.
INNER_PAGED_JS = r"""
const root = arguments[0];
const next = Array.from(root.querySelectorAll('.paginate_button.next, li.next'))
  .find(el => !/\bdisabled\b/.test(el.className));
if (!next) return null;
return Array.from(root.querySelectorAll('select')).find(s => /length/i.test((s.name || '') + (s.id || ''))) || null;
"""

DATATABLE_INFO_JS = r"""
const info = Array.from(document.querySelectorAll('.dataTables_info')).find(el => !el.closest('.modal'));
return info ? info.innerText.trim() : '';
"""


class PortalUnreachable(RuntimeError):
    pass


class Crawler:
    def __init__(self, settings: dict, out_dir: str | Path, headless: bool = True, refresh: bool = False, log=print):
        self.settings = settings
        self.portal = settings["portal"]
        self.cfg = settings["crawl"]
        self.out = Path(out_dir)
        self.raw = self.out / "raw"
        self.docs = self.out / "documents"
        self.tmp_downloads = self.out / "_downloads"
        self.headless = headless
        self.refresh = refresh
        self.log = log
        self.driver = None
        self.delay = float(self.cfg.get("delay_seconds", 2.5))
        self.timeout = int(self.cfg.get("page_timeout_seconds", 45))
        self.stats = {"list_pages": 0, "details": 0, "skipped": 0, "changed": 0, "documents": 0, "errors": 0}

    # -- life cycle ---------------------------------------------------------

    def start(self) -> None:
        self.driver = make_driver(
            self.tmp_downloads, headless=self.headless,
            user_agent=self.cfg.get("user_agent") or "", page_timeout=self.timeout,
        )

    def close(self) -> None:
        if self.driver:
            try:
                self.driver.quit()
            except WebDriverException:
                pass
            self.driver = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()

    # -- small helpers ------------------------------------------------------

    def pause(self, factor: float = 1.0) -> None:
        time.sleep(self.delay * factor * random.uniform(0.8, 1.3))

    def js(self, script: str, *args):
        return self.driver.execute_script(script, *args)

    def wait_until(self, test, timeout: float | None = None, step: float = 0.3) -> bool:
        end = time.time() + (timeout or self.timeout)
        while time.time() < end:
            try:
                if test():
                    return True
            except (WebDriverException, JavascriptException):
                pass
            time.sleep(step)
        return False

    def wait_ready(self) -> None:
        self.wait_until(lambda: self.js("return document.readyState") == "complete", self.timeout)
        # Let scripts that fill tables after load (DataTables, ajax) settle.
        self.wait_until(
            lambda: self.js("return !(window.jQuery && window.jQuery.active)") is True, min(10, self.timeout)
        )
        time.sleep(0.4)

    def get(self, url: str) -> None:
        before = self.driver.current_url
        try:
            self.driver.get(url)
        except TimeoutException:
            # A server that never answers leaves the browser on the page it was
            # already showing (the blank start page on the first visit), so
            # there is nothing to use and the error-page check below cannot see it.
            now = self.driver.current_url
            if now.startswith(("data:", "about:")) or (now == before and now != url):
                raise PortalUnreachable(f"no answer within {self.timeout} seconds (ERR_TIMED_OUT)")
            self.log(f"  page load timed out, using what has loaded: {url}")
        except WebDriverException as exc:
            raise PortalUnreachable(str(exc).splitlines()[0]) from exc
        self.wait_ready()
        body = clean(self.js("return document.body ? document.body.innerText.slice(0, 300) : ''"))
        if re.search(r"this site can.t be reached|ERR_(CONNECTION|TIMED_OUT|NAME_NOT)|took too long to respond", body, re.I):
            raise PortalUnreachable(body[:160])

    def click(self, element) -> None:
        try:
            self.js("arguments[0].scrollIntoView({block: 'center'});", element)
            element.click()
        except WebDriverException:
            self.js("arguments[0].click();", element)

    def rows(self) -> list[dict]:
        wanted = [t.lower() for t in self.portal.get("detail_link_texts", [])]
        return self.js(MARK_ROWS_JS, wanted) or []

    def signature(self) -> str:
        rows = self.rows()
        if not rows:
            return ""
        return f"{len(rows)}|{rows[0]['text'][:120]}|{rows[-1]['text'][:120]}"

    def save_html(self, path: Path, html: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")

    # -- access check -------------------------------------------------------

    def check_access(self) -> None:
        """Raise PortalUnreachable with advice if the portal does not answer."""
        try:
            self.get(self.portal["base_url"])
        except PortalUnreachable as exc:
            raise PortalUnreachable(
                "promise.lk did not answer from this computer.\n"
                f"  Browser said: {exc}\n"
                "  The portal appears to refuse connections from outside Sri Lanka, so run this\n"
                "  from a computer or server on a Sri Lankan network (not through a foreign VPN).\n"
                "  If the site opens in your normal browser on this same computer, run again with --show\n"
                "  to watch what the automated browser sees."
            ) from exc

    # -- list controls ------------------------------------------------------

    def wait_for_list(self) -> bool:
        """Wait until the results table has rows, or says it has none.

        promise.lk fetches a whole list in one request before drawing the
        first page, which can take minutes for the e-procurement list, so the
        limit here is ``list_load_timeout_seconds``, not the page timeout.
        """
        limit = float(self.cfg.get("list_load_timeout_seconds") or 600)
        started = time.time()
        next_note = started + 60

        def loaded() -> bool:
            nonlocal next_note
            if time.time() >= next_note:
                self.log(f"  still waiting for the list ({time.time() - started:.0f} of at most {limit:.0f} seconds)")
                next_note += 60
            if self.js(LOADING_JS):
                return False
            return bool(self.signature()) or bool(self.js(EMPTY_TABLE_JS))

        ok = self.wait_until(loaded, limit, step=1.0)
        took = time.time() - started
        if not ok:
            self.log(f"  the list had not loaded after {limit:.0f} seconds")
        elif took > 15:
            self.log(f"  the list took {took:.0f} seconds to load")
        time.sleep(0.4)
        return ok

    def reload_list(self, action) -> bool:
        """Run ``action`` (a click or a filter change) and wait for the table to be redrawn."""
        self.rows()
        self.js(MARK_STALE_JS)
        action()
        return self.wait_for_list()

    def apply_status(self, status: str) -> str:
        """Set the list's status filter.

        Returns "applied", "absent" (no such control on the page) or "failed"
        (the control was set but the list did not reload).
        """
        want = status.strip().lower()
        for select in self.driver.find_elements(By.TAG_NAME, "select"):
            try:
                # textContent and a script rather than clicking options:
                # promise.lk hides the real <select> behind a select2 widget.
                options = {
                    clean(o.get_attribute("textContent")).lower(): o.get_attribute("value")
                    for o in select.find_elements(By.TAG_NAME, "option")
                }
            except StaleElementReferenceException:
                continue
            if want not in options:
                continue
            if clean(self.js(SELECTED_TEXT_JS, select)).lower() == want:
                return "applied"            # the list already shows this status
            form = self.js("return arguments[0].form", select)
            submit = None
            if form is not None:
                buttons = form.find_elements(
                    By.CSS_SELECTOR, "button[type=submit],input[type=submit],button.btn-primary,button[type=button]"
                )
                submit = next((b for b in buttons if re.search(r"search|filter|submit|go|view|show", (b.text or b.get_attribute("value") or ""), re.I)), None)

            def choose():
                self.js(SET_SELECT_JS, select, options[want])
                if submit is not None:
                    self.click(submit)

            if self.reload_list(choose):
                return "applied"
            self.log(f"  the list did not reload after choosing status {status}")
            return "failed"
        tabs = self.js(FIND_BY_TEXT_JS, [want], None)
        if tabs:
            return "applied" if self.reload_list(lambda: self.click(tabs[0])) else "failed"
        return "absent"

    @staticmethod
    def _best_length(select) -> int | None:
        """The largest page length (at most 100) a 'show N entries' control offers."""
        try:
            name = (select.get_attribute("name") or "") + (select.get_attribute("id") or "")
            values = [o.get_attribute("value") or "" for o in select.find_elements(By.TAG_NAME, "option")]
        except StaleElementReferenceException:
            return None
        numeric = [int(v) for v in values if v.isdigit()]
        if len(numeric) >= 2 and len(numeric) == len([v for v in values if v.lstrip("-").isdigit()]) and (
            "length" in name.lower() or set(numeric) & {10, 25, 50, 100}
        ):
            return max((n for n in numeric if n <= 100), default=None)
        return None

    def maximise_page_length(self) -> None:
        """Ask for the longest page a 'show N entries' control offers (at most 100)."""
        for select in self.driver.find_elements(By.TAG_NAME, "select"):
            if self.js("return !!arguments[0].closest('.modal')", select):
                continue
            best = self._best_length(select)
            if best is None:
                continue
            if select.get_attribute("value") != str(best):
                before = self.signature()
                self.js(SET_SELECT_JS, select, str(best))
                self.wait_until(lambda: self.signature() != before, 30)
                self.wait_ready()
            return

    def expand_inner_tables(self, root) -> None:
        """Show every row of a paged table inside a dialog (an award's lots)."""
        select = self.js(INNER_PAGED_JS, root)
        if select is None:
            return
        best = self._best_length(select)
        if best is None:
            return
        self.js(SET_SELECT_JS, select, str(best))
        if not self.wait_until(lambda: self.js(INNER_PAGED_JS, root) is None, 10):
            self.log(f"    more than {best} rows in a table inside the record; only the first {best} were saved")
        self.wait_ready()

    def go_next(self, page_no: int) -> bool:
        texts = [t.lower() for t in self.portal.get("next_page_texts", [])]
        before = self.signature()
        control = self.js(FIND_NEXT_JS, texts, page_no)
        if control is None:
            return False
        self.click(control)
        changed = self.wait_until(lambda: self.signature() not in ("", before), 20)
        self.wait_ready()
        return changed

    # -- one list -----------------------------------------------------------

    def crawl_list(self, list_id: str, statuses: list[str] | None = None, max_pages: int = 0, max_details: int = 0,
                   stop_after_known: int = 0) -> None:
        """Walk one list and save every record not saved before.

        A saved record is fetched again if its row on the list has changed (a new
        version, a moved closing date, a new status). ``stop_after_known`` ends the
        walk after that many saved, unchanged rows in a row: lists that show the
        newest first need not be walked to the end once the new part has been read.
        After a walk that reached the last page, the keys seen are written to
        ``raw/<list>/seen/<status>.json`` so a later build can tell which open
        notices have left the open list.
        """
        spec = self.portal["lists"][list_id]
        kind = spec["kind"]
        if statuses is None:
            statuses = self.portal.get("statuses", []) if kind == "notice" else [""]
        max_pages = max_pages or int(self.cfg.get("max_pages_per_list") or 0)
        max_details = max_details or int(self.cfg.get("max_details_per_list") or 0)
        done_details = 0
        tried_unfiltered = False

        for status in statuses or [""]:
            self.log(f"[{list_id}] {spec['label']}" + (f", status {status}" if status else ""))
            self.get(spec["url"])
            self.pause(0.5)
            self.wait_for_list()
            label = status or "all"
            applied = self.apply_status(status) if status else "applied"
            if applied == "failed":
                self.stats["errors"] += 1
                continue
            if applied == "absent":
                if tried_unfiltered:
                    continue
                self.log("  no status filter found on this page; reading the list as shown")
                tried_unfiltered, label = True, "all"
            self.maximise_page_length()

            page_no, seen_signatures = 1, set()
            seen_keys: list[str] = []
            complete, known_run = False, 0
            while True:
                sig = self.signature()
                if not sig:
                    self.log("  no table rows found on this page")
                    complete = page_no > 1           # an empty first page is more likely a fault than an empty list
                    break
                if sig in seen_signatures:
                    complete = True
                    break
                seen_signatures.add(sig)
                rows = self.rows()
                html = self.driver.page_source
                self.save_html(self.raw / list_id / "list" / f"{safe_name(label)}_p{page_no:04d}.html", html)
                self.stats["list_pages"] += 1
                parsed = {r.get("_row_index"): r for r in parse.parse_list(html, self.driver.current_url)}
                self.log(f"  page {page_no}: {len(rows)} rows")

                for row in rows:
                    if max_details and done_details >= max_details:
                        break
                    list_row = parsed.get(row["index"], {})
                    key = list_row.get("_key") or parse.find_ref(row["text"]) or hashlib.sha1(row["text"].encode()).hexdigest()[:16]
                    seen_keys.append(key)
                    meta_path = self.raw / list_id / "detail" / f"{safe_name(key)}.json"
                    list_row = {k: v for k, v in list_row.items() if k != "_row_index"}
                    list_row["_status"] = status
                    if meta_path.exists() and not self.refresh:
                        changed = self.row_changes(meta_path, list_row) if self.cfg.get("refetch_changed", True) else []
                        if not changed:
                            self.stats["skipped"] += 1
                            known_run += 1
                            if stop_after_known and known_run >= stop_after_known:
                                break
                            continue
                        self.log(f"    {key}: changed on the portal ({', '.join(changed)}); fetching again")
                        self.stats["changed"] += 1
                    known_run = 0
                    try:
                        self.fetch_detail(list_id, kind, key, row, list_row, label, page_no)
                        done_details += 1
                    except PortalUnreachable:
                        raise
                    except Exception as exc:  # keep the crawl alive past one bad row
                        self.stats["errors"] += 1
                        self.log(f"    ! {key}: {type(exc).__name__}: {str(exc).splitlines()[0][:160]}")
                        self.recover_list(spec["url"], status, page_no)

                if max_details and done_details >= max_details:
                    self.log(f"  stopped at the limit of {max_details} records")
                    return
                if stop_after_known and known_run >= stop_after_known:
                    self.log(f"  stopped after {known_run} records in a row that were already saved")
                    break
                if max_pages and page_no >= max_pages:
                    break
                self.pause()
                if not self.go_next(page_no):
                    complete = True
                    break
                page_no += 1
            if complete and label != "all":
                write_json(self.raw / list_id / "seen" / f"{safe_name(label)}.json", {
                    "walked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "keys": seen_keys})

    # Columns whose change on a list row does not mean the record changed.
    IGNORED_ROW_FIELDS = {"action", "_links", "_row_index", "_key"}

    def row_changes(self, meta_path: Path, list_row: dict) -> list[str]:
        """Names of the list columns that differ from when the record was saved."""
        saved = read_json(meta_path) or {}
        before = saved.get("list_row") or {}
        if not before:
            return []
        changed = []
        for name in sorted(set(before) | set(list_row)):
            if name.lower() in self.IGNORED_ROW_FIELDS:
                continue
            old, new = clean(before.get(name)), clean(list_row.get(name))
            if name == "_status":
                old = old or clean(saved.get("status"))
                if old and new and old != new:
                    changed.append(f"status {old} -> {new}")
            elif old != new and new:
                changed.append(name)
        return changed

    def recover_list(self, url: str, status: str, page_no: int) -> None:
        """Return to page ``page_no`` of a list after losing our place."""
        try:
            handles = self.driver.window_handles
            for extra in handles[1:]:
                self.driver.switch_to.window(extra)
                self.driver.close()
            self.driver.switch_to.window(handles[0])
        except (NoSuchWindowException, WebDriverException):
            pass
        self.get(url)
        self.wait_for_list()
        if status:
            self.apply_status(status)
        self.maximise_page_length()
        for n in range(1, page_no):
            if not self.go_next(n):
                break

    # -- one notice or award ------------------------------------------------

    def fetch_detail(self, list_id: str, kind: str, key: str, row: dict, list_row: dict, label: str, page_no: int) -> None:
        driver = self.driver
        base_dir = self.raw / list_id / "detail"
        meta = {
            "key": key, "list": list_id, "kind": kind, "status": list_row.get("_status") or "",
            "list_row": list_row, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "url": "", "opened_as": "", "documents": [],
        }
        before = read_json(base_dir / f"{safe_name(key)}.json")
        if before:   # fetched again because its list row changed: keep a short trail
            meta["history"] = (before.get("history") or []) + [{
                "fetched_at": before.get("fetched_at"), "status": before.get("status"),
                "list_row": {k: v for k, v in (before.get("list_row") or {}).items() if not k.startswith("_")}}]
        if not row["has_control"]:
            meta["opened_as"] = "list-row-only"
            write_json(base_dir / f"{safe_name(key)}.json", meta)
            return

        self.pause()
        list_handle = driver.current_window_handle
        list_url = driver.current_url
        handles_before = set(driver.window_handles)

        if row["href"]:
            driver.switch_to.new_window("tab")
            try:
                self.get(row["href"])
                meta["opened_as"] = "link"
                self.capture(list_id, key, meta, None)
            finally:
                driver.close()
                driver.switch_to.window(list_handle)
        else:
            control = driver.find_element(By.CSS_SELECTOR, f'[data-rf-open="{row["index"]}"]')
            sig_before = self.signature()
            self.click(control)

            def opened():
                return (
                    set(driver.window_handles) != handles_before
                    or driver.current_url != list_url
                    or self.js(MODAL_JS) is not None
                )

            self.wait_until(opened, 15)
            new_handles = set(driver.window_handles) - handles_before
            if new_handles:
                driver.switch_to.window(new_handles.pop())
                try:
                    self.wait_ready()
                    meta["opened_as"] = "new-window"
                    self.capture(list_id, key, meta, None)
                finally:
                    driver.close()
                    driver.switch_to.window(list_handle)
            elif driver.current_url != list_url:
                self.wait_ready()
                meta["opened_as"] = "same-tab"
                self.capture(list_id, key, meta, None)
                driver.back()
                self.wait_ready()
                if self.signature() != sig_before:
                    self.recover_list(list_url, list_row.get("_status") or "", page_no)
            else:
                modal = self.js(MODAL_JS)
                if modal is None:
                    meta["opened_as"] = "list-row-only"
                    self.log(f"    ? {key}: clicking the row control opened nothing")
                else:
                    self.wait_ready()
                    meta["opened_as"] = "modal"
                    self.capture(list_id, key, meta, modal)
                    self.close_modal(modal)

        write_json(base_dir / f"{safe_name(key)}.json", meta)
        self.stats["details"] += 1
        self.log(f"    {key}: saved ({meta['opened_as']}, {len(meta['documents'])} documents)")

    def close_modal(self, modal) -> None:
        try:
            closers = modal.find_elements(
                By.CSS_SELECTOR, "[data-dismiss=modal],[data-bs-dismiss=modal],.close,.btn-close,.ui-dialog-titlebar-close"
            )
            visible = [c for c in closers if c.is_displayed()]
            if visible:
                self.click(visible[-1])
            else:
                self.driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
        except WebDriverException:
            pass
        self.wait_until(lambda: self.js(MODAL_JS) is None, 6)
        time.sleep(0.3)

    def capture(self, list_id: str, key: str, meta: dict, root) -> None:
        """Save the open notice or award (the whole page, or just a dialog)."""
        driver = self.driver
        expand = [t.lower() for t in self.portal.get("expand_texts", [])]
        if expand:
            for element in self.js(FIND_BY_TEXT_JS, expand, root) or []:
                try:
                    self.click(element)
                    self.wait_ready()
                except WebDriverException:
                    pass
        meta["url"] = driver.current_url
        if root is not None:
            self.expand_inner_tables(root)
            inner = self.js("return arguments[0].outerHTML", root)
            html = f"<html><head><meta charset='utf-8'><base href='{driver.current_url}'></head><body>{inner}</body></html>"
        else:
            html = driver.page_source
        self.save_html(self.raw / list_id / "detail" / f"{safe_name(key)}.html", html)
        if self.cfg.get("download_documents", True):
            meta["documents"] = self.download_documents(key, html, driver.current_url, root)

    # -- attachments --------------------------------------------------------

    def session(self) -> requests.Session:
        session = requests.Session()
        for cookie in self.driver.get_cookies():
            session.cookies.set(cookie["name"], cookie["value"], domain=cookie.get("domain"), path=cookie.get("path", "/"))
        session.headers["User-Agent"] = self.js("return navigator.userAgent")
        return session

    def download_documents(self, key: str, html: str, page_url: str, root) -> list[dict]:
        folder = self.docs / safe_name(key)
        results = []
        links = parse.find_documents(parse.soup_of(html), page_url)
        session = self.session() if links else None
        limit = int(self.cfg.get("max_document_mb", 60)) * 1024 * 1024
        for i, doc in enumerate(links, 1):
            entry = {"name": doc["name"], "url": doc["url"], "status": "", "file": "", "bytes": 0, "sha256": "", "content_type": ""}
            try:
                time.sleep(self.delay * 0.5)
                # A form-made document is fetched by sending the form, as its button would.
                if doc.get("method") == "post":
                    request = session.post(doc["url"], data=doc.get("form") or {}, headers={"Referer": page_url},
                                           stream=True, timeout=self.timeout)
                else:
                    query = doc.get("form") if doc.get("form") is not None and doc.get("method") == "get" else None
                    request = session.get(doc["url"], params=query, headers={"Referer": page_url}, stream=True, timeout=self.timeout)
                with request as resp:
                    entry["content_type"] = resp.headers.get("Content-Type", "")
                    if resp.status_code != 200:
                        entry["status"] = f"http {resp.status_code}"
                    elif "text/html" in entry["content_type"].lower() and not re.search(r"\.html?($|\?)", doc["url"], re.I) and (
                        not doc.get("method") or self._looks_like_login(resp)
                    ):
                        # A link to a file that answers with a web page is a login wall. A
                        # form-made document may itself be a web page (a printable notice).
                        entry["status"] = "not public (the link returned a web page, not a file)"
                    else:
                        name = self._filename(resp, doc, i)
                        folder.mkdir(parents=True, exist_ok=True)
                        target = folder / name
                        digest, size = hashlib.sha256(), 0
                        with open(target, "wb") as fh:
                            for chunk in resp.iter_content(65536):
                                size += len(chunk)
                                if size > limit:
                                    break
                                digest.update(chunk)
                                fh.write(chunk)
                        if size > limit:
                            target.unlink(missing_ok=True)
                            entry["status"] = "skipped (larger than max_document_mb)"
                        else:
                            entry.update(status="ok", file=target.relative_to(self.out).as_posix(), bytes=size, sha256=digest.hexdigest())
                            self.stats["documents"] += 1
            except requests.RequestException as exc:
                entry["status"] = f"error: {type(exc).__name__}"
            results.append(entry)

        # Download buttons with no address of their own: click and collect the file.
        try:
            buttons = self.js(HREFLESS_DOWNLOADS_JS, root) or []
        except WebDriverException:
            buttons = []
        for j, button in enumerate(buttons, len(links) + 1):
            try:
                around = self.js("const r = arguments[0].closest('tr,li') || arguments[0].parentElement; return r ? r.innerText : '';", button)
            except WebDriverException:
                around = ""
            label = re.sub(r"\(?\bdownload\b\)?", "", clean(around), flags=re.I).strip(" -:|") or "Document"
            entry = {"name": label[:200], "url": "", "status": "", "file": "", "bytes": 0, "sha256": "", "content_type": ""}
            before = set(self.tmp_downloads.glob("*"))
            try:
                self.click(button)
            except WebDriverException:
                entry["status"] = "error: could not click"
                results.append(entry)
                continue

            def arrived():
                # Chrome writes to a temporary name first; wait for the final file.
                return sorted(
                    p for p in set(self.tmp_downloads.glob("*")) - before
                    if not p.name.startswith((".", "org.chromium")) and not p.name.endswith((".crdownload", ".tmp"))
                )

            if self.wait_until(lambda: bool(arrived()), 40, 0.5):
                time.sleep(0.5)
                source = arrived()[0]
                folder.mkdir(parents=True, exist_ok=True)
                target = folder / f"{j:02d}_{safe_name(source.name)}"
                source.replace(target)
                entry.update(status="ok", file=target.relative_to(self.out).as_posix(), bytes=target.stat().st_size,
                             sha256=hashlib.sha256(target.read_bytes()).hexdigest())
                self.stats["documents"] += 1
            else:
                entry["status"] = "no file arrived after clicking"
            results.append(entry)
        return results

    @staticmethod
    def _looks_like_login(resp) -> bool:
        """Read a web-page answer (kept for saving) and say whether it asks for a login."""
        body = resp.content[:2_000_000]       # requests keeps it, so it can still be saved afterwards
        return bool(re.search(rb"type\s*=\s*[\"']?password|please\s+log\s*in|sign\s+in\s+to", body, re.I))

    @staticmethod
    def _filename(resp, doc: dict, index: int) -> str:
        name = ""
        disposition = resp.headers.get("Content-Disposition", "")
        m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", disposition, re.I)
        if m:
            name = unquote(m.group(1))
        if not name:
            name = unquote(Path(urlparse(doc["url"]).path).name)
        if not name or "." not in name:
            ext = {"application/pdf": ".pdf", "application/msword": ".doc", "application/zip": ".zip", "text/html": ".html"}.get(
                resp.headers.get("Content-Type", "").split(";")[0].strip().lower(), ""
            )
            if "wordprocessingml" in resp.headers.get("Content-Type", ""):
                ext = ".docx"
            name = (safe_name(doc["name"], 60) or "document") + ext
        return f"{index:02d}_{safe_name(name)}"

    # -- probe --------------------------------------------------------------

    def probe(self) -> Path:
        """Save one page of each list and one record from each, plus a report.

        The report describes what the pages are made of, so the scraper can be
        tuned to the real portal without anyone reading HTML by hand. Notice
        lists are also switched to their second status (Closed), to check the
        status filter and to sample an older record.
        """
        folder = self.out / "probe"
        folder.mkdir(parents=True, exist_ok=True)
        report = [f"promise.lk probe, {datetime.now().isoformat(timespec='seconds')}", ""]
        try:
            robots = requests.get(self.portal["base_url"].rstrip("/") + "/robots.txt", timeout=20)
            (folder / "robots.txt").write_text(robots.text[:20000], encoding="utf-8")
            report += [f"robots.txt: HTTP {robots.status_code}", robots.text[:1500], ""]
        except requests.RequestException as exc:
            report += [f"robots.txt: could not be fetched ({type(exc).__name__})", ""]

        loader_saved = False
        lists = list(self.portal["lists"].items())
        for number, (list_id, spec) in enumerate(lists, 1):
            report += ["=" * 70, f"LIST {list_id}: {spec['url']}", "=" * 70]
            self.log(f"[{number}/{len(lists)}] {spec['label']}: opening the list")
            try:
                self.get(spec["url"])
                self.pause(0.5)
                self.log("  waiting for the table to fill (this can take several minutes)")
                started = time.time()
                loaded = self.wait_for_list()
                info = self.js(DATATABLE_INFO_JS) or "(nothing)"
                report.append(f"table {'loaded' if loaded else 'had NOT loaded'} after {time.time() - started:.0f} seconds"
                              f"; table says: {info}")
                self.log(f"  table {'loaded' if loaded else 'did NOT load'} after {time.time() - started:.0f} seconds"
                         + (f": {info}" if info != "(nothing)" else ""))
                if not loader_saved:
                    loader = self.js("return typeof makeLoader === 'function' ? makeLoader.toString() : ''") or ""
                    if loader:
                        (folder / "list_loader.js").write_text(loader, encoding="utf-8")
                        loader_saved = True
                html = self.driver.page_source
                self.save_html(folder / f"{list_id}_list.html", html)
                report += [f"final address: {self.driver.current_url}", parse.describe_page(html), ""]
                self._probe_record(folder, list_id, spec, "", report)

                statuses = self.portal.get("statuses", []) if spec["kind"] == "notice" else []
                for status in statuses[1:2]:
                    report += ["-" * 70, f"status filter: {status}"]
                    self.log(f"  switching the list to {status} (often the slowest step)")
                    started = time.time()
                    result = self.apply_status(status)
                    info = self.js(DATATABLE_INFO_JS) or "(nothing)"
                    report.append(f"filter {result} after {time.time() - started:.0f} seconds; table says: {info}")
                    self.log(f"  filter {result} after {time.time() - started:.0f} seconds" + (f": {info}" if info != "(nothing)" else ""))
                    if result == "applied":
                        self.save_html(folder / f"{list_id}_{safe_name(status.lower())}_list.html", self.driver.page_source)
                        self._probe_record(folder, list_id, spec, status.lower(), report)
            except PortalUnreachable as exc:
                report += [f"UNREACHABLE: {exc}", ""]
                self.log(f"  could not reach this list: {exc}")
            except Exception as exc:
                report += [f"ERROR: {type(exc).__name__}: {exc}", ""]
                self.log(f"  error on this list: {type(exc).__name__}: {str(exc).splitlines()[0][:160] if str(exc) else ''}")
        self.log("Writing the report")
        path = folder / "report.txt"
        path.write_text("\n".join(report), encoding="utf-8")
        return path

    def _probe_record(self, folder: Path, list_id: str, spec: dict, suffix: str, report: list[str]) -> None:
        """Open the first row of the list on screen and describe the record."""
        rows = self.rows()
        report.append(f"rows the scraper can see: {len(rows)}")
        target = next((r for r in rows if r["has_control"]), None)
        if target is None:
            report += ["no control found to open a record from a row", ""]
            return
        report.append(f"opening first row: {target['text'][:200]}")
        self.log(f"  opening the first {suffix + ' ' if suffix else ''}record on the list")
        key = "first" + (f"_{suffix}" if suffix else "")
        saved = self.cfg.get("download_documents", True)
        self.cfg["download_documents"] = False
        try:
            self.fetch_detail("_probe_" + list_id, spec["kind"], key, target, {}, "probe", 1)
        finally:
            self.cfg["download_documents"] = saved
        detail_dir = self.raw / ("_probe_" + list_id) / "detail"
        detail_html = detail_dir / f"{key}.html"
        detail_meta = detail_dir / f"{key}.json"
        meta = json.loads(detail_meta.read_text(encoding="utf-8")) if detail_meta.exists() else {}
        report.append(f"record opened as: {meta.get('opened_as')}  address: {meta.get('url')}")
        if detail_html.exists():
            text = detail_html.read_text(encoding="utf-8")
            name = f"{list_id}_{suffix}_detail.html" if suffix else f"{list_id}_detail.html"
            self.save_html(folder / name, text)
            report += [parse.describe_page(text), ""]
