"""A stand-in for promise.lk used to test the scraper.

The real portal cannot be reached from where this code was written, so this
small site imitates the three public lists using the field labels recorded in
the field review, and deliberately builds each list a different way, so the
scraper is exercised on every page mechanic it claims to handle:

  eproc    server pages, status filter in a form, "Next" link, record opens by link,
           its invitation made on request by a form with a "Download" button
           (POST, answered with a printable web page; a login page without public=1)
  manual   one page driven by scripts that fills its table only after a
           delay (promise.lk fetches a whole list before drawing it), a status
           <select> hidden behind a select2-style widget with "Active" already
           chosen and a separate Search button, "Next" button, record opens in a
           pop-up loaded on demand, download links and a download button with
           no address
  awards   server pages, numbered pages only, record opens in the same tab,
           fields appear only after clicking "Detailed View", laid out as on
           promise.lk: a label/value table, then a table with one row per lot

All names in it are fictional.

Run it by hand:  python tests/mock_portal.py   (then open http://127.0.0.1:8765/)
"""

from __future__ import annotations

import html
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PAGE_SIZE = 3
LIST_LOAD_MS = 8000      # how long the manual list takes to fill its table (promise.lk: up to minutes)

EPROC = [
    {"ref": f"20260{m}15000{i}", "title": title, "entity": "Demo Education Services Department (fictional)",
     "method": "National Shopping", "type": "Goods", "start": f"2026-0{m}-0{i} 09:00:00", "closing": f"2026-0{m}-{10 + i} 14:00:00",
     "status": "Active" if i > 5 else "Closed"}
    for i, (m, title) in enumerate(
        [(3, "Supply of printer toner"), (3, "Supply of whiteboards"), (4, "Supply of network switches"),
         (4, "Supply of office chairs"), (5, "Supply of projector lamps"), (6, "Supply of cleaning materials"),
         (6, "Supply of stationery")], start=1)
]

MANUAL = [
    {"ref": "2026021455001", "title": "Construction of two-lane bridge at river crossing", "entity": "Demo Provincial Road Authority (fictional)",
     "method": "National Competitive Bidding (NCB)", "type": "Works", "start": "2026-02-14 09:00:00", "closing": "2026-02-23 14:00:00",
     "status": "Closed", "cpv": [("45221110", "Bridge construction work")], "fee": "15,000.00", "docs": "both"},
    {"ref": "2026030955002", "title": "Design and build of water treatment plant extension", "entity": "Demo Urban Water Board (fictional)",
     "method": "ICB Single Stage Two Envelope", "type": "Works", "start": "2026-03-09 10:00:00", "closing": "2026-04-27 14:00:00",
     "status": "Closed", "cpv": [], "fee": "150,000.00", "docs": "both"},
    {"ref": "2026040255003", "title": "Supply and installation of CT scanner", "entity": "Demo District Hospital Board (fictional)",
     "method": "International Competitive Bidding (ICB)", "type": "Goods", "start": "2026-04-02 09:00:00", "closing": "2026-05-17 14:00:00",
     "status": "Closed", "cpv": [("33115000", "Tomography devices")], "fee": "40,000.00", "docs": "secure"},
    {"ref": "2026050455004", "title": "Development of student information system", "entity": "Demo Education Services Department (fictional)",
     "method": "National Competitive Bidding (NCB)", "type": "Services", "start": "2026-05-04 09:00:00", "closing": "2026-06-03 14:00:00",
     "status": "Closed", "cpv": [], "fee": "10,000.00", "docs": "button", "rated": True},
    {"ref": "2026091455005", "title": "Dredging of fishery harbour approach channel", "entity": "Demo Ministry of Coastal Affairs (fictional)",
     "method": "National Competitive Bidding (NCB)", "type": "Works", "start": "2026-09-14 09:00:00", "closing": "2026-10-12 14:00:00",
     "status": "Active", "cpv": [], "fee": "", "docs": "none"},
]

