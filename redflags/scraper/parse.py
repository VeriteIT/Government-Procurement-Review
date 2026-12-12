"""Turn saved portal pages into notice and award records.

The parser does not rely on element ids or class names. It reads what a
person reads: list tables by their column headings, and detail pages as
"label: value" pairs wherever they sit (table rows, definition lists, form
groups, plain "Label: value" lines). Field names are then matched through the
synonym tables below, so a relabelled field needs one new synonym, not new
code.

Labels marked (seen) come from the worked sample in the project's red-flag
workbook (notice 2025092255182, award AW14165); the rest are likely variants.
"""

from __future__ import annotations

import re
from typing import Iterable
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from ..util import clean, iso, label_key, parse_amount, parse_currency, parse_date, parse_int

NOTICE_FIELDS: dict[str, list[str]] = {
    "ref": ["procurement ref no", "procurement reference no", "procurement reference number",
            "reference no", "ref no", "ref", "reference number", "procurement no", "notice no"],
    "title": ["title", "procurement title", "procurement name", "name of the procurement", "subject"],
    "description": ["description", "procurement description", "details"],
    "procuring_entity": ["procurement entity", "procuring entity", "name of the procuring entity",
                         "organization", "organisation", "institution", "buyer"],
    "procurement_method": ["procurement method", "method", "method of procurement"],
    "procurement_type": ["procurement type", "category", "procurement category", "type"],
    # Quotations (most e-procurement notices) say "e-Quotation ..." where tenders say "Bid ...".
    "start": ["bidding process start", "e quotation submission start", "e bid submission start",
              "quotation submission start", "bid submission start", "submission start", "bid start", "bid start date", "start date", "published date",
              "publish date", "date published", "published on", "opening of bidding"],
    "closing": ["bid closing", "e quotation closing", "e bid closing", "quotation closing", "bid closing date", "closing date", "closing", "closing date time",
                "bid submission deadline", "deadline", "submission deadline"],
    "opening": ["bid opening", "e quotation opening", "e bid opening", "quotation opening", "bid opening date", "opening date", "bid opening date time"],
    "estimated_value": ["estimated value", "estimated cost", "total cost estimate", "tce", "estimate"],
    "currency": ["currency"],
    "status": ["status", "procurement status", "notice status"],
    "funding": ["source of funds", "funding source", "funded by", "funding agency", "funding"],
    "bid_no": ["bid no", "bid number", "tender no", "tender number", "e quotation no", "e bid no", "quotation no"],
    "clarification_deadline": ["clarification deadline", "deadline for clarifications"],
    "location": ["location", "delivery location", "project location"],
}

AWARD_FIELDS: dict[str, list[str]] = {
    "ref": ["ref no", "reference no", "award ref no", "award reference no", "award no"],
    "procurement_ref": ["procurement reference no", "procurement ref no", "procurement reference number"],
    "contract_file_no": ["contract file number", "contract file no", "file number", "contract no"],
    "title": ["title of the procurement description", "title of the procurement", "title", "procurement title",
              "description", "name of the procurement",
              "procurement name", "description of the contract", "contract description", "subject"],
    "procuring_entity": ["name of the procuring entity", "procuring entity", "procurement entity"],
    "procuring_entity_reg_no": ["procuring entity reg no", "procuring entity registration no", "pe reg no"],
    "category": ["category", "procurement type", "procurement category"],
    "procurement_method": ["procurement method", "method of procurement", "method"],
    "lot": ["package lot no", "package no", "lot no", "package"],
    "supplier_name": ["successful bidder name", "name of the successful bidder", "successful bidder",
                      "supplier", "supplier name", "contractor", "awarded to"],
    "supplier_reg_no": ["successful bidder reg no", "successful bidder registration no",
                        "supplier reg no", "business registration no"],
    "supplier_address": ["successful bidder address", "address of the successful bidder", "supplier address"],
    "value": ["contract value excluding taxes", "contract value", "awarded value", "award value",
              "contract price", "contract amount"],
    "currency": ["currency"],
    "value_lkr": ["contract value in lkr excluding taxes", "contract value in lkr", "value in lkr"],
    "award_date": ["date of award", "award date", "awarded date", "awarded on"],
    "bids_received": ["total number of bids received", "number of bids received", "no of bids received",
                      "bids received", "number of bidders"],
    "remarks": ["remarks", "remark", "comments"],
}

DATE_FIELDS = {"start", "closing", "opening", "award_date", "clarification_deadline"}
AMOUNT_FIELDS = {"estimated_value", "value", "value_lkr"}

