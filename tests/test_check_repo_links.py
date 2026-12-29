from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "check_repo_links.py"
SPEC = importlib.util.spec_from_file_location("check_repo_links", SCRIPT_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

SAMPLE = """# Jane Doe

[![Badge](https://img.shields.io/badge/x-y-z)](https://github.com/jane)

- [**tool**](https://github.com/jane/tool): A tool
- [**old-name**](https://github.com/jane/old-name/): Renamed since
- [Issue](https://github.com/jane/tool/issues/3) and [site](https://jane.github.io/)
"""


def found(full_name: str, private: bool = False, archived: bool = False):
    return MODULE.RepoStatus(found=True, full_name=full_name, private=private, archived=archived)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class CheckRepoLinksTests(unittest.TestCase):
    def run_check(self, markdown: str, answers: dict) -> tuple[int, str, list[str]]:
        asked: list[str] = []

        def lookup(full_name: str):
            asked.append(full_name)
            return answers[full_name]

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "README.md"
            path.write_text(markdown, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {"GITHUB_ACTIONS": ""}):
                code = MODULE.check(path, lookup=lookup)
        return code, out.getvalue(), asked

    def test_finds_only_repository_front_page_links(self) -> None:
        links = MODULE.find_repo_links(SAMPLE)
        self.assertEqual(
            [(link.full_name, link.line) for link in links],
            [("jane/tool", 5), ("jane/old-name", 6)],
        )

    def test_the_readme_links_its_code_repositories(self) -> None:
        links = MODULE.find_repo_links((ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(links), 1)
        self.assertTrue(all(link.owner == "concrete-sangminlee" for link in links))

    def test_public_repositories_pass(self) -> None:
        code, out, _ = self.run_check(
            SAMPLE, {"jane/tool": found("jane/tool"), "jane/old-name": found("jane/old-name")}
        )
        self.assertEqual(code, 0)
        self.assertIn("ok: jane/tool", out)
        self.assertIn("2 repository link(s) in README.md: 0 broken", out)

    def test_missing_repository_fails(self) -> None:
        code, out, _ = self.run_check(SAMPLE, {"jane/tool": MODULE.MISSING, "jane/old-name": found("jane/old-name")})
        self.assertEqual(code, 1)
        self.assertIn("ERROR: README.md:5:", out)
        self.assertIn("missing or private", out)

    def test_private_repository_fails(self) -> None:
        code, out, _ = self.run_check(
            SAMPLE, {"jane/tool": found("jane/tool", private=True), "jane/old-name": found("jane/old-name")}
        )
        self.assertEqual(code, 1)
        self.assertIn("1 broken", out)

    def test_renamed_repository_is_a_warning_with_the_new_link(self) -> None:
        code, out, _ = self.run_check(
            SAMPLE, {"jane/tool": found("jane/tool"), "jane/old-name": found("jane/new-name")}
        )
        self.assertEqual(code, 0)
        self.assertIn("WARNING: README.md:6:", out)
        self.assertIn("https://github.com/jane/new-name", out)

    def test_different_letter_case_is_not_a_rename(self) -> None:
        code, out, _ = self.run_check(
            SAMPLE, {"jane/tool": found("Jane/Tool"), "jane/old-name": found("jane/old-name")}
        )
        self.assertEqual(code, 0)
        self.assertNotIn("WARNING", out)

    def test_archived_repository_is_a_notice(self) -> None:
        code, out, _ = self.run_check(
            SAMPLE, {"jane/tool": found("jane/tool", archived=True), "jane/old-name": found("jane/old-name")}
        )
        self.assertEqual(code, 0)
        self.assertIn("NOTICE: README.md:5:", out)

    def test_unreachable_api_warns_without_failing(self) -> None:
        code, out, _ = self.run_check(
            SAMPLE, {"jane/tool": MODULE.UNREACHABLE, "jane/old-name": MODULE.UNREACHABLE}
        )
        self.assertEqual(code, 0)
        self.assertEqual(out.count("WARNING"), 2)

    def test_each_repository_is_looked_up_once(self) -> None:
        markdown = "[a](https://github.com/jane/tool)\n[b](https://github.com/Jane/Tool)\n"
        code, _, asked = self.run_check(markdown, {"jane/tool": found("jane/tool")})
        self.assertEqual(code, 0)
        self.assertEqual(asked, ["jane/tool"])

    def test_github_actions_annotations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "README.md"
            path.write_text("[a](https://github.com/jane/tool)\n", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}):
                MODULE.check(path, lookup=lambda name: MODULE.MISSING)
        self.assertIn("::error file=README.md,line=1::", out.getvalue())

    def test_lookup_reads_the_api_answer(self) -> None:
        body = json.dumps({"full_name": "jane/tool", "private": False, "archived": True}).encode()
        with mock.patch.object(MODULE.urllib.request, "urlopen", return_value=FakeResponse(body)):
            status = MODULE.lookup_repo("jane/tool")
        self.assertEqual(status, found("jane/tool", archived=True))

    def test_lookup_sends_the_token_when_set(self) -> None:
        body = json.dumps({"full_name": "jane/tool"}).encode()
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "t0ken"}), mock.patch.object(
            MODULE.urllib.request, "urlopen", return_value=FakeResponse(body)
        ) as urlopen:
            MODULE.lookup_repo("jane/tool")
        self.assertEqual(urlopen.call_args.args[0].get_header("Authorization"), "Bearer t0ken")

    def test_lookup_treats_404_as_missing(self) -> None:
        error = urllib.error.HTTPError("u", 404, "Not Found", {}, io.BytesIO(b"{}"))
        with mock.patch.object(MODULE.urllib.request, "urlopen", side_effect=error):
            self.assertEqual(MODULE.lookup_repo("jane/tool"), MODULE.MISSING)

    def test_lookup_treats_rate_limits_as_unreachable(self) -> None:
        error = urllib.error.HTTPError("u", 403, "Forbidden", {}, io.BytesIO(b"{}"))
        with mock.patch.object(MODULE.urllib.request, "urlopen", side_effect=error):
            self.assertEqual(MODULE.lookup_repo("jane/tool"), MODULE.UNREACHABLE)

    def test_lookup_retries_network_errors_then_gives_up(self) -> None:
        with mock.patch.object(
            MODULE.urllib.request, "urlopen", side_effect=urllib.error.URLError("down")
        ) as urlopen, mock.patch.object(MODULE.time, "sleep"):
            self.assertEqual(MODULE.lookup_repo("jane/tool", attempts=3), MODULE.UNREACHABLE)
        self.assertEqual(urlopen.call_count, 3)

    def test_links_to_the_owners_site(self) -> None:
        root = MODULE.SITE_ROOT
        pages = {root: (200, '<section id="publications">'), root + "cv.pdf": (404, ""), root + "ko/": (0, "")}

        def run(markdown: str) -> tuple[int, str]:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "README.md"
                path.write_text(markdown, encoding="utf-8")
                out = io.StringIO()
                with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {"GITHUB_ACTIONS": ""}):
                    code = MODULE.check_site_links(path, fetch=pages.__getitem__)
            return code, out.getvalue()

        self.assertEqual(run(f"[Site]({root}) [List]({root}#publications)")[0], 0)
        self.assertEqual(run(f"[Korean]({root}ko/)")[0], 0)
        for bad, message in (("cv.pdf", "is not there (404)"), ("#papers", 'has no section "#papers"')):
            code, output = run(f"[x]({root}{bad})")
            self.assertEqual(code, 1)
            self.assertIn(message, output)
        # A page that cannot be reached is a warning, even when the link names a section.
        self.assertEqual(run(f"[x]({root}ko/#news)")[0], 0)

    def test_a_broken_site_link_fails_the_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "README.md"
            path.write_text("# x", encoding="utf-8")
            with mock.patch.object(MODULE, "check", return_value=0), mock.patch.object(MODULE, "check_site_links", return_value=1):
                self.assertEqual(MODULE.main(["check_repo_links.py", str(path)]), 1)

    def test_a_missing_page_is_told_from_an_unreachable_one(self) -> None:
        gone = urllib.error.HTTPError(MODULE.SITE_ROOT, 404, "Not Found", None, None)
        with mock.patch.object(MODULE.urllib.request, "urlopen", side_effect=gone):
            self.assertEqual(MODULE.fetch_page(MODULE.SITE_ROOT), (404, ""))
        with mock.patch.object(MODULE.urllib.request, "urlopen", side_effect=OSError):
            self.assertEqual(MODULE.fetch_page(MODULE.SITE_ROOT), (0, ""))


if __name__ == "__main__":
    unittest.main()
