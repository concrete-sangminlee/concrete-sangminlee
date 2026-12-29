"""Check the README's links to GitHub repositories and to the owner's own site.

Usage: python3 scripts/check_repo_links.py [path/to/README.md]

- A link to https://github.com/<owner>/<repo> whose repository is missing or
  private fails the run, because visitors who click it see GitHub's 404 page.
- A repository that was renamed or moved is a warning: GitHub still redirects
  the old link, but the README should name the repository as it is now.
- An archived repository is a notice, since the link still works.
- A link to a page, file or #section of the owner's site that is not there fails
  the run too. Those addresses are built from another repository, so nothing else
  here would notice when one moves.
- If the GitHub API or the site cannot be reached or rate-limits the check, that link is
  reported as a warning and does not fail the run.

Set GITHUB_TOKEN to raise the API rate limit; the GitHub Actions workflow does.
On GitHub Actions the results are printed as workflow annotations.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README_PATH = ROOT / "README.md"
API_ROOT = "https://api.github.com/repos/"
SITE_ROOT = "https://concrete-sangminlee.github.io/"
SITE_LINK_RE = re.compile(rf"\]\(({re.escape(SITE_ROOT)}[^()\s]*)\)")
USER_AGENT = "profile-readme-repo-check/1.0"
# Only links to a repository's front page: github.com/<owner>/<repo>, optionally with a trailing slash.
REPO_LINK_RE = re.compile(
    r"\]\((https://(?:www\.)?github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)/([A-Za-z0-9._-]+?)(?:\.git)?/?)\)"
)


@dataclass(frozen=True)
class RepoLink:
    url: str
    owner: str
    repo: str
    line: int

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}"


@dataclass(frozen=True)
class RepoStatus:
    """What the GitHub API said about a repository. found is None when it could not be checked."""

    found: bool | None
    full_name: str = ""
    private: bool = False
    archived: bool = False


UNREACHABLE = RepoStatus(found=None)
MISSING = RepoStatus(found=False)


def find_repo_links(markdown: str) -> list[RepoLink]:
    links: list[RepoLink] = []
    for line_number, line in enumerate(markdown.splitlines(), start=1):
        for match in REPO_LINK_RE.finditer(line):
            links.append(RepoLink(url=match.group(1), owner=match.group(2), repo=match.group(3), line=line_number))
    return links


def lookup_repo(full_name: str, timeout: float = 15.0, attempts: int = 3) -> RepoStatus:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(API_ROOT + full_name, headers=headers)
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = json.load(response)
            if isinstance(body, dict) and isinstance(body.get("full_name"), str):
                return RepoStatus(
                    found=True,
                    full_name=body["full_name"],
                    private=bool(body.get("private")),
                    archived=bool(body.get("archived")),
                )
        except urllib.error.HTTPError as error:
            # A private repository also answers 404 to anyone without access, which is what visitors see.
            if error.code == 404:
                return MISSING
            # 403 and 429 are rate limits or a refused token; another attempt rarely helps.
            if error.code in {401, 403, 429}:
                return UNREACHABLE
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
            pass
        if attempt + 1 < attempts:
            time.sleep(2**attempt)
    return UNREACHABLE


def report(level: str, message: str, path: Path, line: int) -> None:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::{level} file={path.name},line={line}::{message}")
    else:
        print(f"{level.upper()}: {path.name}:{line}: {message}")


def check(path: Path, lookup: Callable[[str], RepoStatus] = lookup_repo) -> int:
    links = find_repo_links(path.read_text(encoding="utf-8"))
    broken = 0
    # A repository can be linked more than once; ask GitHub once per repository.
    answers: dict[str, RepoStatus] = {}
    for link in links:
        key = link.full_name.lower()
        if key not in answers:
            answers[key] = lookup(link.full_name)
        status = answers[key]
        if status.found is None:
            report("warning", f"Could not reach the GitHub API to check {link.full_name}.", path, link.line)
        elif not status.found or status.private:
            broken += 1
            report(
                "error",
                f"{link.url} shows GitHub's 404 page: {link.full_name} is missing or private. "
                "Make it public, fix the link, or remove it.",
                path,
                link.line,
            )
        else:
            if status.full_name.lower() != key:
                report(
                    "warning",
                    f"{link.full_name} is now {status.full_name}; GitHub redirects the old link, "
                    f"but it should become https://github.com/{status.full_name}.",
                    path,
                    link.line,
                )
            if status.archived:
                report("notice", f"{status.full_name} is archived; the link still works.", path, link.line)
            if status.full_name.lower() == key and not status.archived:
                print(f"ok: {link.full_name}")
    print(f"Checked {len(links)} repository link(s) in {path.name}: {broken} broken.")
    return 1 if broken else 0


def fetch_page(url: str, timeout: float = 15.0) -> tuple[int, str]:
    """(status, body) for a page of the owner's site. Status 0 means that it could not be reached."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, ""
    except (urllib.error.URLError, http.client.HTTPException, OSError):
        return 0, ""


def check_site_links(path: Path, fetch: Callable[[str], tuple[int, str]] = fetch_page) -> int:
    broken = 0
    answers: dict[str, tuple[int, str]] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        for url in SITE_LINK_RE.findall(line):
            page, _, fragment = url.partition("#")
            if page not in answers:
                answers[page] = fetch(page)
            status, body = answers[page]
            if status in {404, 410}:
                broken += 1
                report("error", f"{url} is not there ({status}). Fix the link or restore the page.", path, number)
            elif status != 200:
                report("warning", f"Could not check {url} (status {status or 'none'}).", path, number)
            elif fragment and not re.search(rf"""\bid=["']?{re.escape(fragment)}["'\s>]""", body):
                broken += 1
                report("error", f'{page} has no section "#{fragment}" any more.', path, number)
            else:
                print(f"ok: {url}")
    return 1 if broken else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Check the README's links to repositories and to the owner's site.")
    parser.add_argument("path", nargs="?", type=Path, default=README_PATH)
    args = parser.parse_args(argv[1:])
    return max(check(args.path), check_site_links(args.path))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
