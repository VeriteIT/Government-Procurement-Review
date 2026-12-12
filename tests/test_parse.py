"""The parser must find the same fields however the page lays them out."""

from redflags.scraper import parse

FIELDS = [
    ("Procurement Ref No.", "2025092255182"),
    ("Procurement Entity", "Department for Registration of Persons"),
    ("Procurement Method", "ICB Single Stage Two Envelope"),
    ("Procurement Type", "Goods"),
    ("Bidding Process Start", "2025-09-22 11:00:00"),
    ("Bid Closing", "2025-11-03 14:00:00"),
    ("Bid Opening", "2025-11-03 14:00:00"),
]
DOCS = (
    "<h4>Bidding Documents</h4><table><tr><th>Document</th><th></th></tr>"
    "<tr><td>Invitation for Bid</td><td><a href='/dl.php?f=1'>(Download)</a></td></tr>"
    "<tr><td>Bidding Document</td><td><a href='/uploads/bd.pdf'>bd.pdf</a></td></tr></table>"
    "<a href='#'>Back</a><a href='/?p=home'>Home</a>"
)
LAYOUTS = {
    "table": "<table>" + "".join(f"<tr><td><b>{k}</b></td><td>{v}</td></tr>" for k, v in FIELDS) + "</table>",
    "th_td": "<table>" + "".join(f"<tr><th>{k} :</th><td>{v}</td></tr>" for k, v in FIELDS) + "</table>",
    "dl": "<dl>" + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in FIELDS) + "</dl>",
    "form": "".join(f"<div class='form-group'><label for='f{i}'>{k}</label><input id='f{i}' value='{v}' readonly></div>" for i, (k, v) in enumerate(FIELDS)),
    "grid": "".join(f"<div class='row'><div class='col-4'>{k}</div><div class='col-8'>{v}</div></div>" for k, v in FIELDS),
    "lines": "".join(f"<p>{k}: {v}</p>" for k, v in FIELDS),
    "bold": "".join(f"<p><strong>{k}:</strong> {v}</p>" for k, v in FIELDS),
}


def test_notice_fields_found_in_every_layout():
    for name, block in LAYOUTS.items():
        html = f"<html><body><h3>Procurement of polycarbonate cards for identity documents</h3>{block}{DOCS}</body></html>"
        n = parse.parse_notice(html, "https://promise.lk/x", "manual")
        assert n["ref"] == "2025092255182", name
        assert n["procuring_entity"] == "Department for Registration of Persons", name
        assert n["procurement_method"] == "ICB Single Stage Two Envelope", name
        assert n["procurement_type"] == "Goods", name
        assert n["start"] == "2025-09-22 11:00", name
        assert n["closing"] == "2025-11-03 14:00", name
        assert n["opening"] == "2025-11-03 14:00", name
        assert n["title"].startswith("Procurement of polycarbonate cards"), name
        assert [d["name"] for d in n["documents"]] == ["Invitation for Bid", "bd.pdf"], name
        assert n["documents"][0]["url"] == "https://promise.lk/dl.php?f=1", name


def test_award_fields_with_the_labels_seen_on_the_portal():
    rows = [
        ("Ref No.", "AW14165"), ("Procurement Reference No", "2025092255182"), ("Contract File Number", "DRP/ACC/07/33/2025"),
        ("Name of the Procuring Entity", "Department for Registration of Persons"), ("Procuring Entity Reg. No.", "P000191"),
        ("Category", "Goods"), ("Package / Lot No.", "Five Million"), ("Successful Bidder - Name", "Muhlbauer ID Services GmbH"),
        ("Successful Bidder - Reg No", "HRB 9094"), ("Contract Value (excluding taxes)", "4,925,000.00"), ("Currency", "EUR"),
        ("Contract Value in LKR (excluding taxes)", "1,615,000,000.00"), ("Date of Award", "2026-09-25"),
        ("Total Number of Bids Received", "8"), ("Remarks", ""),
    ]
    html = "<table>" + "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in rows) + "</table>"
    a = parse.parse_award(html)
    assert a["ref"] == "AW14165" and a["procurement_ref"] == "2025092255182"
    assert a["supplier_name"] == "Muhlbauer ID Services GmbH"
    assert a["value"] == 4925000.0 and a["currency"] == "EUR" and a["value_lkr"] == 1615000000.0
    assert a["award_date"] == "2026-09-25 00:00" and a["bids_received"] == 8
    assert a["lot"] == "Five Million" and a["contract_file_no"] == "DRP/ACC/07/33/2025"


