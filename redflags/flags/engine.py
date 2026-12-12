"""Work out the red flags for every contracting process.

A "process" is one notice together with the awards that cite its reference
number (or an award on its own when no notice was found for it).

Each rule returns one of five outcomes:
  flagged   the condition in the flag's definition is met
  review    the evidence is gathered but a person must judge it
  clear     the data is there and the condition is not met
  no_data   a field the rule needs was not published or could not be read
  na        the rule does not apply to this process

A flag is an indicator that something deserves a question. It is not proof
of wrongdoing, and every threshold used here is set in config/settings.yaml.
"""

from __future__ import annotations

import csv
import re
import statistics
from collections import defaultdict
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

from ..util import ROOT, calendar_days, clean, days_between, label_key, money, parse_date, to_lkr
from .catalogue import BY_ID, CATALOGUE


# ---------------------------------------------------------------------------
# Building processes
# ---------------------------------------------------------------------------

def classify_method(text: str | None, settings: dict) -> dict:
    text = clean(text)
    if text:
        for method in settings.get("methods", []):
            if re.search(method["pattern"], text, re.I):
                return {"name": method["name"], "class": method["class"], "min_bid_days": method.get("min_bid_days")}
    return {"name": text or "", "class": "unknown", "min_bid_days": None}


def entity_key(name: str | None) -> str:
    key = label_key(name)
    key = re.sub(r"\b(the|of|and|for|sri lanka|pvt|private|ltd|limited|plc|co|company|gmbh|inc|llc)\b", " ", key)
    return re.sub(r"\s+", " ", key).strip()


def build_processes(notices: list[dict], awards: list[dict], settings: dict) -> list[dict]:
    by_ref: dict[str, list[dict]] = defaultdict(list)
    for award in awards:
        by_ref[clean(award.get("procurement_ref"))].append(award)

    processes = []
    used = set()
    for notice in notices:
        ref = clean(notice.get("ref"))
        linked = by_ref.get(ref, []) if ref else []
        used.update(id(a) for a in linked)
        processes.append(_process(notice, linked, settings))
    for award in awards:
        if id(award) not in used:
            processes.append(_process(None, [award], settings))
    return processes


def _process(notice: dict | None, awards: list[dict], settings: dict) -> dict:
    notice = notice or {}
    first = awards[0] if awards else {}
    method_text = notice.get("procurement_method") or first.get("procurement_method")
    method = classify_method(method_text, settings)
    award_views = []
    for award in awards:
        value_lkr = award.get("value_lkr")
        if value_lkr is None:
            value_lkr = to_lkr(award.get("value"), award.get("currency"), settings)
        award_views.append({
            "ref": award.get("ref"), "date": award.get("award_date"), "supplier": award.get("supplier_name"),
            "supplier_reg_no": award.get("supplier_reg_no"), "value": award.get("value"),
            "currency": award.get("currency"), "value_lkr": value_lkr, "bids_received": award.get("bids_received"),
            "lot": award.get("lot"), "contract_file_no": award.get("contract_file_no"), "url": award.get("source_url"),
        })
    return {
        "id": clean(notice.get("ref")) or clean(first.get("ref")) or "unknown",
        "has_notice": bool(notice),
        "notice_type": notice.get("notice_type") or ("award only" if awards else ""),
        "status": notice.get("status") or "",
        "status_note": notice.get("status_note") or "",
        "title": clean(notice.get("title") or first.get("title") or notice.get("description") or "")[:300] or "(no title published)",
        "procuring_entity": clean(notice.get("procuring_entity") or first.get("procuring_entity")) or "(not published)",
        "method_text": clean(method_text),
        "method": method["name"], "method_class": method["class"], "min_bid_days": method["min_bid_days"],
        "category": clean(notice.get("procurement_type") or first.get("category")),
        "cpv": [c.get("code") for c in notice.get("cpv_codes") or [] if c.get("code")],
        "start": notice.get("start"), "closing": notice.get("closing"), "opening": notice.get("opening"),
        "estimate_lkr": to_lkr(notice.get("estimated_value"), notice.get("currency"), settings),
        "documents": [
            {"name": d.get("name"), "url": d.get("url"), "status": d.get("status", "")} for d in notice.get("documents") or []
        ],
        "documents_checked": bool(notice.get("documents_checked", True)),
        "doc_facts": notice.get("doc_facts") or {},
        "awards": award_views,
        "url": notice.get("source_url") or first.get("source_url") or "",
        "demo": bool(notice.get("demo") or first.get("demo")),
        "flags": [],
    }


