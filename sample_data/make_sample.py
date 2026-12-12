"""Build the sample data set that the dashboard preview and the tests use.

Two kinds of record go in:

1. ONE REAL procurement: the worked sample from the project's red-flag field
   review (notice 2025092255182 and award AW14165, national identity card
   stock). Every value is as recorded from promise.lk and its two attachments.

2. INVENTED procurements, marked ``"demo": true``, whose entities and suppliers
   are fictional and say so in their names. They exist only so that each red
   flag has something to show before real scraping starts. They describe no
   real organisation.

Run:  python sample_data/make_sample.py
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
random.seed(73)

notices: list[dict] = []
awards: list[dict] = []


def ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------------------
# 1. The real worked sample
# ---------------------------------------------------------------------------

notices.append({
    "ref": "2025092255182",
    "notice_type": "manual",
    "status": "Closed",
    "title": "Procurement of Fifteen Million Preprinted Polycarbonate Cards for the issuance of National Identity Card",
    "procuring_entity": "Department for Registration of Persons",
    "procurement_method": "ICB Single Stage Two Envelope",
    "procurement_type": "Goods",
    "start": "2025-09-22 11:00",
    "closing": "2025-11-03 14:00",
    "opening": "2025-11-03 14:00",
    "cpv_codes": [],
    "documents": [
        {"name": "Invitation for Bid", "url": "", "status": "ok"},
        {"name": "Bidding Document", "url": "", "status": "ok"},
    ],
    "documents_checked": True,
    "doc_facts": {
        "documents_read": 2,
        "documents_needing_ocr": 0,
        "sections": {"tender_notice": True, "bidding_documents": True, "technical_specifications": True, "evaluation_criteria": True},
        "document_fee": {
            "amount": 200000.0, "currency": "LKR",
            "evidence": "A complete set of Bidding Documents in the English language may be purchased by interested bidders … from 22nd September 2025 to 31st October 2025 upon the payment of a non-refundable fee of Rs. 200,000.00. The method of payment will be cash. (Invitation for Bid, paras 04 and 05)",
        },
        "bid_security": {"amount": 50000000.0, "currency": "LKR", "evidence": "Bid security LKR 50,000,000.00 (Bid Data Sheet ITB 21.1; Invitation for Bid para 07)"},
        "estimate": None,
        "document_date": {"date": "2025-09-22 00:00", "evidence": "Invitation for Bid dated 22.09.2025"},
        "bid_validity": {"until": "2026-04-27 00:00", "days": None, "evidence": "Bid validity up to 27 April 2026 (Bid Data Sheet ITB 20.1; Invitation for Bid para 07)"},
        "award_criteria": {
            "type": "price", "non_price_weight": None,
            "evidence": "40.1 The Purchaser shall award the Contract to the Bidder whose offer has been determined to be the lowest evaluated Bid and is substantially responsive to the Bidding Document (ITB 40.1)",
        },
        "eligibility": [
            {"text": "company registered for more than 5 years at bid closing"},
            {"text": "has manufactured and supplied at least 15 million ISO/IEC 7810, 10373 and 24789 compatible 100% polycarbonate ID cards, across at most 3 projects in 2023-2025, for government bodies"},
            {"text": "average annual turnover of at least US$ 25 million / EUR 20 million over 2021/22-2023/24"},
            {"text": "net liquid assets or credit facilities of at least US$ 15 million / EUR 12 million"},
            {"text": "ISO 9001:2015 certified (all JV members); ISO 14298 (Government Level) certified"},
        ],
        "contacts": {"emails": ["drpprocurement@gmail.com"], "phones": ["+94 115226172"]},
    },
    "source_url": "https://promise.lk//?p=vendor_cont&a=all_procurements&type=m",
    "demo": False,
})

awards.append({
    "ref": "AW14165",
    "procurement_ref": "2025092255182",
    "contract_file_no": "DRP/ACC/07/33/2025",
    "title": "Procurement of Fifteen Million Preprinted Polycarbonate Cards for the issuance of National Identity Card",
    "procuring_entity": "Department for Registration of Persons",
    "procuring_entity_reg_no": "P000191",
    "category": "Goods",
    "lot": "Five Million",
    "supplier_name": "Muhlbauer ID Services GmbH",
    "supplier_reg_no": "Local Court Regensburg – Registration Court bearing HRB 9094 in Germany",
    "value": 4925000.0,
    "currency": "EUR",
    "value_lkr": 1615000000.0,
    "award_date": "2026-09-25 00:00",
    "bids_received": 8,
    "remarks": "",
    "source_url": "https://promise.lk/?p=public_cont&a=view_proc_awarded_public",
    "demo": False,
})


# ---------------------------------------------------------------------------
# 2. Invented procurements (fictional names, marked demo)
# ---------------------------------------------------------------------------

BUYERS = {
    "roads": "Demo Provincial Road Authority (fictional)",
    "coast": "Demo Ministry of Coastal Affairs (fictional)",
    "hospital": "Demo District Hospital Board (fictional)",
    "water": "Demo Urban Water Board (fictional)",
    "schools": "Demo Education Services Department (fictional)",
}
SUPPLIERS = [
    "Sample Builders (Pvt) Ltd (fictional)", "Example Engineering Co (fictional)", "Placeholder Traders (fictional)",
    "Specimen Medical Supplies (fictional)", "Mock Office Systems (fictional)", "Dummy Constructions (fictional)",
    "Illustration Tech Lanka (fictional)", "Pretend Pipes & Pumps (fictional)", "Testcase Logistics (fictional)",
]
METHODS = {"ncb": "National Competitive Bidding (NCB)", "icb": "International Competitive Bidding (ICB)",
           "shop": "National Shopping", "lnb": "Limited National Bidding (LNB)", "direct": "Direct Contracting"}
MIN_DAYS = {"ncb": 21, "icb": 42, "shop": 7, "lnb": 14, "direct": 0}

counter = {"n": 0, "a": 0}


def price_docs(fee: float | None = 5000, doc_gap: int = 0, start: datetime | None = None, validity_days: int = 120,
               rated: int | None = None, sections: dict | None = None, eligibility: list[str] | None = None) -> dict:
    facts = {
        "documents_read": 2, "documents_needing_ocr": 0,
        "sections": sections or {"tender_notice": True, "bidding_documents": True, "technical_specifications": True, "evaluation_criteria": True},
        "document_fee": None, "bid_security": None, "estimate": None,
        "document_date": {"date": ts((start + timedelta(days=doc_gap)).replace(hour=0, minute=0)), "evidence": "Date printed under the signature on the invitation"} if start else None,
        "bid_validity": {"until": None, "days": validity_days, "evidence": f"Bids shall remain valid for {validity_days} days from the deadline for submission"},
        "eligibility": [{"text": t} for t in (eligibility or ["registered under the Public Contracts Act", "at least 2 years of experience in similar supplies"])],
        "contacts": {"emails": [], "phones": []},
    }
    if fee:
        facts["document_fee"] = {"amount": float(fee), "currency": "LKR",
                                 "evidence": f"Bidding documents may be purchased upon payment of a non-refundable fee of Rs. {fee:,.2f}"}
    if rated:
        facts["award_criteria"] = {"type": "rated", "non_price_weight": rated,
                                   "evidence": f"Bids will be scored on merit points: {rated}% for the technical proposal and {100 - rated}% for price"}
    else:
        facts["award_criteria"] = {"type": "price", "non_price_weight": None,
                                   "evidence": "The contract will be awarded to the lowest evaluated substantially responsive bid"}
    return facts


def notice(buyer: str, title: str, method: str, category: str, start: datetime, bid_days: float | None = None,
           open_gap_hours: float = 0, kind: str | None = None, docs: bool = True, status: str = "Closed", **doc_kw) -> dict:
    counter["n"] += 1
    ref = f"DEMO{start:%Y%m%d}{counter['n']:04d}"
    if bid_days is None:
        bid_days = MIN_DAYS[method] + random.choice([0, 2, 5, 9, 14])
    closing = (start + timedelta(days=bid_days)).replace(minute=0) if method != "direct" else None
    record = {
        "ref": ref, "notice_type": kind or ("eproc" if method == "shop" else "manual"), "status": status,
        "title": title, "procuring_entity": BUYERS[buyer], "procurement_method": METHODS[method],
        "procurement_type": category, "start": ts(start), "closing": ts(closing) if closing else None,
        "opening": ts(closing + timedelta(hours=open_gap_hours)) if closing else None,
        "cpv_codes": [], "documents": [], "documents_checked": True, "doc_facts": {},
        "source_url": "", "demo": True,
    }
    if docs:
        record["documents"] = [{"name": "Invitation for Bids", "url": "", "status": "ok"}, {"name": "Bidding Document", "url": "", "status": "ok"}]
        record["doc_facts"] = price_docs(start=start, **doc_kw)
    notices.append(record)
    return record


def award(n: dict, supplier: str, value: float, decision_days: float, bids: int) -> dict:
    counter["a"] += 1
    base = datetime.strptime(n["closing"] or n["start"], "%Y-%m-%d %H:%M")
    record = {
        "ref": f"AW-DEMO-{counter['a']:03d}", "procurement_ref": n["ref"], "contract_file_no": f"DEMO/{counter['a']:03d}/2026",
        "title": n["title"], "procuring_entity": n["procuring_entity"], "procuring_entity_reg_no": "",
        "category": n["procurement_type"], "lot": "", "supplier_name": supplier, "supplier_reg_no": "",
        "value": float(value), "currency": "LKR", "value_lkr": float(value),
        "award_date": ts((base + timedelta(days=decision_days)).replace(hour=0, minute=0)),
        "bids_received": bids, "remarks": "", "source_url": "", "demo": True,
    }
    awards.append(record)
    return record


d = lambda month, day: datetime(2026, month, day, 9, 0)  # noqa: E731

# --- ordinary procurements, so the flagged ones have something to stand out from
ORDINARY = [
    ("roads", "ncb", "Works", ["Rehabilitation of rural access road at Hill Division", "Widening of market approach road",
                               "Culvert reconstruction on the canal road", "Drainage improvement along the bypass",
                               "Retaining wall at the landslide site", "Footbridge across the irrigation channel"]),
    ("water", "ncb", "Works", ["Laying of distribution mains in the eastern zone", "Refurbishment of the intake screen house",
                               "Sludge lagoon lining works", "Replacement of trunk main valves", "Booster station civil works"]),
    ("hospital", "ncb", "Goods", ["Supply of surgical consumables", "Supply of patient monitors", "Supply of hospital beds",
                                  "Supply of autoclave units", "Supply of ward linen"]),
    ("schools", "ncb", "Goods", ["Supply of classroom furniture", "Supply of library books", "Supply of sports equipment",
                                 "Supply of science kits"]),
    ("coast", "lnb", "Services", ["Consultancy for shoreline erosion survey", "Environmental audit of the lagoon outlet",
                                  "Training of lifeguard instructors"]),
    ("schools", "shop", "Services", ["Printing of examination papers", "Catering for the teachers' conference",
                                     "Transport of textbooks to zonal offices"]),
    ("hospital", "lnb", "Services", ["Maintenance of the medical gas system", "Calibration of laboratory analysers"]),
]
slot = 0
for buyer, method, category, titles in ORDINARY:
    for i, title in enumerate(titles):
        slot += 1
        start = d(1 + (slot * 5) % 8, 1 + (slot * 7) % 26)
        n = notice(buyer, title, method, category, start,
                   fee=[2000, 5000, 10000, 25000][slot % 4], validity_days=[90, 120, 150][slot % 3])
        if slot % 7 != 0:
            bids = [5, 7, 6, 8, 9, 6][slot % 6] if category == "Works" else [4, 5, 3, 6, 4][slot % 5]
            value = [8, 12, 18, 25, 40, 65, 90][slot % 7] * 1_000_000 * (3 if category == "Works" else 1)
            award(n, SUPPLIERS[(slot + i) % 7], value, 35 + (slot * 11) % 75, bids)

# --- R003 / R014: bidding window shorter than the minimum
n = notice("roads", "Construction of two-lane bridge at river crossing", "ncb", "Works", d(8, 3), bid_days=9, fee=20000)
award(n, SUPPLIERS[5], 410_000_000, 48, 3)
n = notice("coast", "Supply of coastal monitoring buoys", "icb", "Goods", d(6, 10), bid_days=20, open_gap_hours=24, fee=30000)
award(n, SUPPLIERS[6], 96_000_000, 70, 4)
notice("water", "Emergency replacement of pumping station switchgear", "lnb", "Goods", d(10, 20), bid_days=4, fee=5000, status="Active")

# --- R004: invitation dated after bidding began
n = notice("schools", "Supply of laboratory equipment for science faculties", "ncb", "Goods", d(5, 4), bid_days=24, fee=7500, doc_gap=6)
award(n, SUPPLIERS[4], 54_000_000, 62, 5)

# --- R005: key documents missing
notice("coast", "Dredging of fishery harbour approach channel", "ncb", "Works", d(9, 14), bid_days=28, docs=False, status="Active")
n = notice("hospital", "Supply and installation of CT scanner", "icb", "Goods", d(4, 2), bid_days=45, fee=40000,
           sections={"tender_notice": True, "bidding_documents": True, "technical_specifications": True, "evaluation_criteria": False})
award(n, SUPPLIERS[3], 285_000_000, 95, 4)

# --- R006 (review) and R008: heavy eligibility conditions and a high document fee
n = notice("water", "Design and build of water treatment plant extension", "icb", "Works", d(3, 9), bid_days=49, fee=150000,
           eligibility=["average annual turnover of at least Rs. 4,000 million over the last five years",
                        "completed at least 3 treatment plants of similar capacity in the last 10 years",
                        "net liquid assets of at least Rs. 900 million"])
award(n, SUPPLIERS[1], 1_250_000_000, 120, 3)
n = notice("roads", "Supply of road marking paint", "ncb", "Goods", d(7, 7), bid_days=23, fee=75000)
award(n, SUPPLIERS[2], 9_500_000, 44, 5)

# --- R011: one requirement advertised as several small shopping notices
for i, day in enumerate((2, 9, 19), 1):
    n = notice("schools", f"Supply of desktop computers for school laboratories - lot {i}", "shop", "Goods", d(9, day), bid_days=8, fee=None)
    award(n, SUPPLIERS[4] if i != 2 else SUPPLIERS[6], 4_600_000 + 90_000 * i, 21, 3)

# --- R013 and R049: an entity leaning on direct contracting, with awards just under the threshold
for i, (day, value) in enumerate(((5, 4_850_000), (26, 4_920_000), (47, 4_780_000)), 1):
    n = notice("coast", f"Repairs to patrol craft engines, vessel {i}", "direct", "Services", d(2, 1) + timedelta(days=day), docs=False)
    n["documents_checked"] = False
    award(n, SUPPLIERS[8], value, 3, 1)
for i in range(1, 3):
    n = notice("coast", f"Hire of survey vessel, voyage {i}", "direct", "Services", d(5 + i, 12), docs=False)
    n["documents_checked"] = False
    award(n, SUPPLIERS[7], 2_300_000 * i, 5, 1)

# --- R018: a single bid in open competition
n = notice("roads", "Supply of asphalt plant spare parts", "ncb", "Goods", d(4, 20), bid_days=22, fee=10000)
award(n, SUPPLIERS[2], 37_000_000, 58, 1)
n = notice("hospital", "Construction of outpatient wing", "ncb", "Works", d(2, 16), bid_days=30, fee=25000)
award(n, SUPPLIERS[0], 620_000_000, 85, 1)

# --- R019: far fewer bids than usual for works
n = notice("water", "Construction of elevated storage tank", "ncb", "Works", d(6, 1), bid_days=28, fee=15000)
award(n, SUPPLIERS[5], 180_000_000, 66, 2)

# --- R021: points-based evaluation
n = notice("schools", "Development of student information system", "ncb", "Services", d(3, 23), bid_days=30, fee=10000, rated=70)
award(n, SUPPLIERS[6], 48_000_000, 77, 4)

# --- R040: one supplier taking most of an entity's awards
for i in range(1, 6):
    n = notice("hospital", f"Supply of laboratory reagents, quarter {i}", "ncb", "Goods", d(1 + i, 6), bid_days=22, fee=5000)
    award(n, SUPPLIERS[3], 22_000_000 + 3_000_000 * i, 50 + i, 3)

# --- R061 / R062: decisions made very fast or very slowly
n = notice("roads", "Resurfacing of provincial road, northern section", "ncb", "Works", d(5, 18), bid_days=25, fee=20000)
award(n, SUPPLIERS[5], 345_000_000, 2, 5)
n = notice("coast", "Construction of breakwater, phase 2", "icb", "Works", d(1, 12), bid_days=50, fee=45000, validity_days=120)
award(n, SUPPLIERS[1], 2_100_000_000, 265, 6)

for n in notices:
    n.setdefault("description", "")

(HERE / "notices.json").write_text(json.dumps(notices, ensure_ascii=False, indent=1), encoding="utf-8")
(HERE / "awards.json").write_text(json.dumps(awards, ensure_ascii=False, indent=1), encoding="utf-8")
real = sum(1 for n in notices if not n["demo"])
(HERE / "NOTE.txt").write_text(
    f"Preview data. {real} procurement is real: the national identity card stock tender (notice 2025092255182, award AW14165), "
    f"as recorded in the field review of promise.lk. The other {len(notices) - real} are invented to show how each flag looks; "
    "their organisations and suppliers are fictional and are marked DEMO.\n",
    encoding="utf-8",
)
print(f"{len(notices)} notices, {len(awards)} awards written to {HERE}")