DOC_EXT = re.compile(r"\.(pdf|docx?|xlsx?|zip|rar|7z|pptx?|rtf|odt|jpe?g|png|tiff?)(\?|#|$)", re.I)
DOC_HINT = re.compile(r"download|attachment|document|file|upload", re.I)
REF_PATTERNS = [re.compile(r"\bAW\s?\d{3,}\b", re.I), re.compile(r"\b\d{10,16}\b")]


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def find_ref(text: str) -> str | None:
    for pattern in REF_PATTERNS:
        m = pattern.search(text or "")
        if m:
            return m.group().replace(" ", "").upper()
    return None


# ---------------------------------------------------------------------------
# List pages
# ---------------------------------------------------------------------------

def _row_cells(tr: Tag) -> list[Tag]:
    return tr.find_all(["td", "th"], recursive=False)


def parse_tables(soup: BeautifulSoup) -> list[dict]:
    """Every data table as {"headers": [...], "rows": [...], "main": bool}.

    The header row is the first row holding <th> cells, or the first row of
    <thead>. ``main`` is set on the table the crawler marked as the results
    table, and each row carries the crawler's row number when it has one.
    """
    out = []
    for table in soup.find_all("table"):
        rows = [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]
        header_tr = next((tr for tr in rows if tr.find("th", recursive=False)), None)
        if header_tr is None and table.thead is not None:
            header_tr = table.thead.find("tr")
        headers = [clean(c.get_text(" ")) for c in _row_cells(header_tr)] if header_tr is not None else []
        body = []
        for tr in rows:
            if tr is header_tr:
                continue
            cells = tr.find_all("td", recursive=False)
            if len(cells) < 2:
                continue
            values = [clean(c.get_text(" ")) for c in cells]
            links = [
                {"text": clean(a.get_text(" ")), "href": a.get("href") or "", "onclick": a.get("onclick") or ""}
                for a in tr.find_all(["a", "button"])
            ]
            index = tr.get("data-rf-row")
            body.append({"cells": values, "links": links, "index": int(index) if index and index.isdigit() else None})
        if body:
            heading = table.find_previous(["h1", "h2", "h3", "h4", "h5"])
            out.append({"headers": headers, "rows": body, "main": table.get("data-rf-main") is not None,
                        "heading": clean(heading.get_text(" ")) if heading else ""})
    return out


def parse_list(html: str, base_url: str = "") -> list[dict]:
    """Rows of the main results table on a list page.

    Returns one dict per row: the column values keyed by column heading, plus
    ``_key`` (the reference number when one is visible), ``_links`` and
    ``_row_index``.
    """
    soup = soup_of(html)
    tables = [t for t in parse_tables(soup) if t["headers"]]
    if not tables:
        return []
    marked = [t for t in tables if t["main"]]
    main = marked[0] if marked else max(tables, key=lambda t: len(t["rows"]) * max(len(t["headers"]), 1))
    out = []
    for position, row in enumerate(main["rows"]):
        record = {}
        for i, value in enumerate(row["cells"]):
            head = main["headers"][i] if i < len(main["headers"]) and main["headers"][i] else f"col{i + 1}"
            record[head] = value
        joined = " | ".join(row["cells"])
        record["_key"] = find_ref(joined)
        record["_row_index"] = row["index"] if row["index"] is not None else position
        record["_links"] = [
            {**link, "href": urljoin(base_url, link["href"]) if _real_href(link["href"]) else ""}
            for link in row["links"]
        ]
        out.append(record)
    return out


def _real_href(href: str) -> bool:
    href = (href or "").strip()
    return bool(href) and not href.startswith(("#", "javascript:", "mailto:", "tel:"))


# ---------------------------------------------------------------------------
# Detail pages
# ---------------------------------------------------------------------------

def _value_of(node: Tag) -> str:
    """Text of a value node, including values held in form controls."""
    parts = []
    for control in node.find_all(["input", "textarea", "select"]):
        if control.name == "input" and control.get("type") in ("hidden", "submit", "button", "checkbox", "radio"):
            continue
        if control.name == "select":
            chosen = control.find("option", selected=True)
            if chosen:
                parts.append(chosen.get_text(" "))
        else:
            parts.append(control.get("value") or control.get_text(" "))
    text = clean(node.get_text(" "))
    return clean(" ".join([text] + parts))