# ---------------------------------------------------------------------------
# Rule helpers
# ---------------------------------------------------------------------------

def result(flag_id: str, status: str, summary: str, evidence: list[str] | None = None) -> dict:
    return {"id": flag_id, "status": status, "summary": summary, "evidence": evidence or []}


def quote_line(fact: dict) -> str:
    """The sentence a document fact came from, saying whether the AI reading found it."""
    who = " (found by the AI reading" + (", from a scanned page" if fact.get("from") == "scan" else "") + ")" if fact.get("by") == "ai" else ""
    return f"From the document{who}: “{fact['evidence']}”"


def fmt(date_text: str | None) -> str:
    dt = parse_date(date_text)
    if not dt:
        return "not published"
    return dt.strftime("%d %b %Y %H:%M") if (dt.hour or dt.minute) else dt.strftime("%d %b %Y")


def fences(values: list[float]) -> tuple[float, float] | None:
    if len(values) < 4:
        return None
    q1, _, q3 = statistics.quantiles(values, n=4)
    spread = q3 - q1
    return q1 - 1.5 * spread, q3 + 1.5 * spread


def process_value_lkr(p: dict) -> float | None:
    values = [a["value_lkr"] for a in p["awards"] if a.get("value_lkr")]
    return sum(values) if values else p.get("estimate_lkr")


def first_award(p: dict) -> dict | None:
    dated = [a for a in p["awards"] if a.get("date")]
    return min(dated, key=lambda a: a["date"]) if dated else (p["awards"][0] if p["awards"] else None)


def bids_received(p: dict) -> int | None:
    counts = [a["bids_received"] for a in p["awards"] if a.get("bids_received") is not None]
    return min(counts) if counts else None


def category_key(p: dict) -> str:
    if p["cpv"]:
        return "CPV " + p["cpv"][0][:2]
    return p["category"] or ""


# ---------------------------------------------------------------------------
# Rules for one process at a time
# ---------------------------------------------------------------------------

def r003(p, ctx):
    if not p["has_notice"]:
        return result("R003", "no_data", "No notice was found for this award, so the bidding period is unknown.")
    if p["method_class"] == "direct":
        return result("R003", "na", "Direct contracting has no bidding period.")
    days = calendar_days(p["start"], p["closing"])
    if days is None:
        return result("R003", "no_data", "The notice does not show both a bidding start and a closing date.")
    minimum = p["min_bid_days"] if p["min_bid_days"] is not None else ctx["t"]["default_min_bid_days"]
    basis = p["method"] if p["method_class"] != "unknown" else "an unrecognised method (default applied)"
    evidence = [f"Bidding start: {fmt(p['start'])}", f"Bid closing: {fmt(p['closing'])}", f"Minimum used for {basis}: {minimum} days"]
    if days < minimum:
        return result("R003", "flagged", f"Bidding was open for {days:.0f} days; the minimum used for {basis} is {minimum}.", evidence)
    return result("R003", "clear", f"Bidding was open for {days:.0f} days (minimum used: {minimum}).", evidence)


