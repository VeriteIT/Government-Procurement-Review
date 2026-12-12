"""The AI reading step, against a stand-in model service (no real model, nothing billed)."""

import copy
import hashlib
import io

import pytest

from fake_llm import FakeLLM, images_sent, texts_sent
from redflags import ai, pipeline
from redflags.flags import engine
from redflags.util import load_settings

INVITATION = """INVITATION FOR BIDS
Date: 05 March 2026
The Chairman, Demo Water Board (fictional), invites sealed bids for the supply of 500 office chairs.
Bidding documents may be purchased on payment of a non-refundable fee of Rs. 2,500/- at the Supplies Division.
Bid security of Rs. 50,000.00 is required. Bids shall be valid for 91 days.
Bidders must have at least 3 years of experience in similar supply."""

SPECIFICATION = """Section V - Schedule of Requirements
Item 1: 500 office chairs, ergonomic, with arm rests.
The contract will be awarded to the bidder offering the lowest evaluated price who meets the specifications."""


def text_answer(body):
    return {
        "sections": {
            "tender_notice": {"found": True, "document": 1, "quote": "INVITATION FOR BIDS"},
            # Invented: this sentence is in neither document, so it must be dropped.
            "bidding_documents": {"found": True, "document": 1, "quote": "Section I. Instructions to Bidders"},
            "technical_specifications": {"found": True, "document": 2, "quote": "Section V - Schedule of Requirements"},
            "evaluation_criteria": {"found": True, "document": 2,
                                    "quote": "The contract will be awarded to the bidder  offering the lowest evaluated price"},
        },
        "invitation_date": {"date": "2026-03-05", "document": 1, "quote": "Date: 05 March 2026"},
        "document_fee": {"amount": 2500, "currency": "LKR", "document": 1, "quote": "a non-refundable fee of Rs. 2,500/-"},
        # Wrong amount for the quote: must be dropped (the keyword search still finds the right one).
        "bid_security": {"amount": 500000, "currency": "LKR", "document": 1, "quote": "Bid security of Rs. 50,000.00 is required"},
        "estimate": None,
        "bid_validity": {"days": 91, "until": None, "document": 1, "quote": "Bids shall be valid for 91 days."},
        "award_criteria": {"type": "price", "non_price_weight": None, "document": 2,
                           "quote": "awarded to the bidder offering the lowest evaluated price"},
        "eligibility": [{"document": 1, "quote": "Bidders must have at least 3 years of experience in similar supply."}],
        "bidding_document_sold_separately": {"document": 1, "quote": "Bidding documents may be purchased on payment of a non-refundable fee"},
    }


def scan_answer(body):
    section = {"found": True, "document": 1, "quote": "(seen on the scanned page)"}
    return {"sections": {k: dict(section) for k in ai.SECTIONS}, "eligibility": []}


def scanned_pdf() -> bytes:
    """A one-page PDF holding only a picture, as a scanner makes."""
    from PIL import Image, ImageDraw
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    picture = Image.new("RGB", (600, 800), "white")
    ImageDraw.Draw(picture).text((40, 40), "INVITATION FOR BIDS (scanned)", fill="black")
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawImage(ImageReader(picture), 0, 0, 595, 842)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def notice(out, ref, files):
    docs = []
    for name, data in files:
        path = out / "documents" / ref / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        docs.append({"name": name, "url": f"https://example.invalid/{name}", "status": "ok",
                     "file": path.relative_to(out).as_posix(), "sha256": hashlib.sha256(data).hexdigest()})
    return {"ref": ref, "title": "Supply of office chairs", "procuring_entity": "Demo Water Board (fictional)",
            "procurement_method": "National Competitive Bidding (NCB)", "notice_type": "manual", "status": "Active",
            "start": "2026-03-05 09:00", "closing": "2026-04-10 14:00", "documents": docs, "documents_checked": True}


@pytest.fixture
def service():
    fake = FakeLLM(lambda body: scan_answer(body) if images_sent(body) else text_answer(body))
    yield fake
    fake.close()


@pytest.fixture
def settings(service):
    s = copy.deepcopy(load_settings())
    s["ai"].update(enabled=True, base_url=service.base_url, model="qwen/test-model", api_key_env="RF_TEST_NO_SUCH_KEY", workers=2)
    return s