def extract_pairs(root: Tag) -> list[tuple[str, str]]:
    """All label/value pairs under ``root`` in document order."""
    pairs: list[tuple[str, str]] = []

    def add(label: str, value: str) -> None:
        label, value = clean(label).rstrip(":").strip(), clean(value)
        if label and len(label) <= 80:
            pairs.append((label, value))

    # 1. Table rows read as label | value (| label | value ...).
    for tr in root.find_all("tr"):
        cells = _row_cells(tr)
        if len(cells) in (2, 4, 6) and not (len(cells) > 2 and all(c.name == "th" for c in cells)):
            if all(c.name == "th" for c in cells):
                continue
            for i in range(0, len(cells), 2):
                add(cells[i].get_text(" "), _value_of(cells[i + 1]))

    # 2. Definition lists.
    for dt in root.find_all("dt"):
        dd = dt.find_next_sibling("dd")
        if dd:
            add(dt.get_text(" "), _value_of(dd))

    # 3. <label> followed by a control or a sibling block.
    for label in root.find_all("label"):
        target = None
        if label.get("for"):
            target = root.find(id=label["for"])
        if target is None:
            target = label.find_next_sibling()
        if target is None and label.parent:
            target = label.parent.find_next_sibling()
        if target is not None:
            value = _value_of(target) if target.name not in ("input", "textarea") else clean(
                target.get("value") or target.get_text(" ")
            )
            add(label.get_text(" "), value)

    # 4. Bold or strong label followed by text in the same block: "<b>Label:</b> value".
    for strong in root.find_all(["b", "strong", "th"]):
        text = clean(strong.get_text(" "))
        if not text.endswith(":") or strong.find_parent("tr"):
            continue
        tail = []
        for sib in strong.next_siblings:
            if isinstance(sib, Tag) and sib.name in ("b", "strong", "br", "div", "p"):
                break
            tail.append(sib.get_text(" ") if isinstance(sib, Tag) else str(sib))
        add(text, " ".join(tail))

    # 5. Two-column grid rows: <div class="row"><div>Label</div><div>Value</div></div>.
    for div in root.find_all("div"):
        kids = [k for k in div.find_all(recursive=False) if isinstance(k, Tag)]
        if len(kids) == 2 and all(k.name in ("div", "span", "p") for k in kids):
            left = clean(kids[0].get_text(" "))
            if 0 < len(left) <= 60 and not kids[0].find(["div", "table"]) and not kids[1].find("table"):
                add(left, _value_of(kids[1]))

    # 6. Plain "Label: value" lines in leaf blocks.
    for node in root.find_all(["p", "li", "span", "div", "td"]):
        if node.find(["p", "li", "div", "table", "span"]):
            continue
        text = clean(node.get_text(" "))
        m = re.match(r"^([A-Za-z][A-Za-z0-9 ./()\-&]{2,60}?)\s*:\s+(.+)$", text)
        if m:
            add(m.group(1), m.group(2))
    return pairs


def _match_fields(pairs: Iterable[tuple[str, str]], synonyms: dict[str, list[str]]) -> tuple[dict, dict]:
    lookup = {}
    for field, names in synonyms.items():
        for rank, name in enumerate(names):
            lookup.setdefault(label_key(name), []).append((rank, field))
    record: dict[str, str] = {}
    rank_of: dict[str, int] = {}
    raw: dict[str, str] = {}
    for label, value in pairs:
        key = label_key(label)
        if not key:
            continue
        if value and len(value) > len(raw.get(label, "")):
            raw[label] = value
        for rank, field in lookup.get(key, []):
            if value and (field not in record or rank < rank_of[field]):
                record[field] = value
                rank_of[field] = rank
    return record, raw


