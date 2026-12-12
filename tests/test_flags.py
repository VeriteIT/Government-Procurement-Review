import copy

import pytest

from redflags import pipeline
from redflags.flags import engine
from redflags.flags.catalogue import CATALOGUE
from redflags.util import load_settings


@pytest.fixture(scope="module")
def data():
    notices, awards, _ = pipeline.load_sample()
    return engine.run(notices, awards, load_settings())


def status(process, flag_id):
    return next(f["status"] for f in process["flags"] if f["id"] == flag_id)


def test_catalogue_matches_the_field_review():
    assert len(CATALOGUE) == 23
    assert sum(1 for f in CATALOGUE if f["source"] == "portal") == 12
    assert sum(1 for f in CATALOGUE if f["source"] == "documents") == 11


def test_real_worked_sample(data):
    p = next(p for p in data["processes"] if p["id"] == "2025092255182")
    assert not p["demo"] and p["awards"][0]["ref"] == "AW14165"
    assert status(p, "R003") == "clear"        # 42 days for ICB
    assert status(p, "R014") == "na"           # opening is the same moment as closing
    assert status(p, "R018") == "clear"        # 8 bids
    assert status(p, "R062") == "flagged"      # award 325 days after closing
    assert status(p, "R008") == "flagged"      # Rs 200,000 for the documents
    assert status(p, "R006") == "review"
    # benchmarks for a real record must not be built from invented ones
    assert status(p, "R019") == "no_data" and status(p, "R040") == "no_data"


def test_every_automated_flag_is_raised_somewhere_in_the_demo_set(data):
    raised = {f["id"] for p in data["processes"] for f in p["flags"] if f["status"] in ("flagged", "review")}
    expected = {f["id"] for f in CATALOGUE if f["auto"] != "no"} - {"R046"}
    assert expected <= raised, expected - raised


def test_clean_procurements_stay_clean(data):
    clean = [p for p in data["processes"] if p["flag_count"] == 0]
    assert len(clean) >= 20


def test_debarred_list_match(tmp_path):
    notices, awards, _ = pipeline.load_sample()
    settings = copy.deepcopy(load_settings())
    listing = tmp_path / "debarred.csv"
    listing.write_text("name,registration_no,source\nMUHLBAUER ID SERVICES GMBH,,test list\n", encoding="utf-8")
    settings["debarred_list"] = str(listing)
    out = engine.run(notices, awards, settings)
    p = next(p for p in out["processes"] if p["id"] == "2025092255182")
    assert status(p, "R046") == "flagged"


def test_dashboard_builds(tmp_path, data):
    target = pipeline.build_dashboard(data, tmp_path / "index.html")
    html = target.read_text(encoding="utf-8")
    assert "2025092255182" in html and "/*__DATA__*/null" not in html