def r014(p, ctx):
    if not p["has_notice"]:
        return result("R014", "no_data", "No notice was found for this award.")
    if p["method_class"] == "direct":
        return result("R014", "na", "Direct contracting has no bid opening.")
    days = calendar_days(p["start"], p["opening"])
    if days is None:
        return result("R014", "no_data", "The notice does not show both a bidding start and a bid opening date.")
    same = days_between(p["closing"], p["opening"])
    if same is not None and abs(same) < 1 / 24:
        return result("R014", "na", "Bid opening is at the same time as bid closing, so this is counted once, under R003.")
    minimum = p["min_bid_days"] if p["min_bid_days"] is not None else ctx["t"]["default_min_bid_days"]
    evidence = [f"Bidding start: {fmt(p['start'])}", f"Bid opening: {fmt(p['opening'])}", f"Minimum used: {minimum} days"]
    if days < minimum:
        return result("R014", "flagged", f"Bids were opened {days:.0f} days after bidding started; the minimum used is {minimum}.", evidence)
    return result("R014", "clear", f"Bids were opened {days:.0f} days after bidding started.", evidence)


def r004(p, ctx):
    fact = (p["doc_facts"] or {}).get("document_date")
    if not fact or not p["start"]:
        return result("R004", "no_data", "No date could be read from the invitation, or the notice has no bidding start date.")
    late = days_between(p["start"], fact["date"])
    evidence = [f"Bidding start on the portal: {fmt(p['start'])}", f"Date on the invitation: {fmt(fact['date'])}", quote_line(fact)]
    if late is not None and late >= 1:
        return result("R004", "flagged", f"The invitation is dated {late:.0f} days after bidding started.", evidence)
    return result("R004", "clear", "The invitation is dated on or before the start of bidding.", evidence)


def r005(p, ctx):
    if not p["has_notice"]:
        return result("R005", "no_data", "No notice was found for this award.")
    wanted = [("bidding start", p["start"])] + ([("bid closing", p["closing"])] if p["method_class"] != "direct" else [])
    missing_dates = [name for name, value in wanted if not value]
    if not p["documents_checked"]:
        if missing_dates:
            return result("R005", "flagged", "The notice does not show: " + ", ".join(missing_dates) + ".")
        return result("R005", "no_data", "Attachments were not collected for this notice.")
    if not p["documents"]:
        return result("R005", "flagged", "No bidding documents are attached to the notice.",
                      ["The notice page lists no downloadable document."] + ([f"Also not shown: {', '.join(missing_dates)}"] if missing_dates else []))
    facts = p["doc_facts"] or {}
    names = [d["name"] for d in p["documents"]]
    evidence = ["Attached: " + "; ".join(n for n in names if n)]
    blocked = [d for d in p["documents"] if d["status"] and d["status"] != "ok"]
    if blocked and len(blocked) == len(p["documents"]):
        return result("R005", "flagged", "Documents are listed but none could be downloaded without logging in.",
                      evidence + [f"{d['name']}: {d['status']}" for d in blocked])
    if not facts.get("documents_read"):
        if facts.get("documents_needing_ocr"):
            return result("R005", "no_data", "The documents are scanned images and have not been read yet.", evidence)
        return result("R005", "no_data", "The documents have not been read yet.", evidence)
    sections = facts.get("sections") or {}
    labels = {"tender_notice": "tender notice", "bidding_documents": "bidding document",
              "technical_specifications": "technical specifications", "evaluation_criteria": "evaluation criteria"}
    missing = [labels[k] for k in labels if not sections.get(k)]
    for key, item in (facts.get("section_quotes") or {}).items():
        if key in labels:
            evidence.append(f"{labels[key].capitalize()} (found by the AI reading): “{item['quote']}”")
    if missing and facts.get("sold_separately"):
        evidence.append(f"The notice says the bidding document is obtained separately: “{facts['sold_separately']['evidence']}”")
    if missing and not missing_dates and facts.get("documents_needing_ocr"):
        # What was not found may be in the attachments that are scanned images.
        return result("R005", "no_data",
                      "Not found in the readable attachments: " + ", ".join(missing)
                      + f"; {facts['documents_needing_ocr']} attachment(s) are scanned images and have not been read.", evidence)
    if missing or missing_dates:
        parts = []
        if missing:
            parts.append("not found in the attachments: " + ", ".join(missing))
        if missing_dates:
            parts.append("not shown on the notice: " + ", ".join(missing_dates))
        return result("R005", "flagged", "Key information is missing (" + "; ".join(parts) + ").", evidence)
    return result("R005", "clear", "Tender notice, bidding document, technical specifications and evaluation criteria were all found.", evidence)