def find_documents(root: Tag, base_url: str = "") -> list[dict]:
    """Links that look like downloadable files, with the name shown beside them."""
    docs, seen = [], set()
    for a in root.find_all("a"):
        href = (a.get("href") or "").strip()
        text = clean(a.get_text(" "))
        if not _real_href(href):
            continue
        looks_like_file = bool(DOC_EXT.search(href)) or bool(a.get("download") is not None)
        hinted = "download" in text.lower() or (DOC_HINT.search(href) and "download" in (href + text).lower())
        if not (looks_like_file or hinted):
            continue
        url = urljoin(base_url, href)
        if url in seen:
            continue
        seen.add(url)
        name = text
        if not name or name.lower() in ("download", "view", "click here", "(download)"):
            row = a.find_parent(["tr", "li"]) or a.parent
            around = clean(row.get_text(" ")) if row else ""
            around = re.sub(r"\(?\bdownload\b\)?|\bview\b", "", around, flags=re.I).strip(" -:|")
            name = around or href.rsplit("/", 1)[-1]
        docs.append({"name": name[:200], "url": url})

    # Documents made on request by a form with a "Download" submit button, as
    # promise.lk does for the invitation of an e-quotation ("IFe-Q Document").
    for form in root.find_all("form"):
        submit = next(
            (b for b in form.find_all(["input", "button"])
             if (b.get("type") or ("submit" if b.name == "button" else "")).lower() == "submit"
             and "download" in clean(b.get("value") or b.get_text(" ")).lower()),
            None,
        )
        if submit is None or not form.get("action"):
            continue
        url = urljoin(base_url, form["action"])
        if url in seen:
            continue
        seen.add(url)
        data = {i["name"]: i.get("value", "") for i in form.find_all("input")
                if i.get("name") and (i.get("type") or "text").lower() in ("hidden", "text")}
        if submit.get("name"):
            data[submit["name"]] = submit.get("value") or clean(submit.get_text(" "))
        label = clean(" ".join(t for t in form.find_all(string=True) if t.parent.name not in ("button", "script", "style")))
        label = re.sub(r"\bdownload\b", "", label, flags=re.I).strip(" -:|") or "Document"
        docs.append({"name": label[:200], "url": url, "method": (form.get("method") or "get").lower(), "form": data})
    return docs


def find_cpv(soup: BeautifulSoup) -> list[dict]:
    """Rows of any table that looks like the 'CPV Codes' table."""
    out = []
    for table in parse_tables(soup):
        # promise.lk puts "CPV Codes" in a box title above a table with no headings.
        heads = " ".join(table["headers"]).lower()
        if "cpv" not in heads and "cpv" not in table["heading"].lower():
            continue
        for row in table["rows"]:
            code = next((c for c in row["cells"] if re.fullmatch(r"\d{8}(-\d)?", c.strip())), None)
            if code:
                rest = [c for c in row["cells"] if c != code and not c.isdigit()]
                out.append({"code": code, "description": rest[0] if rest else ""})
    return out


def _page_title(soup: BeautifulSoup) -> str:
    for tag in ("h1", "h2", "h3", "h4"):
        for node in soup.find_all(tag):
            text = clean(node.get_text(" "))
            if 12 <= len(text) <= 400 and not re.search(r"procurement (notice|award|information)s?$", text, re.I):
                return text
    return ""


def _finish(record: dict, kind: str) -> dict:
    for field in DATE_FIELDS:
        if record.get(field):
            parsed = parse_date(record[field])
            record[field + "_text"] = record[field]
            record[field] = iso(parsed)
    for field in AMOUNT_FIELDS:
        if record.get(field):
            record[field + "_text"] = record[field]
            record[field] = parse_amount(record[field])
    if kind == "award":
        if record.get("bids_received"):
            record["bids_received"] = parse_int(record["bids_received"])
        if record.get("currency"):
            record["currency"] = parse_currency(record["currency"]) or clean(record["currency"])[:10]
        elif record.get("value_text"):
            record["currency"] = parse_currency(record["value_text"])
    if record.get("ref"):
        record["ref"] = find_ref(record["ref"]) or clean(record["ref"])
    return record


# Fields that belong to one lot of an award. promise.lk shows them in a table
# with one row per package or lot, under the award's own label/value table.
LOT_FIELDS = ("lot", "bids_received", "supplier_name", "supplier_reg_no", "supplier_address",
              "currency", "value", "value_lkr", "award_date", "remarks")


def parse_lots(soup: BeautifulSoup) -> list[dict]:
    """Rows of an award's lots table, each as a dict of award fields."""
    lots = []
    for table in parse_tables(soup):
        if not table["headers"]:
            continue
        columns = []
        for head in table["headers"]:
            matched, _ = _match_fields([(head, "x")], AWARD_FIELDS)
            columns.append(next(iter(matched), None))
        if not {"supplier_name", "bids_received"} & set(columns):
            continue
        for row in table["rows"]:
            lot = {}
            for field, value in zip(columns, row["cells"]):
                if field in LOT_FIELDS and value not in ("", "-", "–", "N/A"):
                    lot.setdefault(field, value)
            if lot:
                lots.append(_finish(lot, "award"))
    return lots