def test_list_rows_keyed_by_column_heading():
    html = (
        "<table><thead><tr><th>Ref No</th><th>Title</th><th>Closing</th><th>Action</th></tr></thead><tbody>"
        "<tr><td>2025092255182</td><td>Cards</td><td>2025-11-03</td><td><a href='?id=1'>View</a></td></tr>"
        "<tr><td>2025092255183</td><td>Printers</td><td>2025-11-04</td><td><button onclick='show(2)'>View</button></td></tr>"
        "</tbody></table>"
    )
    rows = parse.parse_list(html, "https://promise.lk/")
    assert [r["_key"] for r in rows] == ["2025092255182", "2025092255183"]
    assert rows[0]["Title"] == "Cards" and rows[0]["_links"][0]["href"] == "https://promise.lk/?id=1"
    assert rows[1]["_links"][0]["href"] == ""


# The award pop-up as promise.lk draws it (December 2026 probe): a label/value
# table, then a DataTables table with one row per lot. Values are fictional.
AWARD_POPUP = (
    "<div class='modal'><table class='table'><tbody>"
    "<tr><th>Ref No.</th><td>AW90010</td></tr>"
    "<tr><th>Name of the Procuring Entity</th><td>Demo Harbour Corporation (fictional)</td></tr>"
    "<tr><th>Title of the Procurement / Description</th><td>Repairs to net mending hall</td></tr>"
    "<tr><th>Procurement Reference No</th><td>20260721100999</td></tr>"
    "<tr><th>Contract Value in LKR (excluding taxes)</th><td>{total}</td></tr>"
    "</tbody></table>"
    "<table class='dataTable'><thead><tr>"
    "<th>Package / Lot No.</th><th>Total Number of Bids Received</th><th>Successful Bidder - Name</th>"
    "<th>Successful Bidder - Reg No</th><th>Currency</th><th>Contract Value (excluding taxes)</th>"
    "<th>Contract Value in LKR (excluding taxes)</th><th>Contract Value Formula</th><th>Date of Award</th>"
    "<th>Local Agent - Name</th><th>Remarks</th><th></th></tr></thead><tbody>{rows}</tbody></table></div>"
)


def _lot_row(lot, bids, supplier, value, date):
    return (f"<tr><td>{lot}</td><td>{bids}</td><td>{supplier}</td><td>-</td><td>LKR</td><td>{value}</td>"
            f"<td>{value}</td><td></td><td>{date}</td><td></td><td></td><td></td></tr>")


def test_award_popup_with_one_lot_fills_the_award():
    html = AWARD_POPUP.format(total="28,219,250.00", rows=_lot_row("", "1", "Demo Construction (fictional)", "28,219,250.00", "2026-12-10"))
    a = parse.parse_award(html, "https://promise.lk/a", {"Date of Award": "2026-12-10"})
    assert a["title"] == "Repairs to net mending hall"
    assert a["supplier_name"] == "Demo Construction (fictional)" and a["bids_received"] == 1
    assert a["value"] == 28219250.0 and a["currency"] == "LKR" and a["award_date"] == "2026-12-10 00:00"
    assert "supplier_reg_no" not in a                              # "-" means not published
    assert parse.split_lots(a) == [a]


