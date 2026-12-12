"""Have a language model read each notice's documents and report the facts the flags need.

The model only *finds* things. Every finding must quote the document, and a
finding whose quote cannot be found in the document's text is thrown away. The
flag rules in ``flags/engine.py`` still make every decision.

The model's findings are merged with the keyword search in ``documents.py``:

* a required section counts as present if either one found it (a missed section
  is a red flag, so the model can add a section but never remove one);
* for a value (fee, bid security, dates ...) the model's checked finding is used
  in place of the keyword one, because it reads the sentence rather than
  matching a pattern near it.

Scanned PDFs have no text, so their pages are sent as pictures. A finding
from a scan cannot be checked against text and is marked as such.

Any service that speaks the OpenAI-style chat completions API works: OpenRouter,
Qwen Cloud (Alibaba Model Studio) or a model running on this PC with Ollama.
The service, model and key are set under ``ai:`` in config/settings.yaml.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

from .util import clean, iso, parse_amount, parse_currency, parse_date, read_json, safe_name, write_json

PROMPT_VERSION = "1"

SECTIONS = {
    "tender_notice": "the invitation or advertisement itself (Invitation for Bids, Invitation for Quotations, "
                     "IFB, IFe-Q, bid invitation, procurement notice)",
    "bidding_documents": "the bidding document bidders fill in and follow: instructions to bidders, bid data sheet, "
                         "bid or quotation submission form, form of bid, price schedule to complete",
    "technical_specifications": "what is being bought: technical specifications, schedule of requirements, "
                                "bill of quantities, scope of work, terms of reference",
    "evaluation_criteria": "how bids will be evaluated and how the winner will be chosen",
}

SYSTEM_PROMPT = """You read Sri Lankan public procurement documents for researchers who check them for red flags.
The documents may be in English, Sinhala or Tamil, and some pages may be scanned images.

Report only what the documents say. Do not guess and do not use outside knowledge.
Every finding must carry a short quote (under 300 characters) copied exactly, character for character,
from the document it came from, in the document's own language, and the number of that document.
If something is not in the documents, give null (or found: false for a section).

The four sections:
""" + "\n".join(f"- {key}: {text}" for key, text in SECTIONS.items()) + """

A notice that only says the bidding document can be bought or collected somewhere else does not contain
the bidding document. Count a section as found only if its content is in these documents.

Answer with one JSON object and nothing else, in exactly this shape:
{
  "sections": {
    "tender_notice": {"found": true, "document": 1, "quote": "..."},
    "bidding_documents": {"found": false, "document": null, "quote": null},
    "technical_specifications": {...},
    "evaluation_criteria": {...}
  },
  "invitation_date": {"date": "YYYY-MM-DD", "document": 1, "quote": "..."} or null,
  "document_fee": {"amount": 2000, "currency": "LKR", "document": 1, "quote": "..."} or null,
  "bid_security": {"amount": 50000, "currency": "LKR", "document": 1, "quote": "..."} or null,
  "estimate": {"amount": 4500000, "currency": "LKR", "document": 1, "quote": "..."} or null,
  "bid_validity": {"days": 91, "until": "YYYY-MM-DD" or null, "document": 1, "quote": "..."} or null,
  "award_criteria": {"type": "price" or "rated", "non_price_weight": 30 or null, "document": 1, "quote": "..."} or null,
  "eligibility": [{"document": 1, "quote": "..."}],
  "bidding_document_sold_separately": {"document": 1, "quote": "..."} or null
}

Meanings:
- invitation_date: the date printed on the invitation as its date of issue. Not a closing, opening, validity or delivery date.
- document_fee: the non-refundable fee charged for the bidding documents.
- bid_security: the bid security, bid bond or bid guarantee required.
- estimate: an estimated cost or engineer's estimate, if printed.
- bid_validity: how long bids must remain valid (days, or a date).
- award_criteria: "price" if the award goes to the lowest evaluated or lowest priced compliant bid,
  "rated" if bids are scored with points, marks or weights for non-price factors. non_price_weight is the
  percentage given to non-price factors, if stated.