def split_lots(award: dict) -> list[dict]:
    """One record per lot: the award's own fields, overlaid with the lot's.

    An award with a single lot (or none listed) stays one record.
    """
    lots = award.get("lots") or []
    if len(lots) <= 1:
        return [award]
    out = []
    for i, lot in enumerate(lots, 1):
        record = {k: v for k, v in award.items() if k != "lots" and k not in LOT_FIELDS and not k.startswith(LOT_FIELDS)}
        for shared in ("award_date", "award_date_text", "currency"):     # kept when the lot row leaves them out
            if award.get(shared) and shared not in lot:
                record[shared] = award[shared]
        record.update(lot)
        record["lot"] = lot.get("lot") or str(i)
        record["lot_of"] = len(lots)
        out.append(record)
    return out


def parse_notice(html: str, base_url: str = "", notice_type: str = "", list_row: dict | None = None) -> dict:
    soup = soup_of(html)
    for junk in soup(["script", "style", "noscript"]):
        junk.decompose()
    record, raw = _match_fields(extract_pairs(soup), NOTICE_FIELDS)
    if list_row:
        row_record, _ = _match_fields(
            [(k, v) for k, v in list_row.items() if not k.startswith("_")], NOTICE_FIELDS
        )
        for field, value in row_record.items():
            record.setdefault(field, value)
        if list_row.get("_key"):
            record.setdefault("ref", list_row["_key"])
        # The list's own "Status" (e.g. "E-Procurement Ready to Open") is the
        # notice's stage; the record's status is the Active/Closed filter.
        for column, field in (("Status", "portal_status"), ("Version", "portal_version")):
            if list_row.get(column):
                record[field] = clean(list_row[column])
        if list_row.get("_status"):
            record["status"] = list_row["_status"]
    if not record.get("title"):
        record["title"] = _page_title(soup) or clean(record.get("description", ""))[:200]
    record = _finish(record, "notice")
    record["notice_type"] = notice_type
    record["cpv_codes"] = find_cpv(soup)
    record["documents"] = find_documents(soup, base_url)
    record["source_url"] = base_url
    record["raw_fields"] = raw
    return record


def parse_award(html: str, base_url: str = "", list_row: dict | None = None) -> dict:
    soup = soup_of(html)
    for junk in soup(["script", "style", "noscript"]):
        junk.decompose()
    record, raw = _match_fields(extract_pairs(soup), AWARD_FIELDS)
    if list_row:
        row_record, _ = _match_fields(
            [(k, v) for k, v in list_row.items() if not k.startswith("_")], AWARD_FIELDS
        )
        for field, value in row_record.items():
            record.setdefault(field, value)
        if list_row.get("_key") and str(list_row["_key"]).upper().startswith("AW"):
            record.setdefault("ref", list_row["_key"])
    record = _finish(record, "award")
    lots = parse_lots(soup)
    if len(lots) == 1:
        for field, value in lots[0].items():
            record.setdefault(field, value)
    record["lots"] = lots
    record["documents"] = find_documents(soup, base_url)
    record["source_url"] = base_url
    record["raw_fields"] = raw
    return record


# ---------------------------------------------------------------------------
# Structure report used by the `probe` command
# ---------------------------------------------------------------------------

def describe_page(html: str) -> str:
    """A plain-text description of a page for tuning the scraper."""
    soup = soup_of(html)
    lines = [f"title: {clean(soup.title.get_text()) if soup.title else '(none)'}"]
    for i, table in enumerate(parse_tables(soup), 1):
        lines.append(f"table {i}: {len(table['rows'])} rows, headers = {table['headers']}")
        if table["rows"]:
            first = table["rows"][0]
            lines.append(f"  first row: {first['cells']}")
            lines.append(f"  row links: {first['links']}")
    for form in soup.find_all("form"):
        lines.append(f"form action={form.get('action')!r} method={form.get('method')!r}")
    for select in soup.find_all("select"):
        options = [clean(o.get_text()) for o in select.find_all("option")][:12]
        lines.append(f"select name={select.get('name')!r} id={select.get('id')!r} options={options}")
    pager = [
        clean(a.get_text(" "))
        for a in soup.find_all(["a", "button", "li"])
        if re.search(r"paginat|page-link|page-item|next|prev", " ".join(a.get("class") or []) + (a.get("id") or ""), re.I)
    ]
    lines.append(f"pagination controls: {pager[:20]}")
    pairs = extract_pairs(soup)
    lines.append(f"label/value pairs found: {len(pairs)}")
    for label, value in pairs[:60]:
        lines.append(f"  {label!r}: {value[:100]!r}")
    docs = find_documents(soup)
    lines.append(f"document links found: {len(docs)}")
    for doc in docs[:20]:
        lines.append(f"  {doc}")
    return "\n".join(lines)