def test_award_popup_with_two_lots_splits_into_two_records():
    rows = (_lot_row("1", "3", "Demo Builders (fictional)", "10,000,000.00", "2026-12-10")
            + _lot_row("2", "1", "Demo Paving (fictional)", "5,000,000.00", ""))
    a = parse.parse_award(AWARD_POPUP.format(total="15,000,000.00", rows=rows), "https://promise.lk/a",
                          {"Date of Award": "2026-12-11"})
    assert "supplier_name" not in a and len(a["lots"]) == 2
    first, second = parse.split_lots(a)
    assert (first["lot"], first["supplier_name"], first["bids_received"], first["value_lkr"]) == (
        "1", "Demo Builders (fictional)", 3, 10000000.0)
    assert (second["lot"], second["supplier_name"], second["bids_received"], second["value_lkr"]) == (
        "2", "Demo Paving (fictional)", 1, 5000000.0)
    assert second["award_date"] == "2026-12-11 00:00"              # lot row left it out: the award's date is kept
    assert first["ref"] == second["ref"] == "AW90010" and first["lot_of"] == 2
    assert first["procurement_ref"] == "20260721100999"


def test_notice_funding_bid_number_and_location():
    html = ("<table><tr><td>Procurement Ref No.</td><td>20261209100001</td></tr>"
            "<tr><td>Bid No</td><td>DEMO/FO/199/2026</td></tr><tr><td>Funding</td><td>Foreign</td></tr></table>")
    n = parse.parse_notice(html, "https://promise.lk/n", "manual", {"Location": "Ragama"})
    assert (n["bid_no"], n["funding"], n["location"]) == ("DEMO/FO/199/2026", "Foreign", "Ragama")


def test_quotation_labels_cpv_box_and_download_form():
    """An e-quotation page as promise.lk drew it in the December 2026 probe (values fictional)."""
    rows = [("Procurement Ref No.", "20261107100001"), ("Procurement Method", "Invitation for Quotations / Shopping"),
            ("e-Quotation No", "LP-DEMO-1099-2026"), ("e-Quotation Submission Start", "2026-11-08 09:15:00"),
            ("e-Quotation Closing", "2027-01-15 10:30:00"), ("e-Quotation  Opening", "2027-01-15 10:30:00")]
    html = ("<table>" + "".join(f"<tr><td><strong>{k} </strong></td><td> {v} </td></tr>" for k, v in rows) + "</table>"
            "<div class='box'><div class='box-header'><h3 class='box-title'> CPV Codes </h3></div>"
            "<table class='table'><tbody><tr><td><strong>33500000-0 </strong></td><td> Surgical Items </td></tr></tbody></table></div>"
            "<div class='box'><h3 class='box-title'>Bidding Documents</h3>"
            "<form action='https://promise.lk//?p=p_planning_cont&amp;a=print_application&amp;id=abc' method='post'>"
            "<input type='hidden' name='public' value='1'><div><p>Download IFe-Q Document</p>"
            "<input type='submit' name='download_form' id='download_form' value='Download'></div></form></div>")
    n = parse.parse_notice(html, "https://promise.lk/n", "eproc",
                           {"Status": "E-Procurement Open to Bid", "Version": "v2", "_status": "Active"})
    assert (n["start"], n["closing"], n["opening"]) == ("2026-11-08 09:15", "2027-01-15 10:30", "2027-01-15 10:30")
    assert n["bid_no"] == "LP-DEMO-1099-2026"
    assert n["cpv_codes"] == [{"code": "33500000-0", "description": "Surgical Items"}]
    assert (n["status"], n["portal_status"], n["portal_version"]) == ("Active", "E-Procurement Open to Bid", "v2")
    assert n["documents"] == [{"name": "IFe-Q Document", "method": "post",
                               "url": "https://promise.lk//?p=p_planning_cont&a=print_application&id=abc",
                               "form": {"public": "1", "download_form": "Download"}}]
