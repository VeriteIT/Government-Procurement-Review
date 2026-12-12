"""The 23 red flags that promise.lk's public data can support.

Numbering, names and groups follow the Open Contracting Partnership's
"Red flags in public procurement" guide (2024), which lists 73 flags. A field
review of promise.lk found that 12 can be worked out from fields shown on the
portal and 11 more from the attached bidding documents; the other 50 need
data the portal does not publish (individual bids, contracts, payments).

``auto`` says how this version treats each flag:
  yes      worked out by the engine
  review   the engine gathers the evidence, a person decides
  no       not yet worked out; ``gap`` says what is missing
"""

from __future__ import annotations

CATALOGUE: list[dict] = [
    # ---- from fields shown on the portal ---------------------------------
    {
        "id": "R003", "name": "The submission period is too short", "group": "Bid rigging", "source": "portal", "auto": "yes",
        "what": "The time between the start of bidding and the closing date is shorter than the minimum for the procurement method.",
        "why": "A short window makes it hard for anyone without advance notice to prepare a bid.",
        "ask": "Why was the bidding period shorter than the minimum for this method, and who approved it?",
    },
    {
        "id": "R006", "name": "Unreasonable prequalification requirements", "group": "Bid rigging", "source": "portal", "auto": "review",
        "note": "The portal field only says bids are invited from eligible bidders; the conditions themselves are read from the bidding documents.",
        "what": "The eligibility conditions demand unusually long experience or a high financial capacity.",
        "why": "Restrictive conditions can be written so that only a favoured bidder qualifies.",
        "ask": "How were the experience and financial thresholds set, and how many firms in the market can meet them?",
    },
    {
        "id": "R013", "name": "High use of non competitive methods", "group": "Low transparency", "source": "portal", "auto": "yes",
        "what": "A procuring entity uses non-competitive methods for a large share of its procurements.",
        "why": "Non-competitive methods give officials more discretion over who wins.",
        "ask": "What justified using a non-competitive method for these procurements, and where is each justification recorded?",
    },
    {
        "id": "R014", "name": "Short time between tender advertising and bid opening", "group": "Bid rigging", "source": "portal", "auto": "yes",
        "what": "The time between the start of bidding and bid opening is shorter than the minimum for the method.",
        "why": "It limits the time outsiders have to learn about the tender and respond.",
        "ask": "Why were bids opened so soon after the notice was published?",
    },
    {
        "id": "R018", "name": "Single bid received", "group": "Low competition", "source": "portal", "auto": "yes",
        "what": "Only one bid was received in a procedure that was open to competition.",
        "why": "A lone bid in a competitive procedure can mean competition was discouraged or suppressed.",
        "ask": "Why did only one bidder respond, and did the entity consider re-advertising before awarding?",
    },
    {
        "id": "R019", "name": "Low number of bidders for item category", "group": "Low competition", "source": "portal", "auto": "yes",
        "what": "Far fewer bids were received than is usual for this category of purchase.",
        "why": "Unusually thin competition for a common item suggests barriers to bidding.",
        "ask": "Why did this tender attract so few bids compared with similar purchases?",
    },
    {
        "id": "R040", "name": "High share of buyer's contracts", "group": "Low competition", "source": "portal", "auto": "yes",
        "what": "One supplier wins a large share of a procuring entity's awards.",
        "why": "A buyer that keeps awarding to the same firm may be favouring it.",
        "ask": "Why does this supplier win so large a share of the entity's contracts, and through which methods?",
    },
    {
        "id": "R045", "name": "Bidder is not listed in business registries", "group": "Fraud", "source": "portal", "auto": "no",
        "gap": "Needs a lookup of the winner's registration number against the Registrar of Companies, which has no open bulk data.",
        "what": "The winning bidder cannot be found in the company register.",
        "why": "A supplier that is not a registered business may be a front.",
        "ask": "Under what registration did the successful bidder qualify?",
    },
    {
        "id": "R046", "name": "Bidder is debarred or on sanctions list", "group": "Fraud", "source": "portal", "auto": "yes",
        "what": "The successful bidder appears on a list of debarred or blacklisted suppliers.",
        "why": "Debarred firms are not eligible for public contracts.",
        "ask": "Was the supplier's debarment status checked before the award?",
    },
    {
        "id": "R049", "name": "Direct awards below threshold", "group": "Bid rigging", "source": "portal", "auto": "yes",
        "what": "A supplier receives more than one direct award from the same entity, each just under the value at which competition is required.",
        "why": "Clusters just below a threshold suggest purchases were sized to avoid competition.",
        "ask": "Why were these purchases made as separate direct awards rather than one competitive tender?",
    },
    {
        "id": "R061", "name": "Decision period extremely short", "group": "Bid rigging", "source": "portal", "auto": "yes",
        "what": "The award was made very soon after bids closed.",
        "why": "A very fast decision can mean the outcome was settled before evaluation.",
        "ask": "How was the evaluation completed in so short a time?",
    },
    {
        "id": "R062", "name": "Decision period extremely long", "group": "Bid rigging", "source": "portal", "auto": "yes",
        "what": "The award was made very long after bids closed.",
        "why": "A long delay can point to negotiation with a preferred bidder or to disputes over the evaluation.",
        "ask": "What caused the delay between bid closing and award, and were the bids still valid when the award was made?",
    },
    # ---- from the bidding documents --------------------------------------
    {
        "id": "R002", "name": "Manipulation of procurement thresholds", "group": "Bid rigging", "source": "documents", "auto": "no",
        "gap": "Needs the estimated value of each tender. The worked sample found none on the portal or in the documents.",
        "what": "A buyer keeps its tenders just under the value at which a more competitive method is required.",
        "why": "Staying under a threshold avoids open competition.",
        "ask": "What was the estimated value, and which threshold determined the method?",
    },
    {
        "id": "R004", "name": "Failure to adequately advertise the request for bids", "group": "Low transparency", "source": "documents", "auto": "yes",
        "what": "The invitation or bidding document is dated after the bidding period began.",
        "why": "Bidders did not have the documents for the full bidding period.",
        "ask": "From what date were the bidding documents actually available to bidders?",
    },
    {
        "id": "R005", "name": "Key tender information and documents are not available", "group": "Low transparency", "source": "documents", "auto": "yes",
        "what": "The notice lacks key documents (tender notice, bidding document, technical specifications, evaluation criteria) or key dates.",
        "why": "Without them outsiders cannot bid properly or check the process.",
        "ask": "Where can the missing documents be obtained, and why are they not on the portal?",
    },
    {
        "id": "R007", "name": "Unreasonable technical specifications", "group": "Bid rigging", "source": "documents", "auto": "no",
        "gap": "Needs text analysis that compares specifications across similar tenders; planned for a later version.",
        "what": "The specifications are so narrow or so broad that they appear tailored to one supplier.",
        "why": "Tailored specifications exclude competitors.",
        "ask": "Which products or firms can meet the specification as written?",
    },
    {
        "id": "R008", "name": "Unreasonable participation fees", "group": "Bid rigging", "source": "documents", "auto": "yes",
        "what": "The fee charged for the bidding documents is above the limit set for this tracker.",
        "why": "A high fee keeps smaller or less-connected bidders out.",
        "ask": "How was the document fee calculated, and what does it cover?",
    },
    {
        "id": "R011", "name": "Splitting purchases to avoid procurement thresholds", "group": "Bid rigging", "source": "documents", "auto": "yes",
        "what": "The same entity advertises several similar purchases within a short time, each through a low-competition method.",
        "why": "Splitting one requirement into parts keeps each part under the threshold for open bidding.",
        "ask": "Why were these similar purchases not combined into one tender?",
    },
    {
        "id": "R016", "name": "Tender value is higher or lower than average for this item category", "group": "Bid rigging", "source": "documents", "auto": "no",
        "gap": "Needs estimated values and item codes; estimates are rarely published and the CPV table is often empty.",
        "what": "The tender's value is far from what is usual for the item category.",
        "why": "An inflated estimate leaves room for an inflated price.",
        "ask": "How was the estimate prepared?",
    },
    {
        "id": "R021", "name": "High use of discretionary evaluation criteria", "group": "Bid rigging", "source": "documents", "auto": "yes",
        "what": "Bids are scored on points or weights for non-price factors rather than on price among compliant bids.",
        "why": "Scored criteria leave more room for judgement, which can be used to favour a bidder.",
        "ask": "What weight does each criterion carry, and who scores the bids?",
    },
    {
        "id": "R039", "name": "Unanswered bidder questions", "group": "Low transparency", "source": "documents", "auto": "no",
        "gap": "The portal has no clarifications section, so questions and answers are not published.",
        "what": "Bidders' questions were not answered before the deadline.",
        "why": "Unanswered questions leave some bidders at a disadvantage.",
        "ask": "Were clarification requests received, and were the answers sent to every bidder?",
    },
    {
        "id": "R043", "name": "Bidder has same contact information as project official", "group": "Bid rigging", "source": "documents", "auto": "no",
        "gap": "Bidders' contact details are not published; only the procuring entity's are.",
        "what": "A bidder shares a phone number, e-mail or address with an official of the procuring entity.",
        "why": "Shared contact details point to a conflict of interest.",
        "ask": "Do any officials involved have an interest in the bidding firms?",
    },
    {
        "id": "R047", "name": "Supplier is not traceable on the web", "group": "Fraud", "source": "documents", "auto": "no",
        "gap": "Needs a web search step for each winning supplier; planned for a later version.",
        "what": "The winning supplier has no findable presence outside the award record.",
        "why": "A supplier with no footprint may not be a real operating business.",
        "ask": "What evidence of the supplier's past work was examined?",
    },
]

BY_ID = {flag["id"]: flag for flag in CATALOGUE}
AUTOMATED = [flag["id"] for flag in CATALOGUE if flag["auto"] in ("yes", "review")]
