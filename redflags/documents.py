"""Read bidding documents and pull out the facts the red flags need.

Text comes from PDF and Word files. Scanned PDFs have no text layer; they are
marked ``needs_ocr`` and left for a later OCR step.

Every fact keeps the sentence it came from (``evidence``), so a person can
check it against the document before relying on it.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

from .util import clean, iso, parse_amount, parse_currency, parse_date

TEXT_LIMIT = 400_000


def extract_text(path: str | Path) -> dict:
    """Return {"text", "pages", "needs_ocr", "error"} for one file."""
    path = Path(path)
    suffix = path.suffix.lower()
    out = {"text": "", "pages": 0, "needs_ocr": False, "error": ""}
    if suffix not in (".pdf", ".docx", ".txt", ".csv", ".htm", ".html", ".zip"):
        # No useful extension: decide from the first bytes of the file.
        try:
            with open(path, "rb") as fh:
                head = fh.read(8)
        except OSError:
            head = b""
        if head.startswith(b"%PDF"):
            suffix = ".pdf"
        elif head.startswith(b"PK"):
            suffix = ".docx" if _is_docx(path) else ".zip"
    try:
        if suffix == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            out["pages"] = len(reader.pages)
            parts = []
            for number, page in enumerate(reader.pages, 1):
                try:
                    parts.append(f"\n[page {number}]\n" + (page.extract_text() or ""))
                except Exception:  # one damaged page should not lose the document
                    parts.append(f"\n[page {number}]\n")
                if sum(len(p) for p in parts) > TEXT_LIMIT:
                    break
            out["text"] = "".join(parts)
            letters = len(re.sub(r"\[page \d+\]|\s", "", out["text"]))
            out["needs_ocr"] = out["pages"] > 0 and letters < 40 * out["pages"]
        elif suffix == ".docx":
            import docx

            document = docx.Document(str(path))
            parts = [p.text for p in document.paragraphs]
            for table in document.tables:
                for row in table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells))
            out["text"] = "\n".join(parts)[:TEXT_LIMIT]
        elif suffix in (".txt", ".csv", ".htm", ".html"):
            out["text"] = path.read_text(encoding="utf-8", errors="replace")[:TEXT_LIMIT]
        elif suffix == ".zip":
            with zipfile.ZipFile(path) as archive:
                out["text"] = "Archive contents: " + "; ".join(archive.namelist()[:200])
        else:
            out["error"] = f"unsupported file type {suffix or '(none)'}"
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
    return out


def _is_docx(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            return "word/document.xml" in archive.namelist()
    except zipfile.BadZipFile:
        return False


# ---------------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------------

MONEY = r"(Rs\.?|LKR|SLR|US\s?\$|USD|EUR|€|GBP|£)\s*\.?\s*([\d][\d,.]*\d(?:\s*(?:million|mn|billion|bn))?)(?:\s*/[-=])?"
DATE = (
    r"(\d{1,2}(?:st|nd|rd|th)?[ \-,]+(?:of\s+)?[A-Za-z]{3,9}\.?[ \-,]+\d{4}"
    r"|[A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}"
    r"|\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{2}-\d{2})"
)


def _sentence(text: str, start: int, end: int, pad: int = 140) -> str:
    a = max(0, start - pad)
    b = min(len(text), end + pad)
    return ("…" if a else "") + clean(text[a:b]) + ("…" if b < len(text) else "")


def _first(patterns: list[str], text: str):
    for pattern in patterns:
        m = re.search(pattern, text, re.I | re.S)
        if m:
            return m
    return None


def find_document_fee(text: str) -> dict | None:
    """The non-refundable charge for obtaining the bidding documents."""
    patterns = [
        r"non[-\s]?refundable\s+(?:\w+\s+){0,4}?(?:fee|deposit|payment|charge|amount)s?\s+(?:\w+\s+){0,3}?" + MONEY,
        MONEY + r"[^.]{0,80}?non[-\s]?refundable",
        r"bid(?:ding)?\s+document\s+(?:charges?|fees?|cost)\s*[:\-]?\s*" + MONEY,
        r"(?:cost|price|fee)\s+of\s+(?:the\s+)?bid(?:ding)?\s+documents?\s*(?:is|will be|shall be|:)?\s*" + MONEY,
        r"document(?:ation)?\s+fee\s*(?:of|is|:)?\s*" + MONEY,
    ]
    m = _first(patterns, text)
    if not m:
        return None
    amount = parse_amount(m.group(2))
    if amount is None:
        return None
    return {
        "amount": amount,
        "currency": parse_currency(m.group(1)) or "LKR",
        "evidence": _sentence(text, m.start(), m.end()),
    }


def find_bid_security(text: str) -> dict | None:
    m = _first(
        [
            r"bid\s+(?:security|bond|guarantee)[^.]{0,160}?" + MONEY,
            MONEY + r"[^.]{0,60}?bid\s+(?:security|bond)",
        ],
        text,
    )
    if not m:
        return None
    groups = [g for g in m.groups() if g]
    amount = parse_amount(groups[1]) if len(groups) >= 2 else None
    if amount is None:
        return None
    return {"amount": amount, "currency": parse_currency(groups[0]) or "LKR", "evidence": _sentence(text, m.start(), m.end())}


def find_estimate(text: str) -> dict | None:
    """An estimated cost, if the buyer printed one."""
    m = _first(
        [
            r"(?:total\s+cost\s+estimate|engineer'?s?\s+estimate|estimated\s+(?:cost|value|contract\s+value|amount)|cost\s+estimate)"
            r"[^.\d]{0,80}?" + MONEY
        ],
        text,
    )
    if not m:
        return None
    amount = parse_amount(m.group(2))
    if amount is None or amount < 1000:
        return None
    return {"amount": amount, "currency": parse_currency(m.group(1)) or "LKR", "evidence": _sentence(text, m.start(), m.end())}


OTHER_DATE_WORDS = (r"clos(?:e|ing)|opening|valid|validity|deadline|until|up\s+to|before|"
                    r"delivery|submission|expir|bid\s+fee|issued?\s+(?:from|till|until)")


def find_document_date(text: str) -> dict | None:
    """The date printed on the invitation (looked for on the first page only)."""
    first_page = text[:6000]
    for pattern in [r"(?:dated?|date)\s*[:\-]?\s*" + DATE, r"\n\s*" + DATE + r"\s*\n", DATE]:
        for m in re.finditer(pattern, first_page, re.I):
            # The first page also carries closing, opening and validity dates;
            # those are not the date of the invitation.
            before = first_page[max(0, m.start() - 90):m.start()]
            if re.search(OTHER_DATE_WORDS, before, re.I):
                continue
            parsed = parse_date(m.group(1))
            if parsed:
                return {"date": iso(parsed), "evidence": _sentence(first_page, m.start(), m.end(), 80)}
    return None


def find_bid_validity(text: str) -> dict | None:
    m = _first(
        [
            r"bids?\s+(?:shall|must|should|will)?\s*(?:be|remain)?\s*valid\s+(?:up\s+to|until|till|upto)\s+" + DATE,
            r"(?:bid\s+)?validity\s+(?:period\s+)?(?:up\s+to|until|till|upto)\s+" + DATE,
            r"valid\s+(?:up\s+to|until|till|upto)\s+" + DATE,
        ],
        text,
    )
    if m:
        parsed = parse_date(m.group(1))
        if parsed:
            return {"until": iso(parsed), "days": None, "evidence": _sentence(text, m.start(), m.end())}
    m = _first(
        [
            r"bids?\s+(?:shall|must|should|will)?\s*(?:be|remain)?\s*valid\s+for\s+(?:a\s+period\s+of\s+)?(\d{2,3})\s*(?:\(\w+\)\s*)?days",
            r"(?:bid\s+)?validity\s+period[^.\d]{0,60}?(\d{2,3})\s*(?:\(\w+\)\s*)?days",
        ],
        text,
    )
    if m:
        return {"until": None, "days": int(m.group(1)), "evidence": _sentence(text, m.start(), m.end())}
    return None


RATED = [
    r"merit\s+points?", r"weight(?:age|ing|ed)?\s+(?:of|for)\s+\d", r"\d{1,3}\s*%\s*(?:for|of)?\s*(?:the\s+)?(?:technical|quality)",
    r"technical\s+(?:score|marks|points)", r"quality\s+(?:and|&)\s+cost\s+based", r"\bQCBS\b",
    r"points?\s+(?:system|scheme|will be (?:given|awarded|allocated))", r"scor(?:e|ing)\s+(?:criteria|system|sheet|matrix)",
    r"marks?\s+(?:will be|shall be)\s+(?:given|awarded|allocated)", r"most\s+economically\s+advantageous",
]
PRICE_ONLY = [
    r"lowest\s+evaluated\s+(?:substantially\s+responsive\s+)?bid", r"lowest\s+(?:responsive\s+)?(?:priced?|bid|quotation)",
    r"pass\s*[/-]\s*fail", r"substantially\s+responsive\s+lowest",
]


def find_award_criteria(text: str) -> dict | None:
    rated = [(m.start(), m.end()) for p in RATED for m in re.finditer(p, text, re.I)]
    price = [(m.start(), m.end()) for p in PRICE_ONLY for m in re.finditer(p, text, re.I)]
    if not rated and not price:
        return None
    weight = None
    m = re.search(r"(\d{1,3})\s*%\s*(?:for|of|to)?\s*(?:the\s+)?(?:technical|quality)", text, re.I)
    if m and 0 < int(m.group(1)) <= 100:
        weight = int(m.group(1))
    if len(rated) >= 2 or (rated and not price) or weight:
        span = min(rated) if rated else (m.start(), m.end())
        return {"type": "rated", "non_price_weight": weight, "evidence": _sentence(text, *span)}
    span = min(price)
    return {"type": "price", "non_price_weight": None, "evidence": _sentence(text, *span)}


def find_eligibility(text: str) -> list[dict]:
    """Experience and financial thresholds a bidder must meet."""
    patterns = [
        r"(?:at\s+least|minimum(?:\s+of)?|not\s+less\s+than|more\s+than)\s+\d{1,2}\s+years?[^.;]{0,120}",
        r"(?:average\s+)?annual\s+turnover[^.;]{0,160}?" + MONEY + r"[^.;]{0,40}",
        r"(?:net\s+)?liquid\s+assets[^.;]{0,160}?" + MONEY + r"[^.;]{0,40}",
        r"(?:supplied|completed|executed)\s+at\s+least[^.;]{0,160}",
        r"registered\s+(?:under|with)[^.;]{0,120}",
        r"\b(?:ISO|CIDA|ICTAD)\b[^.;]{0,100}(?:certif|grade|regist)[^.;]{0,60}",
    ]
    found, seen = [], set()
    for pattern in patterns:
        for m in re.finditer(pattern, text, re.I | re.S):
            snippet = clean(m.group())[:260]
            key = snippet[:60].lower()
            if key in seen:
                continue
            seen.add(key)
            found.append({"text": snippet})
            if len(found) >= 12:
                return found
    return found


def find_contacts(text: str) -> dict:
    emails = sorted(set(re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)))[:10]
    phones = sorted(set(clean(p) for p in re.findall(r"(?:\+94|0)[\s-]?\d{2}[\s-]?\d{3}[\s-]?\d{4}\b", text)))[:10]
    return {"emails": emails, "phones": phones}


# Wording seen on promise.lk includes the portal's own "IFe-Q" (Invitation for
# e-Quotation) form, with its Data Sheet, e-Quotation Submission Form and Price
# Schedule, and notices headed "Bid Invitation".
SECTION_TESTS = {
    "tender_notice": r"invitation\s+(?:for|to)\s+(?:bids?|e-?\s?quotations?|quotations?)|bid\s+invitation|\bife-?q\b|"
                     r"procurement\s+notice|request\s+for\s+(?:quotations?|proposals?|bids?)",
    "bidding_documents": r"instructions?\s+to\s+(?:bidders|tenderers|vendors)|bid(?:ding)?\s+data\s+sheet|bidding\s+forms?|"
                         r"form\s+of\s+bid|(?:bid|e-?\s?quotation|quotation)\s+submission\s+form",
    "technical_specifications": r"technical\s+specifications?|schedule\s+of\s+(?:requirements|supply)|bill\s+of\s+quantities|"
                                r"scope\s+of\s+(?:work|services)|functional\s+requirements|terms\s+of\s+reference",
    "evaluation_criteria": r"evaluation\s+(?:and\s+qualification\s+)?criteria|qualification\s+criteria|award\s+criteria|"
                           r"evaluation\s+of\s+bids|evaluation\s+and\s+award\s+will\s+be\s+made|award\s+will\s+be\s+made\s+(?:to|for|on)",
}


def find_sections(text: str, names: list[str]) -> dict:
    """Which of the four key document types are present, by content or file name."""
    haystack = text + "\n" + "\n".join(names)
    return {key: bool(re.search(pattern, haystack, re.I)) for key, pattern in SECTION_TESTS.items()}


def analyse(texts: list[dict]) -> dict:
    """Combine the facts from all of one notice's documents.

    ``texts`` is a list of {"name": ..., "text": ..., "needs_ocr": ...}.
    The invitation is searched first because it carries the dates and fee.
    """
    ordered = sorted(texts, key=lambda d: 0 if re.search(r"invitation|ifb|notice", d.get("name", ""), re.I) else 1)
    joined = "\n\n".join(d.get("text", "") for d in ordered)
    names = [d.get("name", "") for d in texts]
    # Page markers alone ("[page 1] ... [page 32]") are not text: a scan is not read.
    readable = [d for d in texts if not d.get("needs_ocr")
                and len(re.sub(r"\[page \d+\]|\s", "", d.get("text", ""))) > 200]
    facts = {
        "documents_read": len(readable),
        "documents_needing_ocr": sum(1 for d in texts if d.get("needs_ocr")),
        "characters": len(joined),
        "sections": find_sections(joined, names),
    }
    if not readable:
        return facts
    first_doc = ordered[0].get("text", "") if ordered else ""
    facts.update(
        document_fee=find_document_fee(joined),
        bid_security=find_bid_security(joined),
        estimate=find_estimate(joined),
        document_date=find_document_date(first_doc) if first_doc else None,
        bid_validity=find_bid_validity(joined),
        award_criteria=find_award_criteria(joined),
        eligibility=find_eligibility(joined),
        contacts=find_contacts(joined),
    )
    return facts
