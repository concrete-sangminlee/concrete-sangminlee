from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


SITE = load("build_readme_page", ROOT / "scripts" / "build_readme_page.py")
CHECK = load("check_site", ROOT / "scripts" / "check_site.py")
FIXED_AT = datetime(2026, 3, 15, 9, 0, tzinfo=UTC)
EM_DASH = "\u2014"


class CheckSiteTests(unittest.TestCase):
    built: Path
    page: str

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = Path(cls._tmp.name) / "built"
        SITE.build(SITE.README_PATH, cls.built / "index.html", generated_at=FIXED_AT)
        cls.page = (cls.built / "index.html").read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def check(self, page: str | None = None, **kwargs) -> list:
        """Run the check on a copy of the build, with the page optionally replaced."""
        with tempfile.TemporaryDirectory() as tmp:
            site_dir = Path(tmp) / "site"
            shutil.copytree(self.built, site_dir)
            if page is not None:
                (site_dir / "index.html").write_text(page, encoding="utf-8")
            setup = kwargs.pop("setup", None)
            if setup:
                setup(site_dir)
            return CHECK.check_site(site_dir, SITE.PAGES_URL, **kwargs)

    def errors(self, page: str | None = None, **kwargs) -> list[str]:
        return [problem.message for problem in self.check(page, **kwargs) if not problem.warning]

    def replaced(self, old: str, new: str, count: int = 1) -> str:
        self.assertIn(old, self.page)
        return self.page.replace(old, new, count)

    def assertError(self, errors: list[str], fragment: str) -> None:
        self.assertTrue(any(fragment in error for error in errors), f"No error containing {fragment!r} in {errors}")

    # The real build ---------------------------------------------------------

    def test_the_real_readme_builds_a_clean_site(self) -> None:
        self.assertEqual(self.check(), [])

    def test_a_generic_readme_builds_without_errors(self) -> None:
        markdown = """# Jane Doe

**Researcher | Example University**

[![Profile Site](https://img.shields.io/badge/Profile_Site-0f766e?style=for-the-badge)](https://example.com)

Applied machine learning researcher working on robust engineering systems.

## Publications

| Year | Publication |
|:----:|-------------|
| 2025 | **J. Doe**, A. Smith. "A paper title." *J. Things* 1(2). [[DOI](https://doi.org/10.1234/abcd)] |

## Activity
[![Streak Stats](https://streak-stats.demolab.com?user=janedoe)](https://git.io/streak-stats)
"""
        with tempfile.TemporaryDirectory() as tmp:
            readme = Path(tmp) / "README.md"
            readme.write_text(markdown, encoding="utf-8")
            SITE.build(readme, Path(tmp) / "site" / "index.html", generated_at=FIXED_AT)
            problems = CHECK.check_site(Path(tmp) / "site", SITE.PAGES_URL)
        self.assertEqual([problem.message for problem in problems if not problem.warning], [])
        warnings = [problem.message for problem in problems if problem.warning]
        self.assertTrue(any("image from another site" in warning for warning in warnings), warnings)

    # Document and headings --------------------------------------------------

    def test_missing_language(self) -> None:
        self.assertError(self.errors(self.replaced('<html lang="en">', "<html>")), "lang")

    def test_cut_off_description(self) -> None:
        start = self.page.index('<meta name="description" content="') + len('<meta name="description" content="')
        end = self.page.index('"', start)
        page = self.page[:start] + "A description that the build cut in the middle of a phrase and..." + self.page[end:]
        self.assertError(self.errors(page), "cut off")

    def test_second_h1_and_skipped_heading_level(self) -> None:
        page = self.replaced('<h2 class="section-title" id="news-title">News</h2>', "<h1>News</h1><h3>Skipped</h3><h5>Too far</h5>")
        errors = self.errors(page)
        self.assertError(errors, "Expected one <h1>, found 2")
        self.assertError(errors, "<h5> follows <h3>")

    # References and landmarks -----------------------------------------------

    def test_duplicate_id_and_dangling_references(self) -> None:
        page = self.replaced('id="research-title"', 'id="news-title"')
        page = page.replace('href="#code"', 'href="#nowhere"', 1)
        page = page.replace('aria-labelledby="outputs_title"', 'aria-labelledby="missing-label"', 1)
        errors = self.errors(page)
        self.assertError(errors, 'Duplicate id "news-title"')
        self.assertError(errors, '"#nowhere" has no matching id')
        self.assertError(errors, '"missing-label", which is not an id')

    def test_aside_inside_main_and_footer_inside_main(self) -> None:
        page = self.replaced('<section class="hero-side"', '<aside class="hero-side"')
        page = page.replace("    </main>\n", "", 1).replace("    </div>\n    <script>", "    </main>\n    </div>\n    <script>", 1)
        errors = self.errors(page)
        self.assertError(errors, "<aside> inside <main>")
        self.assertError(errors, "No page <footer> outside <main>")

    def test_unlabelled_nav(self) -> None:
        self.assertError(self.errors(self.replaced(' aria-label="Section navigation"', "")), "<nav> has no aria-label")

    # Names and links --------------------------------------------------------

    def test_image_without_alt_and_link_without_name(self) -> None:
        page = self.replaced("</main>", '<a href="https://example.com/x"><img src="favicon.svg" width="8" height="8"></a></main>')
        errors = self.errors(page)
        self.assertError(errors, "has no alt attribute")
        self.assertError(errors, "<a> has no accessible name")

    def test_image_alt_names_its_link(self) -> None:
        page = self.replaced("</main>", '<a href="https://example.com/x"><img src="favicon.svg" alt="Logo" width="8" height="8"></a></main>')
        self.assertEqual(self.errors(page), [])

    def test_unlabelled_badge_and_visible_svg(self) -> None:
        page = self.replaced(' aria-label="KR 10-2611457 B1, granted 2023"', "")
        page = page.replace('<svg class="theme-toggle-moon" aria-hidden="true"', '<svg class="theme-toggle-moon"', 1)
        errors = self.errors(page)
        self.assertError(errors, 'role="img"> has no aria-label')
        self.assertError(errors, "<svg> is neither labelled")

    def test_table_without_label_or_scopes(self) -> None:
        page = self.replaced('<table aria-labelledby="background-title" class="md-table md-table-stack">', '<table class="md-table">')
        page = page.replace('<th scope="col">Degree</th>', "<th>Degree</th>", 1)
        errors = self.errors(page)
        self.assertError(errors, "<table> has no caption or label")
        self.assertError(errors, "<th> has no scope")

    def test_unsafe_links(self) -> None:
        page = self.replaced('target="_blank" rel="noreferrer">Google Scholar', 'target="_blank">Google Scholar')
        page = page.replace('href="mailto:', 'href="javascript:alert(1)//', 1)
        errors = self.errors(page)
        self.assertError(errors, 'has no rel="noopener"')
        self.assertError(errors, '"javascript:" scheme')

    # Metadata ---------------------------------------------------------------

    def test_canonical_and_og_url_must_name_this_page(self) -> None:
        page = self.replaced(f'<link rel="canonical" href="{SITE.PAGES_URL}"', f'<link rel="canonical" href="{SITE.SITE_URL}"')
        page = page.replace(f'<meta property="og:url" content="{SITE.PAGES_URL}"', f'<meta property="og:url" content="{SITE.SITE_URL}"', 1)
        errors = self.errors(page)
        self.assertError(errors, "Canonical is")
        self.assertError(errors, "og:url does not name this page")

    def test_preview_image_must_be_a_local_png(self) -> None:
        page = self.replaced(f'<meta property="og:image" content="{SITE.PAGES_URL}og-preview.png?v=', '<meta property="og:image" content="https://example.com/x.svg?v=')
        self.assertError(self.errors(page), "should be a PNG served from")

    def test_stylesheet_braces_must_balance(self) -> None:
        self.assertError(self.errors(self.replaced("@media print{", "@media print{{")), "stylesheet has")

    def test_require_preview_png(self) -> None:
        remove_png = lambda site_dir: (site_dir / "og-preview.png").unlink(missing_ok=True)
        self.assertEqual(self.errors(setup=remove_png), [])
        self.assertError(self.errors(setup=remove_png, require_preview_png=True), "og:image og-preview.png was not rendered")

    def test_structured_data_must_parse_and_resolve(self) -> None:
        dangling = self.replaced('"author": [{"@id": "', '"author": [{"@id": "https://example.com/#nobody"}, {"@id": "')
        self.assertError(self.errors(dangling), "refers to https://example.com/#nobody")
        broken = self.replaced('<script type="application/ld+json">', '<script type="application/ld+json">{')
        self.assertError(self.errors(broken), "JSON-LD does not parse")

    # Security and requests --------------------------------------------------

    def test_csp_hashes_must_match_the_inline_scripts(self) -> None:
        page = self.replaced("localStorage.getItem('theme')", "localStorage.getItem('mode')")
        errors = self.errors(page)
        self.assertError(errors, "CSP blocks an inline script")
        self.assertError(errors, "matches no script on the page")

    def test_csp_must_not_allow_unsafe_inline_scripts(self) -> None:
        self.assertError(self.errors(self.replaced("script-src ", "script-src 'unsafe-inline' ")), "allows 'unsafe-inline'")

    def test_csp_must_let_audits_read_robots_txt(self) -> None:
        self.assertError(self.errors(self.replaced("connect-src 'self'", "connect-src 'none'")), "reading /robots.txt")

    def test_third_party_requests(self) -> None:
        page = self.replaced("</head>", '<script src="https://cdn.example.com/x.js"></script>\n<link rel="stylesheet" href="https://fonts.example.com/a.css" /></head>')
        page = page.replace("</main>", '<img src="https://img.example.com/b.png" alt="B" width="8" height="8"></main>', 1)
        problems = self.check(page)
        errors = [problem.message for problem in problems if not problem.warning]
        warnings = [problem.message for problem in problems if problem.warning]
        self.assertError(errors, "loads a script from another site: https://cdn.example.com/x.js")
        self.assertError(errors, "loads a style from another site: https://fonts.example.com/a.css")
        self.assertFalse(any("img.example.com" in error for error in errors))
        self.assertTrue(any("img.example.com" in warning for warning in warnings))

    def test_missing_local_file(self) -> None:
        remove_font = lambda site_dir: (site_dir / "fonts" / "manrope-latin.woff2").unlink()
        self.assertError(self.errors(setup=remove_font), "fonts/manrope-latin.woff2, which is not in the build")

    # Style and size ---------------------------------------------------------

    def test_dash_in_visible_text_or_metadata(self) -> None:
        page = self.replaced("Selected Conference Papers</h3>", f"Selected Conference Papers {EM_DASH} 2026</h3>")
        page = page.replace('content="Sang Min Lee | Research Profile"', f'content="Sang Min Lee {EM_DASH} Research Profile"', 1)
        errors = self.errors(page)
        self.assertError(errors, "An em dash in <h3> text")
        self.assertError(errors, "An em dash in <meta> content")

    def test_dash_in_style_is_fine(self) -> None:
        self.assertEqual(self.errors(self.replaced("</style>", f"/* {EM_DASH} */</style>")), [])

    def test_page_over_budget(self) -> None:
        page = self.replaced("</body>", "<!--" + "x" * CHECK.PAGE_BUDGET + "--></body>")
        errors = self.errors(page)
        self.assertError(errors, "over the 80,000 byte budget")
        self.assertError(errors, "The first load is")

    # Command line -----------------------------------------------------------

    def test_main_reports_problems_and_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            site_dir = Path(tmp) / "site"
            shutil.copytree(self.built, site_dir)
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}):
                self.assertEqual(CHECK.main(["check_site.py", "--site-dir", str(site_dir)]), 0)
            self.assertIn("Site check: OK.", out.getvalue())
            (site_dir / "index.html").write_text(self.page.replace('<html lang="en">', "<html>"), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}):
                self.assertEqual(CHECK.main(["check_site.py", "--site-dir", str(site_dir)]), 1)
            self.assertIn("::error file=docs/index.html,line=", out.getvalue())

    def test_missing_build(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            problems = CHECK.check_site(Path(tmp), SITE.PAGES_URL)
        self.assertEqual(len(problems), 1)
        self.assertIn("make build", problems[0].message)


if __name__ == "__main__":
    unittest.main()
