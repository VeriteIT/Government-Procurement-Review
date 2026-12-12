"""Put the dashboard on GitHub Pages.

The dashboard is one self-contained HTML file. Publishing makes a fresh
one-commit branch (``gh-pages`` by default) holding just that file and pushes
it over the old one, so the repository does not grow with every daily copy.
GitHub Pages then serves it at https://<owner>.github.io/<repository>/.

Pushing uses the same git sign-in as ``git push`` on this computer (on
Windows, Git Credential Manager asks once and remembers).
"""

from __future__ import annotations

import re
import shutil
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


def publish(dashboard: str | Path, settings: dict, log=print, push: bool = True) -> str:
    """Push the dashboard to the Pages branch. Returns the address it will be served at."""
    cfg = settings.get("publish") or {}
    dashboard = Path(dashboard)
    if not dashboard.exists():
        raise PublishError(f"{dashboard} does not exist; run `python -m redflags build` first")
    html = dashboard.read_text(encoding="utf-8")
    if '"demo":true' in html:
        raise PublishError("this dashboard was built from the fictional sample data (`demo`); run `build` on scraped data before publishing")
    remote = cfg.get("remote") or _git(["remote", "get-url", "origin"], ROOT)
    branch = cfg.get("branch") or "gh-pages"
    name = _git(["config", "user.name"], ROOT, check=False) or "redflags"
    email = _git(["config", "user.email"], ROOT, check=False) or "redflags@localhost"

    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp)
        _git(["init", "-q"], site)
        _git(["checkout", "-q", "-b", branch], site)
        shutil.copyfile(dashboard, site / "index.html")
        (site / ".nojekyll").write_text("", encoding="utf-8")     # serve the file as it is
        _git(["add", "-A"], site)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        _git(["-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "-q", "-m", f"Dashboard built {stamp}"], site)
        if push:
            log(f"Publishing the dashboard to the {branch} branch")
            _git(["push", "-q", "--force", remote, f"HEAD:refs/heads/{branch}"], site)
    return pages_url(remote)