def run(out, notices, settings):
    notices = pipeline.read_documents(out, notices, log=lambda *a: None, settings=settings, use_ai=True)
    data = engine.run(notices, [], settings)
    return {p["id"]: {f["id"]: f for f in p["flags"]} for p in data["processes"]}


def test_checked_findings_are_merged_and_invented_ones_dropped(tmp_path, service, settings):
    notices = [notice(tmp_path, "N1", [("invitation.txt", INVITATION.encode()), ("specification.txt", SPECIFICATION.encode())])]
    flags = run(tmp_path, notices, settings)["N1"]
    facts = notices[0]["doc_facts"]

    sent = service.requests[0]
    assert sent["path"] == "/v1/chat/completions" and sent["body"]["model"] == "qwen/test-model"
    assert "Authorization" not in sent["headers"]                     # no key for a service on this computer
    assert "Bidders must have at least 3 years" in texts_sent(sent["body"])

    # The invented bidding-document quote was dropped, so that section is still missing: a red flag.
    assert facts["sections"] == {"tender_notice": True, "bidding_documents": False,
                                 "technical_specifications": True, "evaluation_criteria": True}
    assert any("bidding_documents" in r for r in facts["ai"]["rejected"])
    assert flags["R005"]["status"] == "flagged"
    assert "bidding document" in flags["R005"]["summary"] and "evaluation" not in flags["R005"]["summary"]
    assert any("found by the AI reading" in e and "lowest evaluated price" in e for e in flags["R005"]["evidence"])
    assert any("obtained separately" in e for e in flags["R005"]["evidence"])

    assert facts["document_fee"]["amount"] == 2500 and facts["document_fee"]["by"] == "ai"
    assert facts["bid_security"]["amount"] == 50000 and facts["bid_security"].get("by") is None   # keyword finding kept
    assert facts["document_date"]["date"].startswith("2026-03-05")
    assert facts["award_criteria"]["type"] == "price"
    assert any("found by the AI reading" in e for e in flags["R008"]["evidence"])


def test_documents_read_once_until_they_change(tmp_path, service, settings):
    files = [("invitation.txt", INVITATION.encode()), ("specification.txt", SPECIFICATION.encode())]
    run(tmp_path, [notice(tmp_path, "N1", files)], settings)
    again = [notice(tmp_path, "N1", files)]
    run(tmp_path, again, settings)
    assert len(service.requests) == 1                                  # second build used the saved reading
    assert again[0]["doc_facts"]["document_fee"]["by"] == "ai"
    changed = [notice(tmp_path, "N1", [("invitation.txt", INVITATION.replace("2,500", "3,000").encode()),
                                       ("specification.txt", SPECIFICATION.encode())])]
    run(tmp_path, changed, settings)
    assert len(service.requests) == 2


def test_scanned_pdf_is_sent_as_pictures_and_counts_as_read(tmp_path, service, settings):
    notices = [notice(tmp_path, "N2", [("scan.pdf", scanned_pdf())])]
    flags = run(tmp_path, notices, settings)["N2"]
    assert images_sent(service.requests[0]["body"]) == 1
    facts = notices[0]["doc_facts"]
    assert facts["documents_read"] == 1 and facts["documents_needing_ocr"] == 0
    assert flags["R005"]["status"] == "clear"


def test_switched_off_or_missing_key_builds_without_ai(tmp_path, service, settings):
    settings["ai"]["base_url"] = "https://openrouter.ai/api/v1"        # a remote service needs a key, and there is none
    notices = [notice(tmp_path, "N1", [("invitation.txt", INVITATION.encode())])]
    messages = []
    pipeline.read_documents(tmp_path, notices, log=messages.append, settings=settings, use_ai=True)
    assert service.requests == [] and "ai" not in notices[0]["doc_facts"]
    assert any("RF_TEST_NO_SUCH_KEY" in m for m in messages)


@pytest.mark.parametrize("quote,text,expected", [
    ("Bids shall be valid for 91 days", "bids shall be\nvalid  for 91 days.", True),
    ("non-refundable fee ... Rs. 2,500/-", "a non refundable fee of Rs 2,500", True),
    ("valid for 120 days", "Bids shall be valid for 91 days", False),
    ("ලංසු කැඳවීම", "ශ්‍රී ලංකා ... ලංසු  කැඳවීම 2026", True),
    ("fee", "a non-refundable fee", False),                            # too short to prove anything
])
def test_quote_found(quote, text, expected):
    assert ai.quote_found(quote, text) is expected