def r006(p, ctx):
    facts = p["doc_facts"] or {}
    items = facts.get("eligibility") or []
    if not facts.get("documents_read"):
        return result("R006", "no_data", "The bidding documents have not been read.")
    heavy = [i["text"] for i in items if re.search(r"turnover|liquid assets|credit facilit", i["text"], re.I)
             or any(int(n) >= 5 for n in re.findall(r"(\d{1,2})\s+years?", i["text"]))]
    if heavy:
        return result("R006", "review", "The documents set experience or financial thresholds that a person should weigh against the size of the contract.",
                      [f"“{t}”" for t in heavy[:6]])
    if items:
        return result("R006", "clear", "Eligibility conditions were found; none sets a long experience or a financial threshold.", [f"“{i['text']}”" for i in items[:4]])
    return result("R006", "no_data", "No eligibility conditions could be picked out of the documents.")


def r008(p, ctx):
    facts = p["doc_facts"] or {}
    fee = facts.get("document_fee")
    if not facts.get("documents_read"):
        return result("R008", "no_data", "The bidding documents have not been read.")
    if not fee:
        return result("R008", "clear", "No fee for the bidding documents was found in the attachments.")
    fee_lkr = to_lkr(fee["amount"], fee["currency"], ctx["settings"])
    limit = ctx["t"]["max_document_fee_lkr"]
    share_limit = ctx["t"]["max_document_fee_share_of_value"]
    value = process_value_lkr(p)
    evidence = [f"Fee: {money(fee['amount'], fee['currency'])}", quote_line(fee), f"Limit used: LKR {limit:,.0f}"]
    reasons = []
    if fee_lkr is not None and fee_lkr > limit:
        reasons.append(f"above the LKR {limit:,.0f} limit used here")
    if fee_lkr and value and fee_lkr / value > share_limit:
        reasons.append(f"{fee_lkr / value:.2%} of the contract value")
    if value:
        evidence.append(f"Contract or estimated value: LKR {value:,.0f} (fee is {fee_lkr / value:.3%} of it)" if fee_lkr else f"Value: LKR {value:,.0f}")
    if reasons:
        return result("R008", "flagged", f"The fee for the bidding documents is {money(fee['amount'], fee['currency'])}, " + " and ".join(reasons) + ".", evidence)
    return result("R008", "clear", f"The fee for the bidding documents is {money(fee['amount'], fee['currency'])}.", evidence)


def r018(p, ctx):
    bids = bids_received(p)
    if bids is None:
        return result("R018", "no_data", "No award with a count of bids received has been published for this process.")
    if p["method_class"] == "direct":
        return result("R018", "na", "Direct contracting involves one supplier by design.")
    note = "" if p["method_class"] != "unknown" else " The procurement method is not shown, so it is treated as competitive."
    evidence = [f"Total number of bids received: {bids}", f"Procurement method: {p['method_text'] or 'not published'}"]
    if bids == 1:
        return result("R018", "flagged", "Only one bid was received." + note, evidence)
    return result("R018", "clear", f"{bids} bids were received.", evidence)


def r021(p, ctx):
    facts = p["doc_facts"] or {}
    if not facts.get("documents_read"):
        return result("R021", "no_data", "The bidding documents have not been read.")
    criteria = facts.get("award_criteria")
    if not criteria:
        return result("R021", "no_data", "The award criteria could not be picked out of the documents.")
    evidence = [quote_line(criteria)]
    if criteria["type"] == "rated":
        weight = criteria.get("non_price_weight")
        extra = f" Non-price factors carry {weight}%." if weight else ""
        return result("R021", "flagged", "Bids are scored on points or weights rather than on price among compliant bids." + extra, evidence)
    return result("R021", "clear", "The award goes to the lowest evaluated bid among those that meet the requirements.", evidence)


