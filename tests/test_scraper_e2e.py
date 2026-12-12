"""Drive the real Selenium scraper against the stand-in portal in mock_portal.py."""

import copy

import pytest

import mock_portal
from redflags import pipeline
from redflags.flags import engine
from redflags.util import load_settings


@pytest.fixture(scope="module")
def scraped(tmp_path_factory):
    from selenium.common.exceptions import WebDriverException

    from redflags.scraper.crawl import Crawler

    out = tmp_path_factory.mktemp("scrape")
    server, base = mock_portal.start()
    settings = mock_portal.settings_for(base, copy.deepcopy(load_settings()))
    crawler = Crawler(settings, out, log=lambda *a: None)
    try:
        crawler.start()
    except WebDriverException as exc:
        pytest.skip(f"Chrome could not be started here: {str(exc).splitlines()[0]}")
    try:
        crawler.check_access()
        for list_id in ("eproc", "manual", "awards"):
            crawler.crawl_list(list_id)
        stats = dict(crawler.stats)
        crawler.crawl_list("eproc")            # second pass must skip everything already saved
        resumed = dict(crawler.stats)
    finally:
        crawler.close()
        server.shutdown()
    notices, awards = pipeline.build_records(out, settings, log=lambda *a: None)
    notices = pipeline.read_documents(out, notices, log=lambda *a: None)
    return {"out": out, "settings": settings, "stats": stats, "resumed": resumed, "notices": notices, "awards": awards}


def test_every_record_is_collected_across_pages_and_statuses(scraped):
    assert scraped["stats"]["details"] == len(mock_portal.EPROC) + len(mock_portal.MANUAL) + len(mock_portal.AWARDS)
    assert scraped["stats"]["errors"] == 0
    assert {n["ref"] for n in scraped["notices"]} == {n["ref"] for n in mock_portal.EPROC + mock_portal.MANUAL}
    assert {a["ref"] for a in scraped["awards"]} == {a["ref"] for a in mock_portal.AWARDS}


def test_resume_skips_saved_records(scraped):
    assert scraped["resumed"]["details"] == scraped["stats"]["details"]
    assert scraped["resumed"]["skipped"] == len(mock_portal.EPROC)


def test_notice_opened_in_a_popup_is_parsed(scraped):
    n = next(n for n in scraped["notices"] if n["ref"] == "2026030955002")
    assert n["status"] == "Closed" and n["notice_type"] == "manual"
    assert n["procuring_entity"] == "Demo Urban Water Board (fictional)"
    assert n["procurement_method"] == "ICB Single Stage Two Envelope"
    assert n["start"] == "2026-03-09 10:00" and n["closing"] == "2026-04-27 14:00"
    assert [d["status"] for d in n["documents"]] == ["ok", "ok"]
    assert n["doc_facts"]["document_fee"]["amount"] == 150000.0
    assert n["doc_facts"]["bid_validity"]["days"] == 120


def test_documents_public_private_and_button_downloads(scraped):
    by_ref = {n["ref"]: n for n in scraped["notices"]}
    secure = by_ref["2026040255003"]["documents"]
    assert secure[0]["status"] == "ok" and secure[1]["status"].startswith("not public")
    button = by_ref["2026050455004"]["documents"]
    assert [d["status"] for d in button] == ["ok", "ok"]      # second file came from a button with no address
    assert by_ref["2026050455004"]["doc_facts"]["award_criteria"]["type"] == "rated"
    assert by_ref["2026021455001"]["cpv_codes"][0]["code"] == "45221110"
    assert by_ref["2026091455005"]["documents"] == []


def test_award_fields_behind_the_detailed_view_tab(scraped):
    a = next(a for a in scraped["awards"] if a["ref"] == "AW90002")
    assert a["procurement_ref"] == "2026030955002"
    assert a["supplier_name"] == "Example Engineering Co (fictional)"
    assert a["value"] == 3900000.0 and a["currency"] == "USD" and a["value_lkr"] == 1170000000.0
    assert a["bids_received"] == 1 and a["award_date"] == "2026-12-01 00:00"


def test_hidden_status_filter_reaches_closed_notices(scraped):
    """The manual list hides its status <select> behind a widget and starts on Active."""
    by_ref = {n["ref"]: n for n in scraped["notices"]}
    assert {m["ref"]: by_ref[m["ref"]]["status"] for m in mock_portal.MANUAL} == {m["ref"]: m["status"] for m in mock_portal.MANUAL}


def test_award_with_two_lots_becomes_two_records(scraped):
    lots = sorted((a for a in scraped["awards"] if a["ref"] == "AW90001"), key=lambda a: a["lot"])
    assert [(a["lot"], a["supplier_name"], a["bids_received"], a["value_lkr"]) for a in lots] == [
        ("1", "Dummy Constructions (fictional)", 3, 410000000.0), ("2", "Placeholder Builders (fictional)", 2, 95000000.0)]
    assert all(a["procurement_ref"] == "2026021455001" for a in lots)
    assert all(a["title"] == "Construction of two-lane bridge at river crossing" for a in lots)

def test_document_made_by_a_download_form_is_saved(scraped):
    """promise.lk makes an e-quotation's invitation when its form is sent (POST, public=1)."""
    for n in mock_portal.EPROC:
        docs = next(x for x in scraped["notices"] if x["ref"] == n["ref"])["documents"]
        assert [(d["name"], d["status"]) for d in docs] == [("IFe-Q Document", "ok")], n["ref"]
        assert docs[0]["file"].endswith(".html")
        assert n["title"] in (scraped["out"] / docs[0]["file"]).read_text(encoding="utf-8")