- eligibility: conditions bidders must meet (years of experience, turnover, similar contracts, registration).
  At most 8, each its own quote.
- bidding_document_sold_separately: the sentence saying the bidding document must be bought or collected elsewhere.
"""


class AIError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Settings and the service
# ---------------------------------------------------------------------------

def config(settings: dict) -> dict:
    cfg = {
        "enabled": False,
        "base_url": "https://openrouter.ai/api/v1",
        "model": "qwen/qwen4-35b-a3b",
        "api_key_env": "OPENROUTER_API_KEY",
        "max_chars_per_notice": 300_000,
        "max_scan_pages": 12,
        "workers": 4,
        "timeout_seconds": 300,
        "max_notices_per_run": 0,
    }
    cfg.update(settings.get("ai") or {})
    return cfg


def api_key(cfg: dict) -> str:
    name = cfg.get("api_key_env") or ""
    return os.environ.get(name, "") if name else ""


def ready(cfg: dict) -> tuple[bool, str]:
    """Whether the AI reading can run, and if not, why not (in plain words)."""
    if not cfg.get("enabled"):
        return False, "AI reading is switched off (ai: enabled: false in config/settings.yaml)."
    local = re.search(r"//(localhost|127\.0\.0\.1)[:/]", cfg.get("base_url", ""))
    if not local and not api_key(cfg):
        return False, f"AI reading is switched on but the key is missing: set the {cfg.get('api_key_env')} environment variable."
    return True, ""


def call_model(cfg: dict, messages: list[dict]) -> tuple[str, dict]:
    """Send one chat request. Returns (reply text, token usage)."""
    headers = {"Content-Type": "application/json"}
    key = api_key(cfg)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if "openrouter.ai" in cfg["base_url"]:
        headers["X-Title"] = "procurement red-flag tracker"
    body = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": 0,
        "max_tokens": 16000,          # room for a model that thinks before it answers
        "response_format": {"type": "json_object"},
    }
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    last = ""
    for attempt in range(4):
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=cfg["timeout_seconds"])
        except requests.RequestException as exc:
            last = f"{type(exc).__name__}: {exc}"
        else:
            if resp.status_code == 200:
                data = resp.json()
                choices = data.get("choices") or []
                if not choices:
                    raise AIError(f"the service returned no answer: {str(data)[:200]}")
                return choices[0].get("message", {}).get("content") or "", data.get("usage") or {}
            last = f"http {resp.status_code}: {resp.text[:300]}"
            if resp.status_code == 400 and "response_format" in body and "response_format" in resp.text:
                body.pop("response_format")             # some services do not offer the JSON switch; the prompt asks for JSON anyway
                continue
            if resp.status_code in (400, 401, 402, 403, 404):
                break                                   # retrying will not help
        time.sleep(5 * (attempt + 1))
    raise AIError(last)


def parse_reply(text: str) -> dict:
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise AIError("the answer was not JSON")
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        raise AIError(f"the answer was not valid JSON ({exc.msg})") from exc


# ---------------------------------------------------------------------------
# What is sent
# ---------------------------------------------------------------------------

def scan_images(path: Path, max_pages: int) -> list[str]:
    """Render the first pages of a scanned PDF as JPEG data URLs."""
    import pypdfium2 as pdfium

    urls = []
    pdf = pdfium.PdfDocument(str(path))
    try:
        for index in range(min(len(pdf), max_pages)):
            page = pdf[index]
            image = page.render(scale=150 / 72).to_pil().convert("L")
            image.thumbnail((1600, 1600))
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=70)
            urls.append("data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii"))
    finally:
        pdf.close()
    return urls


def build_messages(notice: dict, docs: list[dict], cfg: dict) -> tuple[list[dict], dict]:
    """``docs``: [{"name", "text", "needs_ocr", "path", "pages"}] in order. Returns (messages, what was sent)."""
    header = [
        f"Notice {notice.get('ref')}: {clean(notice.get('title'))}",
        f"Procuring entity: {clean(notice.get('procuring_entity'))}",
        f"Method: {clean(notice.get('procurement_method'))}",
        f"Bidding start on the portal: {notice.get('start') or 'not shown'}; closing: {notice.get('closing') or 'not shown'}",
        f"{len(docs)} document(s) follow.",
    ]
    content: list[dict] = [{"type": "text", "text": "\n".join(header)}]
    budget = int(cfg["max_chars_per_notice"])
    sent = {"documents": [], "truncated": False, "scan_pages": 0}
    for number, doc in enumerate(docs, 1):
        title = f"\n\n=== Document {number}: {doc['name']} ==="
        if doc.get("needs_ocr") and doc.get("path") and str(doc["path"]).lower().endswith(".pdf"):
            try:
                images = scan_images(Path(doc["path"]), int(cfg["max_scan_pages"]))
            except Exception as exc:  # a damaged scan should not stop the other documents
                content.append({"type": "text", "text": title + f"\n(scanned, could not be opened: {type(exc).__name__})"})
                sent["documents"].append({"number": number, "name": doc["name"], "kind": "unreadable"})
                continue
            whole = bool(doc.get("pages")) and len(images) >= int(doc["pages"])
            content.append({"type": "text", "text": title + f"\n(scanned: {len(images)} page image(s) follow"
                            + ("" if whole else f" of {doc.get('pages') or '?'}") + ")"})
            content.extend({"type": "image_url", "image_url": {"url": url}} for url in images)
            sent["scan_pages"] += len(images)
            sent["documents"].append({"number": number, "name": doc["name"], "kind": "scan", "whole": whole})
            continue
        text = doc.get("text") or ""
        if len(text) > budget:
            text, sent["truncated"] = text[:max(budget, 0)], True
        budget -= len(text)
        content.append({"type": "text", "text": title + "\n" + text})
        sent["documents"].append({"number": number, "name": doc["name"], "kind": "text", "chars": len(text)})
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": content}]
    return messages, sent


# ---------------------------------------------------------------------------
# Checking the answer
# ---------------------------------------------------------------------------

def _norm(text: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text or "").lower())


def quote_found(quote: str, text: str) -> bool:
    """True if every part of the quote (split at '...') appears in the text, ignoring spacing and punctuation."""
    if not quote or not text:
        return False
    haystack = _norm(text)
    parts = [_norm(p) for p in re.split(r"\.\.\.|…", quote)]
    parts = [p for p in parts if p]
    if not parts or sum(len(p) for p in parts) < 6:
        return False
    return all(p in haystack for p in parts)


def amount_in_quote(amount, quote: str) -> bool:
    if amount is None:
        return False
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return False
    for m in re.finditer(r"\d[\d,.]*\d|\d", quote or ""):
        value = parse_amount(quote[m.start():m.end() + 12])
        if value is not None and abs(value - amount) < 0.5:
            return True
    return False


def check(answer: dict, docs: list[dict], sent: dict) -> dict:
    """Keep only findings whose quote is in the document they name. Returns the checked findings."""
    kinds = {d["number"]: d for d in sent["documents"]}
    rejected: list[str] = []

    def source(item: dict, what: str):
        """Return 'text' or 'scan' if the item's quote is good, else None."""
        if not isinstance(item, dict):
            return None
        quote = clean(item.get("quote"))
        try:
            number = int(item.get("document"))
        except (TypeError, ValueError):
            number = None
        candidates = [number] if number in kinds else list(kinds)
        for n in candidates:
            kind = kinds[n]["kind"]
            if kind == "text" and quote_found(quote, docs[n - 1].get("text", "")):
                item["document"] = n
                return "text"
            if kind == "scan" and n == number and quote:
                return "scan"
        rejected.append(f"{what}: quote not found in the documents")
        return None

    out: dict = {"sections": {}, "rejected": rejected}
    for key in SECTIONS:
        item = (answer.get("sections") or {}).get(key)
        if isinstance(item, dict) and item.get("found"):
            how = source(item, f"section {key}")
            if how:
                out["sections"][key] = {"quote": clean(item["quote"]), "document": item.get("document"), "from": how}

    def money_fact(name: str):
        item = answer.get(name)
        how = source(item, name) if item else None
        if not how:
            return None
        if not amount_in_quote(item.get("amount"), item.get("quote", "")):
            rejected.append(f"{name}: the amount is not the one in the quote")
            return None
        return {"amount": float(item["amount"]), "currency": parse_currency(item.get("currency")) or "LKR",
                "evidence": clean(item["quote"]), "by": "ai", "from": how}

    for name in ("document_fee", "bid_security", "estimate"):
        out[name] = money_fact(name)

    item = answer.get("invitation_date")
    if item and source(item, "invitation_date"):
        parsed = parse_date(item.get("date"))
        out["document_date"] = {"date": iso(parsed), "evidence": clean(item["quote"]), "by": "ai"} if parsed else None
    else:
        out["document_date"] = None

    item = answer.get("bid_validity")
    if item and source(item, "bid_validity"):
        until = parse_date(item.get("until")) if item.get("until") else None
        try:
            days = int(item["days"]) if item.get("days") not in (None, "") else None
        except (TypeError, ValueError):
            days = None
        out["bid_validity"] = ({"until": iso(until), "days": None if until else days, "evidence": clean(item["quote"]), "by": "ai"}
                               if (until or days) else None)
    else:
        out["bid_validity"] = None

    item = answer.get("award_criteria")
    if item and item.get("type") in ("price", "rated") and source(item, "award_criteria"):
        weight = item.get("non_price_weight")
        weight = int(weight) if isinstance(weight, (int, float)) and 0 < weight <= 100 else None
        out["award_criteria"] = {"type": item["type"], "non_price_weight": weight if item["type"] == "rated" else None,
                                 "evidence": clean(item["quote"]), "by": "ai"}
    else:
        out["award_criteria"] = None

    out["eligibility"] = [{"text": clean(i["quote"])[:260], "by": "ai"}
                          for i in (answer.get("eligibility") or [])[:8] if source(i, "eligibility")]
    item = answer.get("bidding_document_sold_separately")
    out["sold_separately"] = {"evidence": clean(item["quote"])} if item and source(item, "sold separately") else None
    return out