def r046(p, ctx):
    if not ctx["debarred"]:
        return result("R046", "no_data", "No list of debarred suppliers has been loaded (config/debarred_suppliers.csv is empty).")
    if not p["awards"]:
        return result("R046", "no_data", "No award has been published for this process.")
    for award in p["awards"]:
        name, reg = entity_key(award.get("supplier")), clean(award.get("supplier_reg_no")).lower()
        for entry in ctx["debarred"]:
            if (name and name == entry["key"]) or (reg and entry["reg"] and reg == entry["reg"]):
                return result("R046", "flagged", f"{award.get('supplier')} is on the debarred suppliers list.",
                              [f"List entry: {entry['name']}" + (f" ({entry['source']})" if entry["source"] else "")])
    return result("R046", "clear", "The successful bidder is not on the loaded list of debarred suppliers.")


def decision_period(p):
    award = first_award(p)
    if not award or not award.get("date") or not p["closing"]:
        return None, award
    return days_between(p["closing"], award["date"]), award


def r061(p, ctx):
    days, award = decision_period(p)
    if days is None:
        return result("R061", "no_data", "Needs both a bid closing date and an award date.")
    low, _, basis = ctx["decision_limits"].get(p["method"], (ctx["t"]["decision_short_days"], None, "fixed limit"))
    evidence = [f"Bid closing: {fmt(p['closing'])}", f"Date of award ({award['ref']}): {fmt(award['date'])}", f"Lower limit used: {low:.0f} days ({basis})"]
    if days < 0:
        return result("R061", "flagged", f"The award is dated {abs(days):.0f} days before bids closed.", evidence)
    if days < low:
        return result("R061", "flagged", f"The award came {days:.0f} days after bids closed.", evidence)
    return result("R061", "clear", f"The award came {days:.0f} days after bids closed.", evidence)


def r062(p, ctx):
    days, award = decision_period(p)
    if days is None:
        return result("R062", "no_data", "Needs both a bid closing date and an award date.")
    _, high, basis = ctx["decision_limits"].get(p["method"], (None, ctx["t"]["decision_long_days"], "fixed limit"))
    evidence = [f"Bid closing: {fmt(p['closing'])}", f"Date of award ({award['ref']}): {fmt(award['date'])}", f"Upper limit used: {high:.0f} days ({basis})"]
    validity = (p["doc_facts"] or {}).get("bid_validity") or {}
    expired = None
    if validity.get("until"):
        expired = days_between(validity["until"], award["date"])
    elif validity.get("days"):
        expired = days - validity["days"]
    if expired is not None and expired > 0:
        evidence.append(f"Bids were valid until {fmt(validity['until'])}" if validity.get("until") else f"Bids were valid for {validity['days']} days")
        evidence.append(quote_line(validity))
    if days > high:
        tail = f" That is {expired:.0f} days after the bid validity stated in the documents ran out." if expired and expired > 0 else ""
        return result("R062", "flagged", f"The award came {days:.0f} days after bids closed." + tail, evidence)
    return result("R062", "clear", f"The award came {days:.0f} days after bids closed.", evidence)


PER_PROCESS = [r003, r014, r004, r005, r006, r008, r018, r021, r046, r061, r062]


# ---------------------------------------------------------------------------
# Rules that compare processes with each other
# ---------------------------------------------------------------------------

def title_key(title: str) -> str:
    key = label_key(title)
    key = re.sub(r"\b(lot|package|phase|stage|part|no|number|item)\s*\w{0,3}\b", " ", key)
    key = re.sub(r"\b\d+\b", " ", key)
    key = re.sub(r"\b(procurement|supply|supplying|delivery|purchase|purchasing|of|the|for|and|to|installation)\b", " ", key)
    return re.sub(r"\s+", " ", key).strip()


