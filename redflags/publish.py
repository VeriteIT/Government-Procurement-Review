"""Put the dashboard on GitHub Pages.

The dashboard is one self-contained HTML file. Publishing makes a fresh
one-commit branch (``gh-pages`` by default) holding just that file and pushes
it over the old one, so the repository does not grow with every daily copy.
GitHub Pages then serves it at https://<owner>.github.io/<repository>/.

Pushing uses the same git sign-in as ``git push`` on this computer (on
Windows, Git Credential Manager asks once and remembers).
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from .util import ROOT


class PublishError(RuntimeError):
    pass


def _git(args: list[str], cwd: Path, check: bool = True) -> str:
    try:
        done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=600)
    except FileNotFoundError as exc:
        raise PublishError("git is not installed or not on PATH") from exc
    if check and done.returncode != 0:
        raise PublishError(f"git {' '.join(args[:2])} failed: {(done.stderr or done.stdout).strip()[:400]}")
    return done.stdout.strip()


def pages_url(remote: str) -> str:
    m = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?/?$", remote)
    return f"https://{m.group(1).lower()}.github.io/{m.group(2)}/" if m else ""


def _push_files(files: dict[str, bytes], branch: str, message: str, settings: dict, log=print, push: bool = True) -> str:
    """Replace ``branch`` on the remote with one commit holding exactly ``files``. Returns the remote."""
    cfg = settings.get("publish") or {}
    remote = cfg.get("remote") or _git(["remote", "get-url", "origin"], ROOT)
    name = _git(["config", "user.name"], ROOT, check=False) or "redflags"
    email = _git(["config", "user.email"], ROOT, check=False) or "redflags@localhost"
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp)
        _git(["init", "-q"], site)
        _git(["checkout", "-q", "-b", branch], site)
        for rel, data in files.items():
            target = site / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        _git(["add", "-A"], site)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        _git(["-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "-q", "-m", f"{message} {stamp}"], site)
        if push:
            _git(["push", "-q", "--force", remote, f"HEAD:refs/heads/{branch}"], site)
    return remote


def publish(dashboard: str | Path, settings: dict, log=print, push: bool = True) -> str:
    """Push the dashboard to the Pages branch. Returns the address it will be served at."""
    cfg = settings.get("publish") or {}
    dashboard = Path(dashboard)
    if not dashboard.exists():
        raise PublishError(f"{dashboard} does not exist; run `python -m redflags build` first")
    html = dashboard.read_bytes()
    if b'"demo":true' in html:
        raise PublishError("this dashboard was built from the fictional sample data (`demo`); run `build` on scraped data before publishing")
    branch = cfg.get("branch") or "gh-pages"
    log(f"Publishing the dashboard to the {branch} branch")
    # .nojekyll: serve the file as it is
    remote = _push_files({"index.html": html, ".nojekyll": b""}, branch, "Dashboard built", settings, log, push)
    return pages_url(remote)


# ---------------------------------------------------------------------------
# Run reports: what the nightly job did, for whoever maintains the code
# ---------------------------------------------------------------------------

REPORT_FILES = ["notices.json", "awards.json", "flags.json"]
KEEP_LOGS = 14


def _redact(data: bytes) -> bytes:
    """Remove anything that looks like an API key before it leaves the computer."""
    import os

    text = data.decode("utf-8", errors="replace")
    text = re.sub(r"\b(sk-[A-Za-z0-9_-]{2,}-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{24,})", "[key removed]", text)
    for name, value in os.environ.items():
        if value and len(value) >= 16 and re.search(r"KEY|TOKEN|SECRET|PASSWORD", name, re.I):
            text = text.replace(value, "[key removed]")
    return text.encode("utf-8")


def report_files(out_dir: str | Path, logs_dir: str | Path | None = None) -> dict[str, bytes]:
    """The files a run report holds: recent logs, the records, the flags, the AI readings, the probe report.
    No bidding documents and no saved portal pages (too large; they stay on this computer)."""
    out = Path(out_dir)
    logs = Path(logs_dir) if logs_dir else ROOT / "logs"
    files: dict[str, bytes] = {}
    if logs.exists():
        for path in sorted(logs.glob("*.log"))[-KEEP_LOGS:]:
            files[f"logs/{path.name}"] = path.read_bytes()
    for name in REPORT_FILES:
        if (out / name).exists():
            files[f"data/{name}"] = (out / name).read_bytes()
    for path in sorted((out / "ai").glob("*.json")) if (out / "ai").exists() else []:
        files[f"data/ai/{path.name}"] = path.read_bytes()
    probe = out / "probe"
    if probe.exists():
        for path in sorted(probe.rglob("*")):
            if path.is_file() and path.stat().st_size < 5_000_000:
                files[f"data/probe/{path.relative_to(probe).as_posix()}"] = path.read_bytes()
    summary = {"pushed_at": datetime.now().isoformat(timespec="seconds"), "files": len(files)}
    if (out / "flags.json").exists():
        data = json.loads((out / "flags.json").read_text(encoding="utf-8"))
        counts: dict[str, int] = {}
        for process in data.get("processes", []):
            for flag in process.get("flags", []):
                if flag.get("status") == "flagged":
                    counts[flag["id"]] = counts.get(flag["id"], 0) + 1
        summary.update(built_at=data.get("generated_at"), procurements=len(data.get("processes", [])),
                       flagged=sum(1 for p in data.get("processes", []) if p.get("flag_count")), flags=counts)
    files["summary.json"] = json.dumps(summary, indent=2).encode("utf-8")
    files["README.md"] = (b"Run report pushed by `python -m redflags report` (or the nightly job) from the computer that "
                          b"runs the scraper. Each push replaces the previous one. Logs keep the last "
                          + str(KEEP_LOGS).encode() + b" days.\n")
    return {k: (_redact(v) if k.endswith((".log", ".txt", ".json", ".md")) else v) for k, v in files.items()}


def push_report(out_dir: str | Path, settings: dict, log=print, push: bool = True) -> str:
    """Push the run report to its own branch (``publish.reports_branch``, default ``run-reports``)."""
    branch = (settings.get("publish") or {}).get("reports_branch") or "run-reports"
    files = report_files(out_dir)
    log(f"Pushing the run report ({len(files)} files) to the {branch} branch")
    _push_files(files, branch, "Run report", settings, log, push)
    return branch