def test_flags_from_scraped_records(scraped):
    data = engine.run(scraped["notices"], scraped["awards"], scraped["settings"])
    by_id = {p["id"]: p for p in data["processes"]}
    flags = lambda ref: {f["id"] for f in by_id[ref]["flags"] if f["status"] == "flagged"}  # noqa: E731
    assert "R003" in flags("2026021455001")                    # NCB open for 9 days
    assert {"R008", "R018", "R062"} <= flags("2026030955002")  # high fee, single bid, award after 218 days
    assert "R021" in flags("2026050455004")                    # points-based evaluation
    assert "R061" in flags("2026050455004")                    # award two days after closing
    assert "R005" in flags("2026091455005")                    # no documents attached


def test_silent_portal_is_reported_unreachable(tmp_path):
    """A server that accepts connections but never answers (what promise.lk does
    to connections from abroad) must stop the run, not produce empty pages."""
    import socket

    from selenium.common.exceptions import WebDriverException

    from redflags.scraper.crawl import Crawler, PortalUnreachable

    silent = socket.socket()
    silent.bind(("127.0.0.1", 0))
    silent.listen(8)
    base = f"http://127.0.0.1:{silent.getsockname()[1]}"
    settings = copy.deepcopy(load_settings())
    settings["portal"]["base_url"] = base
    settings["crawl"]["page_timeout_seconds"] = 3
    crawler = Crawler(settings, tmp_path, log=lambda *a: None)
    try:
        crawler.start()
    except WebDriverException as exc:
        silent.close()
        pytest.skip(f"Chrome could not be started here: {str(exc).splitlines()[0]}")
    try:
        with pytest.raises(PortalUnreachable):
            crawler.check_access()
    finally:
        crawler.close()
        silent.close()


def test_probe_waits_for_a_slow_list_and_tries_the_closed_filter(tmp_path):
    """promise.lk draws a list only after fetching all of it; the first probe saved empty tables."""
    from selenium.common.exceptions import WebDriverException

    from redflags.scraper.crawl import Crawler

    server, base = mock_portal.start()
    settings = mock_portal.settings_for(base, copy.deepcopy(load_settings()))
    crawler = Crawler(settings, tmp_path, log=lambda *a: None)
    try:
        crawler.start()
    except WebDriverException as exc:
        server.shutdown()
        pytest.skip(f"Chrome could not be started here: {str(exc).splitlines()[0]}")
    try:
        report = crawler.probe().read_text(encoding="utf-8")
    finally:
        crawler.close()
        server.shutdown()
    manual = report.split("LIST manual")[1].split("LIST awards")[0]
    assert "rows the scraper can see: 1" in manual                   # one Active manual notice
    assert "filter applied" in manual and "rows the scraper can see: 3" in manual   # first page of Closed
    assert (tmp_path / "probe" / "manual_closed_detail.html").exists()


def test_daily_walk_refetches_changed_notices_and_stops_at_known_awards(tmp_path):
    """The nightly job walks the open list again: a notice whose row changed is fetched
    again, one that left the open list is shown as closed, and the awards list stops
    once it reaches awards saved before."""
    from selenium.common.exceptions import WebDriverException

    from redflags.scraper.crawl import Crawler

    server, base = mock_portal.start()
    settings = mock_portal.settings_for(base, copy.deepcopy(load_settings()))
    crawler = Crawler(settings, tmp_path, log=lambda *a: None)
    try:
        crawler.start()
    except WebDriverException as exc:
        server.shutdown()
        pytest.skip(f"Chrome could not be started here: {str(exc).splitlines()[0]}")
    moved, closed = mock_portal.EPROC[5], mock_portal.EPROC[6]          # the two Active e-quotations
    saved = (moved["closing"], closed["status"])
    try:
        crawler.check_access()
        crawler.crawl_list("eproc", statuses=["Active"])
        crawler.crawl_list("awards")
        first = dict(crawler.stats)

        moved["closing"] = "2026-07-30 14:00:00"                       # deadline extended
        closed["status"] = "Closed"                                    # no longer on the open list
        crawler.crawl_list("eproc", statuses=["Active"])
        crawler.crawl_list("awards", stop_after_known=2)
        second = {k: crawler.stats[k] - first[k] for k in first}
    finally:
        moved["closing"], closed["status"] = saved
        crawler.close()
        server.shutdown()

    assert first["details"] == 2 + len(mock_portal.AWARDS)
    assert second["details"] == 1 and second["changed"] == 1           # only the moved notice was fetched again
    assert second["list_pages"] == 2                                   # one open page, one awards page before stopping
    meta = (tmp_path / "raw" / "eproc" / "detail" / f"{moved['ref']}.json").read_text(encoding="utf-8")
    assert '"history"' in meta

    notices, _ = pipeline.build_records(tmp_path, settings, log=lambda *a: None)
    by_ref = {n["ref"]: n for n in notices}
    assert by_ref[moved["ref"]]["status"] == "Active" and by_ref[moved["ref"]]["closing"] == "2026-07-30 14:00"
    assert by_ref[closed["ref"]]["status"] == "Closed"
    assert "No longer on the portal's list of open notices" in by_ref[closed["ref"]]["status_note"]