def group_r011(processes, ctx):
    t = ctx["t"]
    out = {}
    by_buyer = defaultdict(list)
    for p in processes:
        if p["has_notice"] and p["start"] and p["method_class"] in ("limited", "direct"):
            by_buyer[entity_key(p["procuring_entity"])].append(p)
    for group in by_buyer.values():
        keys = {p["id"]: title_key(p["title"]) for p in group}
        for p in group:
            if len(keys[p["id"]]) < 8:
                continue
            similar = []
            for q in group:
                if q is p or len(keys[q["id"]]) < 8:
                    continue
                gap = days_between(p["start"], q["start"])
                if gap is None or abs(gap) > t["splitting_window_days"]:
                    continue
                if SequenceMatcher(None, keys[p["id"]], keys[q["id"]]).ratio() >= t["splitting_title_similarity"]:
                    similar.append(q)
            if len(similar) + 1 >= t["splitting_min_notices"]:
                evidence = [f"{q['id']}: {q['title'][:110]} ({q['method']}, started {fmt(q['start'])})" for q in similar[:6]]
                out[p["id"]] = result(
                    "R011", "flagged",
                    f"{len(similar) + 1} similar purchases by this entity started within {t['splitting_window_days']} days of each other, all through {p['method'].lower() or 'a low-competition method'} or a similar method.",
                    evidence,
                )
    for p in processes:
        if p["id"] in out:
            continue
        if not p["has_notice"] or not p["start"]:
            out[p["id"]] = result("R011", "no_data", "Needs a notice with a bidding start date.")
        elif p["method_class"] not in ("limited", "direct"):
            out[p["id"]] = result("R011", "na", "Checked only for low-competition methods; this used open bidding or an unrecognised method.")
        else:
            out[p["id"]] = result("R011", "clear", "No similar purchase by the same entity was found in the same period.")
    return out


def group_r013(processes, ctx):
    t = ctx["t"]
    out = {}
    by_buyer = defaultdict(list)
    for p in processes:
        if p["method_class"] != "unknown":
            by_buyer[entity_key(p["procuring_entity"])].append(p)
    shares = {}
    for buyer, group in by_buyer.items():
        direct = [p for p in group if p["method_class"] == "direct"]
        shares[buyer] = (len(direct), len(group))
    for p in processes:
        buyer = entity_key(p["procuring_entity"])
        direct, total = shares.get(buyer, (0, 0))
        if p["method_class"] == "unknown":
            out[p["id"]] = result("R013", "no_data", "The procurement method is not shown.")
        elif total < t["noncompetitive_min_notices"]:
            out[p["id"]] = result("R013", "no_data", f"Too few procurements with a known method are on record for this entity ({total}; at least {t['noncompetitive_min_notices']} are needed).")
        else:
            share = direct / total
            evidence = [f"{p['procuring_entity']}: {direct} of {total} procurements used direct contracting ({share:.0%})", f"Limit used: {t['noncompetitive_share']:.0%}"]
            if share >= t["noncompetitive_share"] and p["method_class"] == "direct":
                out[p["id"]] = result("R013", "flagged", f"This entity used direct contracting for {share:.0%} of its procurements on record, and this is one of them.", evidence)
            elif share >= t["noncompetitive_share"]:
                out[p["id"]] = result("R013", "na", f"The entity's direct-contracting share is high ({share:.0%}), but this procurement was competitive.", evidence)
            else:
                out[p["id"]] = result("R013", "clear", f"This entity used direct contracting for {share:.0%} of its procurements on record.", evidence)
    return out


def group_r019(processes, ctx):
    t = ctx["t"]
    out = {}
    groups = defaultdict(list)
    for p in processes:
        bids = bids_received(p)
        if bids is not None and p["method_class"] != "direct" and category_key(p):
            groups[category_key(p)].append(bids)
    for p in processes:
        bids = bids_received(p)
        cat = category_key(p)
        if bids is None:
            out[p["id"]] = result("R019", "no_data", "No count of bids received has been published.")
        elif p["method_class"] == "direct":
            out[p["id"]] = result("R019", "na", "Direct contracting involves one supplier by design.")
        elif not cat or len(groups[cat]) < t["low_bidders_min_group"]:
            out[p["id"]] = result("R019", "no_data", f"Too few comparable procurements in category “{cat or 'not published'}” to set a benchmark.")
        else:
            average = statistics.mean(groups[cat])
            evidence = [f"Bids received: {bids}", f"Average for {cat}: {average:.1f} across {len(groups[cat])} procurements", f"Flagged below {t['low_bidders_ratio']:.0%} of the average"]
            if bids == 1:
                out[p["id"]] = result("R019", "na", "A single bid is counted under R018.", evidence)
            elif bids < t["low_bidders_ratio"] * average:
                out[p["id"]] = result("R019", "flagged", f"{bids} bids were received; the average for {cat} is {average:.1f}.", evidence)
            else:
                out[p["id"]] = result("R019", "clear", f"{bids} bids were received; the average for {cat} is {average:.1f}.", evidence)
    return out


