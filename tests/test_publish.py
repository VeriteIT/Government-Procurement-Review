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