# ---------------------------------------------------------------------------
# Merging with the keyword facts
# ---------------------------------------------------------------------------

def merge(facts: dict, found: dict, sent: dict) -> dict:
    facts = dict(facts or {})
    sections = dict(facts.get("sections") or {})
    for key in SECTIONS:
        if found["sections"].get(key):
            sections[key] = True
    facts["sections"] = sections
    facts["section_quotes"] = found["sections"]
    for name in ("document_fee", "bid_security", "estimate", "document_date", "bid_validity", "award_criteria"):
        if found.get(name):
            facts[name] = found[name]
        else:
            facts.setdefault(name, None)
    if found.get("eligibility"):
        facts["eligibility"] = found["eligibility"]
    facts["sold_separately"] = found.get("sold_separately")
    # Scans sent whole have now been read.
    whole_scans = sum(1 for d in sent["documents"] if d["kind"] == "scan" and d.get("whole"))
    if whole_scans:
        facts["documents_read"] = int(facts.get("documents_read") or 0) + whole_scans
        facts["documents_needing_ocr"] = max(0, int(facts.get("documents_needing_ocr") or 0) - whole_scans)
    facts["ai"] = {"model": found.get("model"), "rejected": found.get("rejected", []), "truncated": sent.get("truncated", False)}
    return facts


