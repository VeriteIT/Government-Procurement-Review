"""The steps after scraping: saved pages -> records -> document facts -> flags -> dashboard."""

from __future__ import annotations

import json
from pathlib import Path

from . import documents
from .flags import engine
from .scraper import parse
from .util import ROOT, read_json, safe_name, write_json


def build_records(out_dir: str | Path, settings: dict, log=print) -> tuple[list[dict], list[dict]]:
    """Parse every saved notice and award page under ``<out>/raw``."""
    out = Path(out_dir)
    notices: dict[str, dict] = {}
    awards: dict[str, dict] = {}
    for list_id, spec in settings["portal"]["lists"].items():
        folder = out / "raw" / list_id / "detail"
        if not folder.exists():
            continue
        count = 0
        for meta_path in sorted(folder.glob("*.json")):
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            html_path = meta_path.with_suffix(".html")
            html = html_path.read_text(encoding="utf-8") if html_path.exists() else "<html></html>"
            row = meta.get("list_row") or {}
            if spec["kind"] == "notice":
                record = parse.parse_notice(html, meta.get("url") or spec["url"], list_id, row)
                record.setdefault("ref", meta["key"])
                record["ref"] = record["ref"] or meta["key"]
                if meta.get("status"):
                    record["status"] = meta["status"]
                _merge_documents(record, meta, bool(settings["crawl"].get("download_documents", True)))
                record["scraped_at"] = meta.get("fetched_at")
                notices[record["ref"]] = record
            else:
                record = parse.parse_award(html, meta.get("url") or spec["url"], row)
                record["ref"] = record.get("ref") or meta["key"]
                record["scraped_at"] = meta.get("fetched_at")
                for part in parse.split_lots(record):
                    awards[(part["ref"], part.get("lot_of") and part.get("lot"))] = part
            count += 1
        log(f"  {list_id}: {count} records")
    notice_list, award_list = list(notices.values()), list(awards.values())
    write_json(out / "notices.json", notice_list)
    write_json(out / "awards.json", award_list)
    return notice_list, award_list


def _merge_documents(record: dict, meta: dict, downloads_on: bool) -> None:
    fetched = {d.get("url"): d for d in meta.get("documents") or [] if d.get("url")}
    merged = []
    for doc in record.get("documents") or []:
        merged.append({**doc, **fetched.pop(doc["url"], {})})
    merged.extend(d for d in (meta.get("documents") or []) if not d.get("url"))
    merged.extend(fetched.values())
    record["documents"] = merged
    record["documents_checked"] = meta.get("opened_as") not in ("", "list-row-only") and (
        downloads_on or bool(merged)
    )


def read_documents(out_dir: str | Path, notices: list[dict], log=print) -> list[dict]:
    """Extract text from each notice's downloaded files and pull out the facts."""
    out = Path(out_dir)
    for notice in notices:
        texts = []
        for doc in notice.get("documents") or []:
            if doc.get("status") != "ok" or not doc.get("file"):
                continue
            path = out / doc["file"].replace("\\", "/")     # saved on Windows before paths were stored with "/"
            if not path.exists():
                continue
            cache = out / "text" / safe_name(notice["ref"]) / (path.name + ".json")
            cached = read_json(cache)
            if not cached or cached.get("sha256") != doc.get("sha256"):
                cached = documents.extract_text(path)
                cached["sha256"] = doc.get("sha256")
                write_json(cache, cached)
            doc["pages"] = cached.get("pages")
            doc["needs_ocr"] = cached.get("needs_ocr")
            doc["read_error"] = cached.get("error")
            texts.append({"name": doc.get("name") or path.name, "text": cached.get("text", ""), "needs_ocr": cached.get("needs_ocr")})
        if texts:
            notice["doc_facts"] = documents.analyse(texts)
    write_json(out / "notices.json", notices)
    log(f"  documents read for {sum(1 for n in notices if n.get('doc_facts'))} notices")
    return notices


def compute_flags(out_dir: str | Path, notices: list[dict], awards: list[dict], settings: dict, source_note: str = "") -> dict:
    data = engine.run(notices, awards, settings)
    data["source_note"] = source_note
    write_json(Path(out_dir) / "flags.json", data)
    return data


def build_dashboard(data: dict, target: str | Path) -> Path:
    """Write a single self-contained HTML file with the data embedded."""
    template = (ROOT / "dashboard" / "template.html").read_text(encoding="utf-8")
    payload = json.dumps(_slim(data), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(template.replace("/*__DATA__*/null", payload), encoding="utf-8")
    return target


def _slim(data: dict) -> dict:
    """Drop bulky fields the dashboard does not show."""
    slim = dict(data)
    slim["processes"] = []
    for p in data["processes"]:
        q = {k: v for k, v in p.items() if k != "doc_facts"}
        facts = p.get("doc_facts") or {}
        q["docs_read"] = facts.get("documents_read", 0)
        q["docs_need_ocr"] = facts.get("documents_needing_ocr", 0)
        slim["processes"].append(q)
    return slim


def load_sample() -> tuple[list[dict], list[dict], str]:
    folder = ROOT / "sample_data"
    notices = read_json(folder / "notices.json", [])
    awards = read_json(folder / "awards.json", [])
    note = (folder / "NOTE.txt").read_text(encoding="utf-8").strip() if (folder / "NOTE.txt").exists() else ""
    return notices, awards, note
