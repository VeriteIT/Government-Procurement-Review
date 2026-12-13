"""Publishing the dashboard to a Pages branch, using a local repository in place of GitHub."""

import subprocess

import pytest

from redflags.publish import PublishError, pages_url, publish


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def test_publish_replaces_the_branch_with_one_commit(tmp_path):
    remote = tmp_path / "remote.git"
    git("init", "-q", "--bare", str(remote))
    settings = {"publish": {"remote": str(remote), "branch": "gh-pages"}}
    page = tmp_path / "index.html"
    for day in ("first", "second"):
        page.write_text(f"<html><body>{day} build</body></html>", encoding="utf-8")
        publish(page, settings, log=lambda *a: None)
    assert git("--git-dir", str(remote), "show", "gh-pages:index.html") == "<html><body>second build</body></html>"
    assert git("--git-dir", str(remote), "ls-tree", "--name-only", "gh-pages").split() == [".nojekyll", "index.html"]
    assert len(git("--git-dir", str(remote), "rev-list", "gh-pages").split()) == 1   # no pile-up of daily copies


def test_sample_data_dashboard_is_never_published(tmp_path):
    page = tmp_path / "index.html"
    page.write_text('<script>const DATA = {"processes":[{"id":"x","demo":true}]};</script>', encoding="utf-8")
    with pytest.raises(PublishError, match="fictional sample data"):
        publish(page, {"publish": {"remote": str(tmp_path / "nowhere.git")}}, log=lambda *a: None)


def test_pages_address():
    assert pages_url("https://github.com/VeriteIT/Government-Procurement-Review") == \
        "https://veriteit.github.io/Government-Procurement-Review/"
    assert pages_url("git@github.com:VeriteIT/Government-Procurement-Review.git") == \
        "https://veriteit.github.io/Government-Procurement-Review/"


def test_run_report_holds_logs_records_and_readings_but_no_documents_or_keys(tmp_path, monkeypatch):
    import json

    from redflags.publish import push_report, report_files

    key = "sk-or-v1-" + "a1b2c3d4" * 8
    monkeypatch.setenv("OPENROUTER_API_KEY", key)
    out, logs = tmp_path / "data", tmp_path / "logs"
    (out / "ai").mkdir(parents=True)
    (out / "documents" / "N1").mkdir(parents=True)
    (out / "documents" / "N1" / "bid.pdf").write_bytes(b"%PDF-1.4")
    (out / "ai" / "N1.json").write_text(json.dumps({"reply": "{}"}), encoding="utf-8")
    (out / "flags.json").write_text(json.dumps({"generated_at": "2026-12-13T01:00", "processes": [
        {"id": "N1", "flag_count": 1, "flags": [{"id": "R005", "status": "flagged"}]}]}), encoding="utf-8")
    logs.mkdir()
    for day in range(1, 17):
        (logs / f"daily-2026-12-{day:02d}.log").write_text(f"day {day}\nAuthorization: Bearer {key}\n", encoding="utf-8")

    files = report_files(out, logs)
    assert not any("documents" in name for name in files)
    assert "data/ai/N1.json" in files and "data/flags.json" in files
    assert sorted(n for n in files if n.startswith("logs/"))[0] == "logs/daily-2026-12-03.log"    # last 14 days
    assert all(key.encode() not in body for body in files.values())
    assert b"[key removed]" in files["logs/daily-2026-12-16.log"]
    summary = json.loads(files["summary.json"])
    assert summary["procurements"] == 1 and summary["flags"] == {"R005": 1}

    remote = tmp_path / "remote.git"
    git("init", "-q", "--bare", str(remote))
    push_report(out, {"publish": {"remote": str(remote)}}, log=lambda *a: None)
    assert "data/ai/N1.json" in git("--git-dir", str(remote), "ls-tree", "-r", "--name-only", "run-reports").split()
