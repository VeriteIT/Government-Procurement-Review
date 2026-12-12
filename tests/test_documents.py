from redflags import documents

IFB = """INVITATION FOR BIDS
Ministry of Examples
22.09.2025
2. Bidding will be conducted through International Competitive Bidding (ICB).
3. (a) The company shall be registered for more than 5 years. (f) average annual turnover of at least US$ 25 million over the last three years.
4. A complete set of Bidding Documents in the English language may be purchased by interested bidders upon the payment of a non-refundable fee of Rs. 200,000.00. The method of payment will be cash.
7. Bids shall be valid up to 27 April 2026 and be accompanied by a bid security of LKR 50,000,000.00.
Contact: procurement@example.gov.lk, +94 115226172
"""
BD = """BIDDING DOCUMENT
Section 1 Instructions to Bidders
40.1 The Purchaser shall award the Contract to the Bidder whose offer has been determined to be the lowest evaluated Bid and is substantially responsive.
Section 3 Evaluation and Qualification Criteria. All criteria shall be evaluated on a pass/fail basis only.
Section 6 Schedule of Supply: Technical, Functional and Non-Functional Requirements
""" + "filler text " * 50


def facts(*texts):
    return documents.analyse([{"name": n, "text": t, "needs_ocr": False} for n, t in texts])


def test_facts_from_an_invitation_and_bidding_document():
    f = facts(("Invitation for Bid", IFB), ("Bidding Document", BD))
    assert f["document_fee"]["amount"] == 200000.0 and f["document_fee"]["currency"] == "LKR"
    assert "non-refundable fee" in f["document_fee"]["evidence"]
    assert f["document_date"]["date"] == "2025-09-22 00:00"
    assert f["bid_validity"]["until"] == "2026-04-27 00:00"
    assert f["bid_security"]["amount"] == 50000000.0
    assert f["award_criteria"]["type"] == "price"
    assert all(f["sections"].values())
    assert any("turnover" in e["text"] for e in f["eligibility"])
    assert f["contacts"]["emails"] == ["procurement@example.gov.lk"]


def test_points_based_evaluation_is_recognised():
    text = BD.replace("lowest evaluated Bid and is substantially responsive", "highest combined score") + \
        "Bids will be scored on merit points: 70% for the technical proposal and 30% for price. Technical score sheets are attached."
    f = facts(("Bidding Document", text))
    assert f["award_criteria"]["type"] == "rated" and f["award_criteria"]["non_price_weight"] == 70


def test_fee_written_with_dots_and_validity_in_days():
    f = facts(("IFB", "Invitation for Bids. Bid Document Charges: Rs.200.000.00 payable in cash. Bids shall remain valid for 91 days. " + "x " * 200))
    assert f["document_fee"]["amount"] == 200000.0
    assert f["bid_validity"]["days"] == 91


def test_pdf_text_extraction_and_scan_detection(tmp_path):
    from reportlab.pdfgen import canvas

    readable = tmp_path / "ifb.pdf"
    sheet = canvas.Canvas(str(readable))
    sheet.drawString(50, 800, "Invitation for Bids: payment of a non-refundable fee of Rs. 5,000.00 is required.")
    sheet.save()
    out = documents.extract_text(readable)
    assert "non-refundable fee" in out["text"] and out["pages"] == 1 and not out["needs_ocr"]

    blank = tmp_path / "scan.pdf"
    sheet = canvas.Canvas(str(blank))
    sheet.rect(50, 50, 400, 600)
    sheet.showPage()
    sheet.save()
    assert documents.extract_text(blank)["needs_ocr"]


def test_scanned_pages_are_not_counted_as_read():
    """Page markers alone are not text: a 32-page scan seen on promise.lk had nothing else."""
    from redflags import documents
    scan = "".join(f"\n[page {i}]\n" for i in range(1, 33))
    facts = documents.analyse([{"name": "Yaskawa Braking Units", "text": scan, "needs_ocr": True}])
    assert facts["documents_read"] == 0 and facts["documents_needing_ocr"] == 1


def test_invitation_date_is_not_a_closing_or_validity_date():
    from redflags import documents
    closing = "PROCUREMENT REFERENCE : DHS/SA/ICB/09/25 CLOSING AT 9.00 am SRI LANKA TIME ON: 19/01/2027 Bid valid till 17/07/2027"
    assert documents.find_document_date(closing) is None
    deadline = "Bids must reach the Director before 9.30 hrs on January 21, 2027 (Thursday)."
    assert documents.find_document_date(deadline) is None
    issued = "PROCUREMENT NO. : DHS/SA/ICB/09/25 Date of Bid Invitation/Issue : 08/12/2026 Closing on : 19/01/2027"
    assert documents.find_document_date(issued)["date"] == "2026-12-08 00:00"


def test_portal_ifeq_document_has_all_four_sections():
    """The IFe-Q form promise.lk generates for an e-quotation (wording as seen, December 2026)."""
    from redflags import documents
    text = ("Primary Details Procurement Method Invitation for Quotations / Shopping Invitation Time 2026-11-08 09:02:05\n"
            "Data Sheet ... Section III - Schedule of Requirements Section IV - Technical Specifications & Compliance with "
            "Specifications Section V - e-Quotation Submission Form and Price Schedule 6.1 Vendors shall quote for full "
            "quantity of all the items. e-Quotation evaluation and award will be made for the total price quoted.")
    assert all(documents.find_sections(text, ["IFe-Q Document"]).values())