def group_r040(processes, ctx):
    t = ctx["t"]
    out = {}
    tally = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))
    names = {}
    for p in processes:
        buyer = entity_key(p["procuring_entity"])
        for award in p["awards"]:
            supplier = entity_key(award.get("supplier"))
            if not supplier:
                continue
            names[supplier] = award.get("supplier")
            tally[buyer][supplier][0] += 1
            tally[buyer][supplier][1] += award.get("value_lkr") or 0
    for p in processes:
        buyer = entity_key(p["procuring_entity"])
        suppliers = [entity_key(a.get("supplier")) for a in p["awards"] if a.get("supplier")]
        total = sum(count for count, _ in tally[buyer].values())
        if not suppliers:
            out[p["id"]] = result("R040", "no_data", "No award naming a successful bidder has been published.")
            continue
        if total < t["buyer_share_min_awards"]:
            out[p["id"]] = result("R040", "no_data", f"Too few awards are on record for this entity ({total}; at least {t['buyer_share_min_awards']} are needed).")
            continue
        total_value = sum(value for _, value in tally[buyer].values())
        best = None
        for supplier in suppliers:
            count, value = tally[buyer][supplier]
            share = count / total
            if best is None or share > best[1]:
                best = (supplier, share, count, value)
        supplier, share, count, value = best
        evidence = [f"{names[supplier]}: {count} of the entity's {total} awards on record ({share:.0%})"]
        if total_value:
            evidence.append(f"By value: LKR {value:,.0f} of LKR {total_value:,.0f} ({value / total_value:.0%})")
        evidence.append(f"Limit used: {t['buyer_share']:.0%} of awards")
        if share >= t["buyer_share"] and count >= 2:
            out[p["id"]] = result("R040", "flagged", f"{names[supplier]} won {share:.0%} of this entity's awards on record.", evidence)
        else:
            out[p["id"]] = result("R040", "clear", f"{names[supplier]} won {share:.0%} of this entity's awards on record.", evidence)
    return out


def group_r049(processes, ctx):
    t = ctx["t"]
    out = {}
    threshold = t["competitive_threshold_lkr"]
    floor = threshold * (1 - t["below_threshold_band"])
    near = defaultdict(list)
    for p in processes:
        if p["method_class"] != "direct":
            continue
        for award in p["awards"]:
            value = award.get("value_lkr")
            if value and floor <= value < threshold and award.get("supplier") and award.get("date"):
                near[(entity_key(p["procuring_entity"]), entity_key(award["supplier"]))].append((p, award))
    flagged = {}
    for items in near.values():
        for p, award in items:
            others = [(q, b) for q, b in items if b is not award and abs(days_between(award["date"], b["date"]) or 1e9) <= t["direct_award_window_days"]]
            if others:
                flagged[p["id"]] = (award, others)
    for p in processes:
        if p["id"] in flagged:
            award, others = flagged[p["id"]]
            evidence = [f"This award ({award['ref']}): LKR {award['value_lkr']:,.0f} on {fmt(award['date'])}"]
            evidence += [f"{b['ref']}: LKR {b['value_lkr']:,.0f} on {fmt(b['date'])}" for _, b in others[:5]]
            evidence.append(f"Threshold used: LKR {threshold:,.0f}; “just below” means within {t['below_threshold_band']:.0%} under it")
            out[p["id"]] = result("R049", "flagged", f"{award['supplier']} received {len(others) + 1} direct awards from this entity, each just under LKR {threshold:,.0f}.", evidence)
        elif p["method_class"] == "unknown":
            out[p["id"]] = result("R049", "no_data", "The procurement method is not shown.")
        elif p["method_class"] != "direct":
            out[p["id"]] = result("R049", "na", "Not a direct award.")
        elif not any(a.get("value_lkr") for a in p["awards"]):
            out[p["id"]] = result("R049", "no_data", "No award value has been published.")
        else:
            out[p["id"]] = result("R049", "clear", "No cluster of direct awards just below the threshold was found.")
    return out