AWARDS = [
    {"ref": "AW90001", "pref": "2026021455001", "file": "DEMO/RD/01/2026", "entity": "Demo Provincial Road Authority (fictional)", "ereg": "P900001",
     "category": "Works", "lot": "1", "supplier": "Dummy Constructions (fictional)", "sreg": "PV 900101", "value": "410,000,000.00",
     "currency": "LKR", "lkr": "410,000,000.00", "date": "2026-04-12", "bids": "3", "title": "Construction of two-lane bridge at river crossing",
     "more_lots": [{"lot": "2", "supplier": "Placeholder Builders (fictional)", "sreg": "-", "value": "95,000,000.00",
                    "currency": "LKR", "lkr": "95,000,000.00", "date": "2026-04-12", "bids": "2"}]},
    {"ref": "AW90002", "pref": "2026030955002", "file": "DEMO/WB/07/2026", "entity": "Demo Urban Water Board (fictional)", "ereg": "P900002",
     "category": "Works", "lot": "", "supplier": "Example Engineering Co (fictional)", "sreg": "PV 900102", "value": "3,900,000.00",
     "currency": "USD", "lkr": "1,170,000,000.00", "date": "2026-12-01", "bids": "1", "title": "Design and build of water treatment plant extension"},
    {"ref": "AW90003", "pref": "2026040255003", "file": "DEMO/HB/03/2026", "entity": "Demo District Hospital Board (fictional)", "ereg": "P900003",
     "category": "Goods", "lot": "", "supplier": "Specimen Medical Supplies (fictional)", "sreg": "PV 900103", "value": "285,000,000.00",
     "currency": "LKR", "lkr": "285,000,000.00", "date": "2026-08-20", "bids": "4", "title": "Supply and installation of CT scanner"},
    {"ref": "AW90004", "pref": "2026050455004", "file": "DEMO/ED/11/2026", "entity": "Demo Education Services Department (fictional)", "ereg": "P900004",
     "category": "Services", "lot": "", "supplier": "Illustration Tech Lanka (fictional)", "sreg": "PV 900104", "value": "48,000,000.00",
     "currency": "LKR", "lkr": "48,000,000.00", "date": "2026-06-05", "bids": "4", "title": "Development of student information system"},
    {"ref": "AW90005", "pref": "", "file": "DEMO/CA/02/2026", "entity": "Demo Ministry of Coastal Affairs (fictional)", "ereg": "P900005",
     "category": "Services", "lot": "", "supplier": "Testcase Logistics (fictional)", "sreg": "PV 900105", "value": "4,850,000.00",
     "currency": "LKR", "lkr": "4,850,000.00", "date": "2026-02-09", "bids": "1", "title": "Repairs to patrol craft engines"},
]

STYLE = "<style>body{font-family:sans-serif;margin:20px}table{border-collapse:collapse}td,th{border:1px solid #999;padding:4px 8px}" \
        ".modal{display:none;position:fixed;top:5%;left:10%;width:80%;height:85%;overflow:auto;background:#fff;border:2px solid #333;padding:16px}" \
        ".modal.show{display:block}.disabled{opacity:.4;pointer-events:none}.pagination{list-style:none;display:flex;gap:8px;padding:0}</style>"


def esc(value) -> str:
    return html.escape(str(value))


def page(title: str, body: str) -> bytes:
    return f"<!doctype html><html><head><meta charset='utf-8'><title>{esc(title)}</title>{STYLE}</head><body>" \
           f"<h2>Procurement Information</h2>{body}</body></html>".encode()