# ---------------------------------------------------------------------------
# Running over notices
# ---------------------------------------------------------------------------

def cache_key(cfg: dict, docs: list[dict]) -> str:
    parts = [PROMPT_VERSION, cfg["model"], str(cfg["max_chars_per_notice"]), str(cfg["max_scan_pages"])]
    parts += sorted(d.get("sha256") or hashlib.sha256((d.get("text") or "").encode()).hexdigest() for d in docs)
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def read_notice(notice: dict, docs: list[dict], cfg: dict, cache_dir: Path) -> tuple[dict, dict, bool]:
    """Returns (checked findings, what was sent, from cache?)."""
    key = cache_key(cfg, docs)
    path = cache_dir / f"{safe_name(notice['ref'])}.json"
    cached = read_json(path)
    if cached and cached.get("key") == key:
        return cached["found"], cached["sent"], True
    messages, sent = build_messages(notice, docs, cfg)
    reply, usage = call_model(cfg, messages)
    found = check(parse_reply(reply), docs, sent)
    found["model"] = cfg["model"]
    write_json(path, {"key": key, "model": cfg["model"], "read_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                      "usage": usage, "sent": sent, "found": found, "reply": reply})
    sent = dict(sent, usage=usage)
    return found, sent, False


def read_all(out_dir: Path, items: list[tuple[dict, list[dict]]], settings: dict, log=print) -> dict:
    """``items``: [(notice, docs)]. Merges findings into each notice's doc_facts in place."""
    cfg = config(settings)
    ok, why = ready(cfg)
    if not ok:
        log(f"  {why}")
        return {"ran": False, "reason": why}
    cache_dir = Path(out_dir) / "ai"
    todo = [(n, d) for n, d in items if d]
    cap = int(cfg.get("max_notices_per_run") or 0)
    if cap:
        # Notices read before cost nothing, so only fresh reads count towards the cap.
        keep = {id(n) for n, d in todo if _is_cached(n, d, cfg, cache_dir)}
        fresh = [n for n, _ in todo if id(n) not in keep]
        if len(fresh) > cap:
            log(f"  {len(fresh) - cap} notices left for the next run (ai: max_notices_per_run is {cap})")
        keep |= {id(n) for n in fresh[:cap]}
        todo = [(n, d) for n, d in todo if id(n) in keep]
    stats = {"ran": True, "read": 0, "cached": 0, "failed": 0, "input_tokens": 0, "output_tokens": 0, "rejected": 0}
    log(f"  AI reading with {cfg['model']}: {len(todo)} notices with documents")
    with ThreadPoolExecutor(max_workers=max(1, int(cfg["workers"]))) as pool:
        futures = {pool.submit(read_notice, n, d, cfg, cache_dir): (n, d) for n, d in todo}
        for done, future in enumerate(as_completed(futures), 1):
            notice, docs = futures[future]
            try:
                found, sent, cached = future.result()
            except Exception as exc:
                stats["failed"] += 1
                log(f"    ! {notice['ref']}: {str(exc).splitlines()[0][:200]}")
                continue
            notice["doc_facts"] = merge(notice.get("doc_facts") or {}, found, sent)
            stats["rejected"] += len(found.get("rejected") or [])
            if cached:
                stats["cached"] += 1
            else:
                stats["read"] += 1
                usage = sent.get("usage") or {}
                stats["input_tokens"] += int(usage.get("prompt_tokens") or 0)
                stats["output_tokens"] += int(usage.get("completion_tokens") or 0)
            if done % 25 == 0:
                log(f"    {done} of {len(todo)} done")
    log(f"  AI reading: {stats['read']} read now, {stats['cached']} unchanged since last time, {stats['failed']} failed; "
        f"{stats['input_tokens']:,} tokens in, {stats['output_tokens']:,} out; {stats['rejected']} findings dropped (quote not in the document)")
    return stats


def _is_cached(notice: dict, docs: list[dict], cfg: dict, cache_dir: Path) -> bool:
    cached = read_json(cache_dir / f"{safe_name(notice['ref'])}.json")
    return bool(cached and cached.get("key") == cache_key(cfg, docs))
