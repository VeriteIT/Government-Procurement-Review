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