def pdf(lines: list[str]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    sheet = canvas.Canvas(buffer, pagesize=A4)
    y = 800
    for line in lines:
        if y < 60:
            sheet.showPage()
            y = 800
        sheet.setFont("Helvetica", 10)
        sheet.drawString(50, y, line)
        y -= 16
    sheet.save()
    return buffer.getvalue()


def ifb_pdf(n: dict) -> bytes:
    day = n["start"][:10]
    d, m, y = day[8:10], day[5:7], day[0:4]
    return pdf([
        "INVITATION FOR BIDS", n["entity"], n["title"], f"Date: {d}.{m}.{y}", "",
        f"1. The Chairman, Procurement Committee, invites sealed bids from eligible and qualified bidders.",
        f"2. Bidding will be conducted through {n['method']}.",
        "3. Bidders shall have at least 5 years of experience in works of a similar nature.",
        "4. A complete set of Bidding Documents may be purchased by interested bidders upon the",
        f"   payment of a non-refundable fee of Rs. {n['fee']}. The method of payment will be cash.",
        "5. Bids shall remain valid for 120 days from the deadline for submission of bids.",
        "6. All bids shall be accompanied by a bid security of Rs. 2,000,000.00.",
        "7. Further information: procurement@demo-entity.example, telephone 011 255 5010.",
    ])


def bidding_pdf(n: dict) -> bytes:
    lines = ["BIDDING DOCUMENT", n["title"], "", "Section 1. Instructions to Bidders", "Section 2. Bid Data Sheet",
             "Section 3. Evaluation and Qualification Criteria"]
    if n.get("rated"):
        lines += ["Bids will be scored on merit points: 70% for the technical proposal and 30% for price.",
                  "Technical score will be awarded by the evaluation committee using the scoring matrix."]
    else:
        lines += ["The Purchaser shall award the Contract to the Bidder whose offer has been determined to be",
                  "the lowest evaluated Bid and is substantially responsive to the Bidding Document."]
    lines += ["Average annual turnover of at least Rs. 500,000,000.00 over the last three years.",
              "Section 4. Bidding Forms", "Section 6. Schedule of Requirements and Technical Specifications",
              "The works shall comply with the technical specifications set out in this section."]
    return pdf(lines + [f"Filler line {i} of the bidding document." for i in range(40)])


def notice_fields(n: dict) -> str:
    rows = [("Procurement Ref No.", n["ref"]), ("Procurement Entity", n["entity"]), ("Procurement Method", n["method"]),
            ("Procurement Type", n["type"]), ("Description", n["title"] + ". Bids are invited from eligible and qualified bidders."),
            ("Bidding Process Start", n["start"]), ("Bid Closing", n["closing"]), ("Bid Opening", n["closing"])]
    out = "<h4>Primary Details</h4><table>" + "".join(f"<tr><td><b>{esc(k)}</b></td><td>{esc(v)}</td></tr>" for k, v in rows) + "</table>"
    out += "<h4>CPV Codes</h4><table><tr><th>CPV Code</th><th>Description</th></tr>" + "".join(
        f"<tr><td>{c}</td><td>{esc(t)}</td></tr>" for c, t in n.get("cpv", [])) + "</table>"
    out += "<h4>Bidding Documents</h4>"
    docs = n.get("docs", "both")
    if docs == "none":
        out += "<p>No documents uploaded.</p>"
    else:
        out += "<table><tr><th>Document</th><th>Action</th></tr>"
        out += f"<tr><td>Invitation for Bid</td><td><a href='/files/{n['ref']}/ifb.pdf'>(Download)</a></td></tr>"
        if docs == "secure":
            out += "<tr><td>Bidding Document</td><td><a href='/secure/download?id=77'>(Download)</a></td></tr>"
        elif docs == "button":
            out += f"<tr><td>Bidding Document</td><td><button onclick=\"location.href='/files/{n['ref']}/bidding_document.pdf?attach=1'\">Download</button></td></tr>"
        else:
            out += f"<tr><td>Bidding Document</td><td><a href='/files/{n['ref']}/bidding_document.pdf'>(Download)</a></td></tr>"
        out += "</table>"
    return out


LOT_COLUMNS = ["Package / Lot No.", "Total Number of Bids Received", "Successful Bidder - Name", "Successful Bidder - Reg No",
               "Currency", "Contract Value (excluding taxes)", "Contract Value in LKR (excluding taxes)", "Contract Value Formula",
               "Date of Award", "Local Agent - Name", "Local Agent - Reg No", "Remarks", ""]


def award_fields(a: dict) -> str:
    lots = [a] + a.get("more_lots", [])
    total = sum(float(x["lkr"].replace(",", "")) for x in lots)
    rows = [("Ref No.", a["ref"]), ("Name of the Procuring Entity", a["entity"]), ("Procuring Entity Reg. No.", a["ereg"]),
            ("Title of the Procurement / Description", a["title"]), ("Procurement Reference No", a["pref"]),
            ("Contract File Number", a["file"]), ("Category", a["category"]),
            ("Contract Value in LKR (excluding taxes)", f"{total:,.2f}")]
    out = "<table>" + "".join(f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in rows) + "</table>"
    out += "<table class='dataTable'><thead><tr>" + "".join(f"<th>{esc(c)}</th>" for c in LOT_COLUMNS) + "</tr></thead><tbody>"
    for x in lots:
        cells = [x["lot"], x["bids"], x["supplier"], x["sreg"], x["currency"], x["value"], x["lkr"], "", x["date"], "", "", "", ""]
        out += "<tr>" + "".join(f"<td>{esc(c)}</td>" for c in cells) + "</tr>"
    return out + "</tbody></table>"


MANUAL_SCRIPT = """
<script>
const ALL = __DATA__; const SIZE = __SIZE__; let pageNo = 0;
function current() {
  const s = document.getElementById('status'), t = s.options[s.selectedIndex].text;
  return t === 'Any' ? ALL : ALL.filter(n => n.status === t);
}
function load() {
  document.getElementById('body').innerHTML = '<tr><td class="dataTables_empty" colspan="5">Loading...</td></tr>';
  pageNo = 0;
  setTimeout(draw, __LOAD_MS__);
}
function draw() {
  const rows = current(); const part = rows.slice(pageNo * SIZE, pageNo * SIZE + SIZE);
  document.getElementById('body').innerHTML = part.map(n =>
    `<tr><td>${n.ref}</td><td>${n.title}</td><td>${n.entity}</td><td>${n.closing}</td>` +
    `<td><button class="btn" onclick="showNotice('${n.ref}')">View</button></td></tr>`).join('');
  document.getElementById('next').disabled = (pageNo + 1) * SIZE >= rows.length;
  document.getElementById('prev').disabled = pageNo === 0;
}
function showNotice(ref) {
  const m = document.getElementById('modal');
  document.getElementById('modal-body').innerHTML = '';
  m.classList.add('show');
  setTimeout(() => fetch('/api/notice?ref=' + ref).then(r => r.text()).then(t => { document.getElementById('modal-body').innerHTML = t; }), 300);
}
window.addEventListener('load', load);
</script>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, body: bytes, content_type: str = "text/html; charset=utf-8", status: int = 200, extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        length = int(self.headers.get("Content-Length") or 0)
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(length).decode()).items()}
        if q.get("a") == "print_application":
            n = next((x for x in EPROC if x["ref"] == q.get("id")), None)
            if n is None:
                return self.send(b"not found", "text/plain", 404)
            if form.get("public") != "1":
                return self.send(page("Login", "<form><input name='user'><input type='password' name='pw'></form>"))
            return self.send(page("Invitation for e-Quotation",
                                  f"<h2>Invitation for e-Quotation</h2><p>{esc(n['title'])}</p>"
                                  f"<p>Quotations must be submitted on or before {n['closing']}.</p>"))
        return self.send(b"not found", "text/plain", 404)

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        path = url.path

        if path == "/robots.txt":
            return self.send(b"User-agent: *\nDisallow:\n", "text/plain")
        if path.startswith("/files/"):
            _, _, ref, name = path.split("/")
            n = next((x for x in MANUAL if x["ref"] == ref), None)
            if not n:
                return self.send(b"not found", "text/plain", 404)
            body = ifb_pdf(n) if name.startswith("ifb") else bidding_pdf(n)
            extra = {"Content-Disposition": f'attachment; filename="{name}"'} if q.get("attach") else None
            return self.send(body, "application/pdf", extra=extra)
        if path == "/secure/download":
            return self.send(page("Login", "<h3>Please log in to download this document</h3><form><input name='user'></form>"))
        if path == "/api/notice":
            n = next((x for x in MANUAL if x["ref"] == q.get("ref")), None)
            return self.send(notice_fields(n).encode() if n else b"", status=200 if n else 404)
        if path == "/api/award":
            a = next((x for x in AWARDS if x["ref"] == q.get("ref")), None)
            return self.send(award_fields(a).encode() if a else b"", status=200 if a else 404)

        p, a, kind = q.get("p"), q.get("a"), q.get("type")
        if p == "vendor_cont" and a == "all_procurements" and kind == "e":
            return self.send(self.eproc_list(q))
        if p == "vendor_cont" and a == "view":
            n = next((x for x in EPROC if x["ref"] == q.get("id")), None)
            form = (f"<h3>Bidding Documents</h3><form action='/?p=p_planning_cont&a=print_application&id={n['ref']}' method='post'>"
                    "<input type='hidden' name='public' value='1'><p>Download IFe-Q Document</p> "
                    "<input type='submit' name='download_form' value='Download'></form>")
            return self.send(page("e-Procurement Notice", f"<h3>{esc(n['title'])}</h3>" + notice_fields({**n, 'docs': 'none'}) + form))
        if p == "vendor_cont" and a == "all_procurements" and kind == "m":
            script = (MANUAL_SCRIPT.replace("__DATA__", json.dumps(MANUAL)).replace("__SIZE__", str(PAGE_SIZE))
                      .replace("__LOAD_MS__", str(LIST_LOAD_MS)))
            hidden = ("border:0;clip:rect(0 0 0 0);height:1px;margin:-1px;overflow:hidden;padding:0;"
                      "position:absolute;width:1px;white-space:nowrap")
            body = ("<h3>Manual Procurement Notices</h3><form id='form'><label>Status</label> "
                    f"<select id='status' class='select2-hidden-accessible' aria-hidden='true' tabindex='-1' style='{hidden}' "
                    "onchange=\"document.getElementById('shown').textContent = this.options[this.selectedIndex].text\">"
                    "<option value='0'>Any</option><option value='2' selected>Active</option><option value='4'>Closed</option></select>"
                    "<span id='shown' class='select2-selection'>Active</span> "
                    "<button type='button' id='button' onclick='load()'>Search</button></form>"
                    "<table><thead><tr><th>Ref No</th><th>Title</th><th>Procurement Entity</th><th>Closing</th><th>Action</th></tr></thead>"
                    "<tbody id='body'></tbody></table>"
                    "<button id='prev' onclick='pageNo--;draw()'>Previous</button> <button id='next' onclick='pageNo++;draw()'>Next</button>"
                    "<div id='modal' class='modal'><button class='close' onclick=\"document.getElementById('modal').classList.remove('show')\">×</button>"
                    "<div id='modal-body'></div></div>" + script)
            return self.send(page("Manual Procurement Notices", body))
        if p == "public_cont" and a == "view_proc_awarded_public":
            return self.send(self.award_list(q))
        if p == "public_cont" and a == "award_detail":
            aw = next((x for x in AWARDS if x["ref"] == q.get("ref")), None)
            body = (f"<h3>Procurement Award</h3><p>{esc(aw['title'])}</p>"
                    "<ul class='nav'><li><a href='#summary'>Summary</a></li><li><a href='#detailed' id='tab-detailed'>Detailed View</a></li></ul>"
                    "<div id='detailed'></div><script>document.getElementById('tab-detailed').addEventListener('click', e => { e.preventDefault();"
                    f"fetch('/api/award?ref={aw['ref']}').then(r => r.text()).then(t => document.getElementById('detailed').innerHTML = t); }});</script>")
            return self.send(page("Procurement Award", body))
        return self.send(page("Home", "<p>Mock procurement portal</p>"))

    def eproc_list(self, q: dict) -> bytes:
        status = q.get("status", "Active")
        number = int(q.get("page", 1))
        rows = [n for n in EPROC if n["status"] == status]
        part = rows[(number - 1) * PAGE_SIZE: number * PAGE_SIZE]
        last = number * PAGE_SIZE >= len(rows)
        base = f"/?p=vendor_cont&a=all_procurements&type=e&status={status}"
        options = "".join(f"<option{' selected' if s == status else ''}>{s}</option>" for s in ("Active", "Closed"))
        body = ("<h3>e-Procurement Notices</h3><form method='get' action='/'>"
                "<input type='hidden' name='p' value='vendor_cont'><input type='hidden' name='a' value='all_procurements'>"
                f"<input type='hidden' name='type' value='e'><select name='status'>{options}</select> "
                "<button type='submit'>Search</button></form>"
                "<table><tr><th>Ref No</th><th>Title</th><th>Procurement Entity</th><th>Closing Date</th><th></th></tr>")
        body += "".join(
            f"<tr><td>{n['ref']}</td><td>{esc(n['title'])}</td><td>{esc(n['entity'])}</td><td>{n['closing']}</td>"
            f"<td><a href='/?p=vendor_cont&a=view&id={n['ref']}'>View</a></td></tr>" for n in part)
        body += "</table><ul class='pagination'>"
        body += f"<li class='page-item{' disabled' if number == 1 else ''}'><a class='page-link' href='{base}&page={number - 1}'>Previous</a></li>"
        body += f"<li class='page-item{' disabled' if last else ''}'><a class='page-link' href='{base}&page={number + 1}'>Next</a></li></ul>"
        return page("e-Procurement Notices", body)

    def award_list(self, q: dict) -> bytes:
        number = int(q.get("page", 1))
        part = AWARDS[(number - 1) * PAGE_SIZE: number * PAGE_SIZE]
        pages = (len(AWARDS) + PAGE_SIZE - 1) // PAGE_SIZE
        body = ("<h3>Procurement Awards</h3><table><tr><th>Reference No.</th><th>Procurement Title</th>"
                "<th>Procuring Entity</th><th>Date of Award</th><th>Action</th></tr>")
        body += "".join(
            f"<tr><td>{a['ref']}</td><td>{esc(a['title'])}</td><td>{esc(a['entity'])}</td><td>{a['date']}</td>"
            f"<td><button onclick=\"location.href='/?p=public_cont&a=award_detail&ref={a['ref']}'\">View Details</button></td></tr>" for a in part)
        body += "</table><nav><ul class='pagination'>" + "".join(
            f"<li><a href='/?p=public_cont&a=view_proc_awarded_public&page={i}'>{i}</a></li>" for i in range(1, pages + 1)) + "</ul></nav>"
        return page("Procurement Awards", body)


def start(port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def settings_for(base: str, settings: dict) -> dict:
    """Point a settings dict at the mock portal."""
    settings["portal"]["base_url"] = base
    settings["portal"]["lists"]["eproc"]["url"] = base + "//?p=vendor_cont&a=all_procurements&type=e"
    settings["portal"]["lists"]["manual"]["url"] = base + "//?p=vendor_cont&a=all_procurements&type=m"
    settings["portal"]["lists"]["awards"]["url"] = base + "/?p=public_cont&a=view_proc_awarded_public"
    settings["crawl"]["delay_seconds"] = 0.05
    settings["crawl"]["page_timeout_seconds"] = 20
    return settings


if __name__ == "__main__":
    server, base = start(8765)
    print(f"Mock portal running at {base}/  (Ctrl+C to stop)")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.shutdown()
