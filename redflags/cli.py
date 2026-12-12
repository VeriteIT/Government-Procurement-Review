"""Command line for the red-flag tracker.

    python -m redflags probe       look at the portal and write a structure report
    python -m redflags scrape      collect notices, awards and bidding documents
    python -m redflags build       turn what was collected into the dashboard
    python -m redflags run         scrape, then build
    python -m redflags demo        build the dashboard from the bundled sample data
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import pipeline
from .util import ROOT, load_settings


def _crawler(args, settings):
    from .scraper.crawl import Crawler

    if args.delay is not None:
        settings["crawl"]["delay_seconds"] = args.delay
    if getattr(args, "no_documents", False):
        settings["crawl"]["download_documents"] = False
    return Crawler(settings, args.out, headless=not args.show, refresh=getattr(args, "refresh", False))


def cmd_probe(args, settings) -> int:
    from .scraper.crawl import PortalUnreachable

    print("Starting Chrome and checking that promise.lk answers")
    with _crawler(args, settings) as crawler:
        try:
            crawler.check_access()
        except PortalUnreachable as exc:
            print(exc)
            return 2
        print("promise.lk answered. Looking at each list once.")
        report = crawler.probe()
    print(f"\nProbe finished. Report: {report}")
    print(f"Send the whole folder {report.parent} back so the scraper can be tuned to the real pages.")
    return 0


def cmd_scrape(args, settings) -> int:
    from .scraper.crawl import PortalUnreachable

    lists = args.lists or list(settings["portal"]["lists"])
    unknown = [name for name in lists if name not in settings["portal"]["lists"]]
    if unknown:
        print(f"Unknown list(s): {', '.join(unknown)}. Choose from: {', '.join(settings['portal']['lists'])}")
        return 1
    statuses = args.status or None
    with _crawler(args, settings) as crawler:
        try:
            crawler.check_access()
            for list_id in lists:
                crawler.crawl_list(list_id, statuses=statuses if settings["portal"]["lists"][list_id]["kind"] == "notice" else None,
                                   max_pages=args.max_pages, max_details=args.limit)
        except PortalUnreachable as exc:
            print(exc)
            return 2
        except KeyboardInterrupt:
            print("\nStopped. Run the same command again to carry on where it left off.")
        stats = crawler.stats
    print(
        f"\nScrape finished: {stats['list_pages']} list pages, {stats['details']} new records, "
        f"{stats['skipped']} already saved, {stats['documents']} documents, {stats['errors']} errors."
    )
    return 0


def cmd_build(args, settings) -> int:
    out = Path(args.out)
    if not (out / "raw").exists():
        print(f"Nothing has been scraped into {out} yet. Run `python -m redflags scrape` first, or `python -m redflags demo`.")
        return 1
    print("Reading saved pages")
    notices, awards = pipeline.build_records(out, settings)
    print("Reading bidding documents")
    notices = pipeline.read_documents(out, notices)
    data = pipeline.compute_flags(out, notices, awards, settings, source_note="Scraped from promise.lk public pages.")
    target = pipeline.build_dashboard(data, args.dashboard)
    _summary(data, target)
    return 0


def cmd_demo(args, settings) -> int:
    notices, awards, note = pipeline.load_sample()
    data = pipeline.compute_flags(args.out, notices, awards, settings, source_note=note)
    target = pipeline.build_dashboard(data, args.dashboard)
    _summary(data, target)
    return 0


def cmd_run(args, settings) -> int:
    code = cmd_scrape(args, settings)
    return code if code else cmd_build(args, settings)


def _summary(data: dict, target: Path) -> None:
    processes = data["processes"]
    flagged = [p for p in processes if p["flag_count"]]
    print(f"\n{len(processes)} procurements, {len(flagged)} with at least one red flag.")
    counts: dict[str, int] = {}
    for p in processes:
        for f in p["flags"]:
            if f["status"] == "flagged":
                counts[f["id"]] = counts.get(f["id"], 0) + 1
    for flag in data["catalogue"]:
        if flag["id"] in counts:
            print(f"  {flag['id']}  {counts[flag['id']]:>4}  {flag['name']}")
    print(f"\nDashboard: {target.resolve()}  (open it in a browser)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="redflags", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--settings", default=None, help="path to a settings file (default: config/settings.yaml)")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p, scraping: bool):
        p.add_argument("--out", default=str(ROOT / "data"), help="folder for collected data (default: data)")
        if scraping:
            p.add_argument("--show", action="store_true", help="show the browser window instead of running hidden")
            p.add_argument("--delay", type=float, default=None, help="seconds to wait between pages")

    p = sub.add_parser("probe", help="save one page of each list and describe its structure")
    common(p, True)

    for name in ("scrape", "run"):
        p = sub.add_parser(name, help="collect notices, awards and documents" + (" then build the dashboard" if name == "run" else ""))
        common(p, True)
        p.add_argument("--lists", nargs="+", metavar="LIST", help="which lists: eproc manual awards (default: all)")
        p.add_argument("--status", nargs="+", metavar="STATUS", help="notice statuses to walk (default: Active Closed)")
        p.add_argument("--max-pages", type=int, default=0, help="stop each list after this many pages")
        p.add_argument("--limit", type=int, default=0, help="stop each list after this many new records")
        p.add_argument("--no-documents", action="store_true", help="do not download bidding documents")
        p.add_argument("--refresh", action="store_true", help="fetch records again even if already saved")
        if name == "run":
            p.add_argument("--dashboard", default=str(ROOT / "dashboard" / "dist" / "index.html"))

    p = sub.add_parser("build", help="parse what was scraped, compute flags, write the dashboard")
    common(p, False)
    p.add_argument("--dashboard", default=str(ROOT / "dashboard" / "dist" / "index.html"))

    p = sub.add_parser("demo", help="build the dashboard from the bundled sample data")
    p.add_argument("--out", default=str(ROOT / "data" / "demo"))
    p.add_argument("--dashboard", default=str(ROOT / "dashboard" / "dist" / "index.html"))

    args = parser.parse_args(argv)
    settings = load_settings(args.settings)
    handler = {"probe": cmd_probe, "scrape": cmd_scrape, "build": cmd_build, "demo": cmd_demo, "run": cmd_run}[args.command]
    return handler(args, settings)


if __name__ == "__main__":
    sys.exit(main())