GROUP_RULES = [group_r011, group_r013, group_r019, group_r040, group_r049]


# ---------------------------------------------------------------------------
# Running everything
# ---------------------------------------------------------------------------

def load_debarred(settings: dict) -> list[dict]:
    path = settings.get("debarred_list")
    if not path:
        return []
    path = Path(path)
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        return []
    entries = []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            name = clean(row.get("name"))
            if name:
                entries.append({"name": name, "key": entity_key(name), "reg": clean(row.get("registration_no")).lower(), "source": clean(row.get("source"))})
    return entries


def decision_limits(processes: list[dict], t: dict) -> dict:
    """Per-method limits for the decision period: statistical when there is enough data."""
    by_method = defaultdict(list)
    for p in processes:
        days, _ = decision_period(p)
        if days is not None and days >= 0:
            by_method[p["method"]].append(days)
    limits = {}
    for method, values in by_method.items():
        if len(values) >= t["min_group_size"]:
            low, high = fences(values)
            limits[method] = (max(low, 0), high, f"statistical fence across {len(values)} awards for this method")
    return limits


def run(notices: list[dict], awards: list[dict], settings: dict) -> dict:
    processes = build_processes(notices, awards, settings)
    t = settings["thresholds"]
    debarred = load_debarred(settings)

    # Invented sample records and real records are judged apart, so that a
    # benchmark for a real procurement is never built from made-up ones.
    for is_demo in (False, True):
        part = [p for p in processes if p["demo"] == is_demo]
        if not part:
            continue
        limits = {
            m: (low if low > 0 else t["decision_short_days"], high, basis)
            for m, (low, high, basis) in decision_limits(part, t).items()
        }
        ctx = {"settings": settings, "t": t, "debarred": debarred, "decision_limits": limits}
        for p in part:
            p["flags"] = [rule(p, ctx) for rule in PER_PROCESS]
        for rule in GROUP_RULES:
            results = rule(part, ctx)
            for p in part:
                if p["id"] in results:
                    p["flags"].append(results[p["id"]])

    order = {flag["id"]: i for i, flag in enumerate(CATALOGUE)}
    for p in processes:
        p["flags"].sort(key=lambda f: order.get(f["id"], 99))
        for f in p["flags"]:
            f["name"] = BY_ID[f["id"]]["name"]
        p["flag_count"] = sum(1 for f in p["flags"] if f["status"] == "flagged")
        p["review_count"] = sum(1 for f in p["flags"] if f["status"] == "review")
        p["value_lkr"] = process_value_lkr(p)
        award = first_award(p)
        p["supplier"] = award.get("supplier") if award else None
        p["award_date"] = award.get("date") if award else None
        p["bids_received"] = bids_received(p)
        p["last_date"] = max([d for d in (p["start"], p["closing"], p["award_date"]) if d], default=None)

    processes.sort(key=lambda p: (-p["flag_count"], -p["review_count"], -(p["value_lkr"] or 0)))
    return {
        "generated_at": datetime.now().isoformat(timespec="minutes"),
        "thresholds_provisional": bool(t.get("provisional", True)),
        "thresholds": {k: v for k, v in t.items() if k not in ("provisional", "fx_to_lkr")},
        "methods": [{"name": m["name"], "class": m["class"], "min_bid_days": m.get("min_bid_days")} for m in settings.get("methods", [])],
        "catalogue": CATALOGUE,
        "processes": processes,
    }
