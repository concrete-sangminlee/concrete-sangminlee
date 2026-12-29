from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import re
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "build_readme_page.py"
SPEC = importlib.util.spec_from_file_location("build_readme_page", SCRIPT_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

FIXED_AT = datetime(2026, 3, 15, 9, 0, tzinfo=UTC)
SAMPLE_MARKDOWN = """# Jane Doe

Applied machine learning researcher working on robust engineering systems.

Interested in reproducible workflows and deployment-minded experimentation.

## Focus
- Structural health monitoring
- Sensing pipelines

## Featured Work
1. [Impact report](https://example.com/impact)
2. Lightweight inspection workflow

## Notes
> Shipping simple, reproducible tools beats novelty without validation.

This section includes a [portfolio](https://example.com/portfolio) link and `code`.

## Links
- Profile site: https://example.com
- GitHub: https://github.com/janedoe
- Email: jane@example.com
"""

MEDIA_MARKDOWN = """# Jane Doe

[![Profile Site](https://img.shields.io/badge/Profile_Site-0f766e?style=for-the-badge)](https://example.com)
[![GitHub Stats](https://github-readme-stats.vercel.app/api?username=janedoe)](https://github.com/janedoe)

Applied machine learning researcher.

## GitHub Activity
[![Streak Stats](https://streak-stats.demolab.com?user=janedoe)](https://git.io/streak-stats)
![Contribution Snake](https://raw.githubusercontent.com/janedoe/janedoe/output/github-snake.svg)
"""

MINIMAL_MARKDOWN = """# Jane Doe

Applied machine learning researcher.

Infrastructure-focused machine learning.
"""

HTML_BLOCK_MARKDOWN = """# Jane Doe

Applied machine learning researcher.

## Gallery

<picture>
<source media="(prefers-color-scheme: dark)" srcset="https://example.com/dark.svg" />
<source media="(prefers-color-scheme: light)" srcset="https://example.com/light.svg" />
<img alt="Visual" src="https://example.com/light.svg" width="100%" />
</picture>

## Publications

<details>
<summary><strong>Selected Papers</strong></summary>

- Paper one about structural monitoring.
- Paper two about wind engineering.

</details>
"""


class BuildReadmePageTests(unittest.TestCase):
    def test_parse_profile_extracts_richer_blocks(self) -> None:
        profile = MODULE.parse_profile(SAMPLE_MARKDOWN)

        self.assertEqual(profile.title, "Jane Doe")
        self.assertEqual(len(profile.intro), 2)
        self.assertEqual([section.heading for section in profile.sections], ["Focus", "Featured Work", "Notes", "Links"])
        self.assertEqual(profile.sections[0].blocks[0].kind, "list")
        self.assertEqual(profile.sections[0].blocks[0].items, ["Structural health monitoring", "Sensing pipelines"])
        self.assertEqual(profile.sections[1].blocks[0].kind, "ordered_list")
        self.assertEqual(profile.sections[2].blocks[0].kind, "quote")
        self.assertEqual(profile.sections[2].blocks[1].kind, "paragraph")

    def test_render_site_builds_static_html_with_stronger_metadata(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)

        self.assertIn("Jane Doe | Research Profile", output)
        self.assertIn('content="summary_large_image"', output)
        self.assertIn('property="og:image"', output)
        self.assertIn("og-preview.png", output)
        self.assertIn('<meta property="og:image:type" content="image/png" />', output)
        self.assertNotIn("og-preview.svg", output)
        self.assertIn('"ProfilePage"', output)
        # Without publication or patent sections the hero falls back to profile-level counts.
        self.assertIn("Research Themes", output)
        self.assertNotIn("preview-card", output)
        self.assertIn("Featured Work", output)
        self.assertIn("2026-03-15 09:00 UTC", output)
        self.assertNotIn("marked.min.js", output)
        self.assertNotIn("Loading profile", output)

    def test_render_site_artifacts_include_auxiliary_outputs(self) -> None:
        artifacts = MODULE.render_site_artifacts(SAMPLE_MARKDOWN, generated_at=FIXED_AT)

        # The page is canonical for itself; a canonical pointing at a different page is rejected.
        self.assertEqual(artifacts.canonical_url, MODULE.PAGES_URL)
        self.assertIn("<svg", artifacts.og_image)
        self.assertIn("Jane Doe profile preview", artifacts.og_image)
        self.assertEqual(artifacts.nojekyll, "")
        # The page is served from a project path and names another URL as canonical,
        # so it must not publish a sitemap or robots file of its own.
        self.assertFalse(hasattr(artifacts, "sitemap"))
        self.assertFalse(hasattr(artifacts, "robots"))
        self.assertNotIn('rel="sitemap"', artifacts.html)

    def test_render_site_artifacts_are_deterministic_without_timestamp(self) -> None:
        artifacts = MODULE.render_site_artifacts(SAMPLE_MARKDOWN)

        self.assertNotIn("Profile snapshot", artifacts.html)
        self.assertNotIn("Build stamp", artifacts.html)
        self.assertNotIn("article:modified_time", artifacts.html)
        self.assertNotIn("dateModified", artifacts.html)
        self.assertIn('"ProfilePage"', artifacts.html)

    def test_render_site_hides_empty_section_scaffolding_for_minimal_readme(self) -> None:
        output = MODULE.render_site(MINIMAL_MARKDOWN, generated_at=FIXED_AT)

        self.assertNotIn('<section class="preview-wrap">', output)
        self.assertNotIn('<div class="nav-wrap">', output)
        self.assertNotIn('<section class="content-grid">', output)
        self.assertIn("Jane Doe | Research Profile", output)

    def test_render_site_supports_badges_and_images(self) -> None:
        output = MODULE.render_site(MEDIA_MARKDOWN, generated_at=FIXED_AT)

        self.assertIn("markdown-image-badge", output)
        self.assertIn("markdown-image-stats", output)
        self.assertIn("media-group-stats", output)
        self.assertIn("markdown-image-snake", output)
        self.assertNotIn("img.shields.io", MODULE.summarize_description(MODULE.parse_profile(MEDIA_MARKDOWN), []))

    def test_markdown_tables_render_as_html_tables(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Data

| Degree | Institution | Period |
|--------|------------|--------|
| Ph.D. in AI | SNU | 2023-2027 |
| M.S. | SNU | 2021-2023 |
"""
        profile = MODULE.parse_profile(md)
        data_section = next(s for s in profile.sections if s.heading == "Data")
        table_blocks = [b for b in data_section.blocks if b.kind == "html"]
        self.assertEqual(len(table_blocks), 1)
        self.assertIn('<div class="table-wrap"><table', table_blocks[0].items[0])
        self.assertIn('<th scope="col">Degree</th>', table_blocks[0].items[0])
        self.assertIn('<th scope="row" data-label="Degree">Ph.D. in AI</th>', table_blocks[0].items[0])
        self.assertNotIn("<td scope=", table_blocks[0].items[0])
        self.assertIn('<td data-label="Period"><span class="nowrap">2023-2027</span></td>', table_blocks[0].items[0])
        self.assertIn('class="md-table md-table-stack"', table_blocks[0].items[0])
        self.assertNotIn("|-----", table_blocks[0].items[0])

    def test_html_blocks_pass_through_unchanged(self) -> None:
        profile = MODULE.parse_profile(HTML_BLOCK_MARKDOWN)

        gallery = next(s for s in profile.sections if s.heading == "Gallery")
        self.assertEqual(len(gallery.blocks), 1)
        self.assertEqual(gallery.blocks[0].kind, "html")
        self.assertIn("<picture>", gallery.blocks[0].items[0])
        self.assertIn("</picture>", gallery.blocks[0].items[0])

        pubs = next(s for s in profile.sections if s.heading == "Publications")
        html_blocks = [b for b in pubs.blocks if b.kind == "html"]
        list_blocks = [b for b in pubs.blocks if b.kind == "list"]
        self.assertTrue(any("<details>" in b.items[0] for b in html_blocks))
        self.assertTrue(any("</details>" in b.items[0] for b in html_blocks))
        self.assertEqual(len(list_blocks), 1)

        output = MODULE.render_site(HTML_BLOCK_MARKDOWN, generated_at=FIXED_AT)
        self.assertIn("<picture>", output)
        self.assertIn("<details>", output)
        self.assertNotIn("&lt;picture&gt;", output)

    def test_build_writes_expected_output_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            readme_path = temp_root / "README.md"
            output_path = temp_root / "docs" / "index.html"
            readme_path.write_text(SAMPLE_MARKDOWN, encoding="utf-8")

            html = MODULE.build(
                readme_path=readme_path,
                output_path=output_path,
                generated_at=FIXED_AT,
            )

            self.assertTrue(output_path.exists())
            self.assertEqual(output_path.read_text(encoding="utf-8"), html)
            self.assertIn("Research Profile", html)
            self.assertTrue((output_path.parent / "og-preview.svg").exists())
            self.assertFalse((output_path.parent / "sitemap.xml").exists())
            self.assertFalse((output_path.parent / "robots.txt").exists())
            self.assertTrue((output_path.parent / ".nojekyll").exists())
            self.assertIn('class="panel-title"', (output_path.parent / "og-preview.svg").read_text(encoding="utf-8"))

    def test_table_alignment_preserved(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Data

| Rank | Name |
|:----:|------|
| First | Some paper |
"""
        profile = MODULE.parse_profile(md)
        data_section = next(s for s in profile.sections if s.heading == "Data")
        table_html = data_section.blocks[0].items[0]
        self.assertIn('style="text-align:center"', table_html)
        # A year column is a key on the left edge, whatever alignment the README gives it.
        dated = MODULE.parse_profile(md.replace("First", "2025")).sections[0].blocks[0].items[0]
        self.assertIn('class="md-table md-table-dated"', dated)
        self.assertNotIn("text-align", dated)

    def test_dark_mode_support(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        self.assertIn("prefers-color-scheme:dark", output)
        self.assertIn("data-theme", output)
        self.assertIn("theme-toggle", output)
        self.assertIn("localStorage", output)

    def test_table_css_present(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        self.assertIn(".md-table", output)
        self.assertIn(".table-wrap", output)

    def test_print_styles(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        self.assertIn("@media print", output)

    def test_fonts_are_self_hosted_and_preloaded(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        self.assertNotIn("fonts.googleapis.com", output)
        self.assertNotIn("fonts.gstatic.com", output)
        self.assertIn('<link rel="preload" href="fonts/fraunces-latin.woff2" as="font" type="font/woff2" crossorigin />', output)
        self.assertIn('src:url("fonts/manrope-latin.woff2") format("woff2")', output)
        self.assertIn("font-display:swap", output)

    def test_build_copies_fonts_and_licenses(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "docs" / "index.html"
            readme_path = Path(temp_dir) / "README.md"
            readme_path.write_text(SAMPLE_MARKDOWN, encoding="utf-8")
            MODULE.build(readme_path=readme_path, output_path=output_path, generated_at=FIXED_AT)
            fonts = sorted(path.name for path in (output_path.parent / "fonts").iterdir())
        self.assertEqual(fonts, ["Fraunces-OFL.txt", "Manrope-OFL.txt", "fraunces-latin.woff2", "manrope-latin.woff2"])

    def test_css_is_minified_without_changing_meaning(self) -> None:
        css = """
        /* comment */
        .a > .b, .c :hover {
          width: calc(100% - 32px);
          content: "";
        }
        @media (max-width: 680px) { .d { color: red; } }
        """
        self.assertEqual(
            MODULE.minify_css(css),
            '.a > .b,.c :hover{width:calc(100% - 32px);content:""}@media (max-width:680px){.d{color:red}}',
        )

    def test_headings_carry_no_invented_labels(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        body = output[output.index("<body>"):]
        for invented in ("section-label", "eyebrow", "Academic Researcher", "At a glance", "Section 0", 'class="tag"'):
            self.assertNotIn(invented, body, invented)
        # Research themes are not a sequence, so they are not numbered.
        result = MODULE.render_signal_grid(["Item one", "Item two"])
        self.assertEqual(result, '<ul class="signal-grid" role="list"><li>Item one</li><li>Item two</li></ul>')
        self.assertNotIn("Focus 0", body)

    def test_skip_link_present(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        self.assertIn('class="skip-link"', output)
        # The skip link must land past the hero and navigation, not on <main>,
        # which starts at the top of the page.
        self.assertIn('href="#profile_sections"', output)
        self.assertIn('id="profile_sections" tabindex="-1"', output)
        self.assertLess(output.index('id="profile_sections"'), output.index('class="footer"'))
        self.assertGreater(output.index('id="profile_sections"'), output.index('class="hero"'))

    def test_table_scope_attributes(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Data

| Year | Publication |
|------|-------------|
| 2025 | Some paper |
"""
        profile = MODULE.parse_profile(md)
        data_section = next(s for s in profile.sections if s.heading == "Data")
        table_html = data_section.blocks[0].items[0]
        self.assertIn('scope="col"', table_html)
        self.assertIn('scope="row"', table_html)

    def test_reduced_motion_support(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        self.assertIn("prefers-reduced-motion:reduce", output)

    def test_focus_visible_outline(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        self.assertIn(":focus-visible", output)
        self.assertIn("outline:", output)

    def test_educational_credentials_in_schema(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Background

| Degree | Field | Institution | Period |
|--------|-------|-------------|--------|
| **Ph.D.** | Artificial Intelligence | Seoul National University | 2023-2027 |
| **M.S.** | Structural Engineering | Seoul National University | 2021-2023 |
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        self.assertIn('"EducationalOccupationalCredential"', output)
        self.assertIn('"alumniOf"', output)
        self.assertIn('"CollegeOrUniversity"', output)
        self.assertIn("Seoul National University", output)
        self.assertIn('"Doctorate"', output)
        self.assertIn('"Masters"', output)

    def test_publications_parsed_into_scholarly_articles(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Publications

### Journal Articles

| Year | Publication |
|:----:|-------------|
| 2025 | **J. Doe**, A. Smith. "Deep learning for structural monitoring." *J. Structural Engineering* 151(12). [[DOI](https://doi.org/10.1234/example)] |

### Selected Conference Papers

| Year | Publication |
|:----:|-------------|
| 2024 | **J. Doe**, B. Lee. "Wind pressure clustering." *EACWE 2024*. |
"""
        profile = MODULE.parse_profile(md)
        person_id = "https://example.com/#person"
        pubs = MODULE.extract_publications(profile, person_id)
        self.assertEqual(len(pubs), 2)

        journal = pubs[0]
        self.assertEqual(journal["@type"], "ScholarlyArticle")
        self.assertEqual(journal["name"], "Deep learning for structural monitoring")
        self.assertEqual(journal["datePublished"], "2025")
        self.assertEqual(journal["isPartOf"]["@type"], "PublicationIssue")
        self.assertEqual(journal["isPartOf"]["issueNumber"], "12")
        volume = journal["isPartOf"]["isPartOf"]
        self.assertEqual(volume["@type"], "PublicationVolume")
        self.assertEqual(volume["volumeNumber"], "151")
        self.assertEqual(volume["isPartOf"]["@type"], "Periodical")
        self.assertEqual(volume["isPartOf"]["name"], "J. Structural Engineering")
        self.assertEqual(journal["sameAs"], "https://doi.org/10.1234/example")
        self.assertEqual(journal["identifier"]["value"], "10.1234/example")
        self.assertEqual(journal["identifier"]["propertyID"], "DOI")

        conference = pubs[1]
        self.assertEqual(conference["publication"], {"@type": "PublicationEvent", "name": "EACWE 2024"})
        self.assertNotIn("isPartOf", conference)
        self.assertNotIn("identifier", conference)

    def test_conference_with_location_does_not_set_issue_number(self) -> None:
        md = """# Jane Doe

Researcher.

## Publications

### Selected Conference Papers

| Year | Publication |
|:----:|-------------|
| 2024 | **J. Doe**, A. Smith. "Test paper." *Structures Congress*, Seoul. |
"""
        profile = MODULE.parse_profile(md)
        pubs = MODULE.extract_publications(profile, "https://example.com/#person")
        self.assertEqual(len(pubs), 1)
        event = pubs[0]["publication"]
        self.assertEqual(event["@type"], "PublicationEvent")
        self.assertEqual(event["name"], "Structures Congress")
        self.assertNotIn("issueNumber", event)
        self.assertNotIn("isPartOf", pubs[0])

    def test_publication_authors_link_self_to_person(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Publications

| Year | Publication |
|:----:|-------------|
| 2025 | A. Smith, **J. Doe**, C. Lee. "Test paper." *Test Journal* 1(1). |
"""
        profile = MODULE.parse_profile(md)
        person_id = "https://example.com/#person"
        pubs = MODULE.extract_publications(profile, person_id)
        self.assertEqual(len(pubs), 1)
        authors = pubs[0]["author"]
        self.assertEqual(len(authors), 3)
        self.assertEqual(authors[0]["name"], "A. Smith")
        self.assertEqual(authors[1], {"@id": person_id})
        self.assertEqual(authors[2]["name"], "C. Lee")

    def test_publications_in_rendered_schema(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Publications

| Year | Publication |
|:----:|-------------|
| 2025 | **J. Doe**. "Sample title." *Sample Journal* 1(1). |
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        self.assertIn('"ScholarlyArticle"', output)
        self.assertIn("Sample title", output)
        self.assertIn("Sample Journal", output)

    def test_og_svg_starts_at_column_zero(self) -> None:
        artifacts = MODULE.render_site_artifacts(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        first_line = artifacts.og_image.split("\n", 1)[0]
        self.assertTrue(first_line.startswith("<svg "),
                        f"SVG should start at column 0, got: {first_line!r}")

    def test_research_projects_parsed_into_schema_org_entities(self) -> None:
        md = """# Jane Doe

Researcher.

## Projects

- **Sample Project A** (2021-2025): NRF Korea
- **Single Year Project** (2024): Foundation X
- **Long Running** (2020-2030): Multiple Funders
"""
        profile = MODULE.parse_profile(md)
        person_id = "https://example.com/#person"
        projects = MODULE.extract_research_projects(profile, person_id)
        self.assertEqual(len(projects), 3)

        first = projects[0]
        self.assertEqual(first["@type"], "ResearchProject")
        self.assertEqual(first["name"], "Sample Project A")
        self.assertEqual(first["foundingDate"], "2021")
        self.assertEqual(first["dissolutionDate"], "2025")
        self.assertNotIn("startDate", first)
        self.assertEqual(first["funder"]["name"], "NRF Korea")
        self.assertEqual(first["member"], {"@id": person_id})

        # Single year project should have only startDate
        single = projects[1]
        self.assertEqual(single["foundingDate"], "2024")
        self.assertNotIn("dissolutionDate", single)

    def test_patents_parsed_into_schema_org_entities(self) -> None:
        md = """# Jane Doe

Researcher.

## Patents

![Granted](https://shields.io/badge/KR_10--1234567_B1-Granted_2023-green) **Sample patent name** [[Google Patents](https://patents.google.com/patent/KR101234567B1/en)]

![Granted](https://shields.io/badge/KR_10--7654321_B1-Granted_2022-green) **Another patent** [[Google Patents](https://patents.google.com/patent/KR107654321B1/en)]
"""
        profile = MODULE.parse_profile(md)
        person_id = "https://example.com/#person"
        patents = MODULE.extract_patents(profile, person_id)
        self.assertEqual(len(patents), 2)
        # schema.org has no Patent type; patents are CreativeWork nodes typed through Wikidata.
        self.assertEqual(patents[0]["@type"], "CreativeWork")
        self.assertEqual(patents[0]["additionalType"], "https://www.wikidata.org/wiki/Q253623")
        self.assertEqual(patents[0]["name"], "Sample patent name")
        self.assertEqual(
            patents[0]["identifier"],
            {"@type": "PropertyValue", "propertyID": "patent number", "value": "KR101234567B1"},
        )
        self.assertEqual(patents[0]["datePublished"], "2023")
        self.assertEqual(patents[0]["url"], "https://patents.google.com/patent/KR101234567B1/en")
        self.assertEqual(patents[0]["creator"], {"@id": person_id})
        self.assertEqual(patents[1]["identifier"]["value"], "KR107654321B1")
        self.assertEqual(patents[1]["datePublished"], "2022")

    def test_person_affiliation_set_from_first_credential(self) -> None:
        md = """# Jane Doe

Researcher.

## Background

| Degree | Field | Institution | Period |
|--------|-------|-------------|--------|
| **Ph.D.** | AI | Seoul National University | 2023-2027 |
| **M.S.** | CS | KAIST | 2021-2023 |
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        import json as _json
        match = re.search(r'<script type="application/ld\+json">(.*?)</script>', output, re.DOTALL)
        data = _json.loads(match.group(1))
        person = next(e for e in data["@graph"] if e.get("@type") == "Person" and "alumniOf" in e)
        self.assertIn("affiliation", person)
        self.assertEqual(person["affiliation"]["@type"], "CollegeOrUniversity")
        self.assertEqual(person["affiliation"]["name"], "Seoul National University")

    def test_publication_co_authors_deduplicated_via_id(self) -> None:
        md = """# Jane Doe

Researcher.

## Publications

| Year | Publication |
|------|-------------|
| 2025 | **J. Doe**, A. Smith, B. Lee. "Paper one." *Test Journal* 1(1). |
| 2024 | **J. Doe**, A. Smith. "Paper two." *Test Journal* 2(1). |
| 2023 | **J. Doe**, B. Lee, C. Park. "Paper three." *Test Journal* 3(1). |
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        import json as _json
        match = re.search(r'<script type="application/ld\+json">(.*?)</script>', output, re.DOTALL)
        data = _json.loads(match.group(1))
        people = [e for e in data["@graph"] if e.get("@type") == "Person"]
        # 1 main person + 3 unique co-authors (A. Smith, B. Lee, C. Park)
        self.assertEqual(len(people), 4)
        # Each co-author should appear exactly once with a stable @id
        co_author_names = [p["name"] for p in people if "co-author" not in p["@id"] and p["name"] != "Jane Doe"]
        self.assertIn("A. Smith", co_author_names)
        self.assertIn("B. Lee", co_author_names)
        self.assertIn("C. Park", co_author_names)
        # All publication authors should be @id refs
        articles = [e for e in data["@graph"] if e.get("@type") == "ScholarlyArticle"]
        for article in articles:
            for author in article["author"]:
                self.assertIn("@id", author, f"Author should be @id ref: {author}")
                self.assertNotIn("name", author, f"Author should not have inline name: {author}")

    def test_favicon_generated_and_referenced(self) -> None:
        artifacts = MODULE.render_site_artifacts(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        self.assertIn("<svg", artifacts.favicon)
        self.assertIn(">J<", artifacts.favicon)
        self.assertIn('rel="icon" type="image/svg+xml" href="favicon.svg"', artifacts.html)

    def test_build_writes_favicon_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            readme_path = temp_root / "README.md"
            output_path = temp_root / "docs" / "index.html"
            readme_path.write_text(SAMPLE_MARKDOWN, encoding="utf-8")
            MODULE.build(readme_path=readme_path, output_path=output_path, generated_at=FIXED_AT)
            self.assertTrue((output_path.parent / "favicon.svg").exists())

    def test_profile_first_last_name_meta_tags(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        self.assertIn('property="profile:first_name" content="Jane"', output)
        self.assertIn('property="profile:last_name" content="Doe"', output)
        self.assertIn('"familyName": "Doe"', output)
        self.assertIn('"givenName": "Jane"', output)

    def test_keywords_excludes_section_headings(self) -> None:
        md = """# Jane Doe

Researcher.

## Focus
- Topic alpha
- Topic beta

## Background

| Degree | Field | Institution | Period |
|--------|-------|-------------|--------|
| Ph.D. | AI | SNU | 2023-2027 |

## Code
- [tool](https://example.com): A thing
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        kw_match = re.search(r'<meta name="keywords" content="([^"]+)"', output)
        self.assertIsNotNone(kw_match)
        keywords = [k.strip() for k in kw_match.group(1).split(",")]
        self.assertNotIn("Background", keywords)
        self.assertNotIn("Code", keywords)
        self.assertIn("Jane Doe", keywords)

    def test_knows_about_excludes_section_headings(self) -> None:
        md = """# Jane Doe

Researcher.

## Research
- Topic alpha
- Topic beta

## Background

| Degree | Field | Institution | Period |
|--------|-------|-------------|--------|
| Ph.D. | AI | SNU | 2023-2027 |

## Code
- [tool](https://example.com): A thing
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        self.assertIn('"knowsAbout"', output)
        self.assertNotIn('"Background"', output.split('"knowsAbout"')[1].split(']')[0])
        self.assertNotIn('"Code"', output.split('"knowsAbout"')[1].split(']')[0])

    def test_extract_links_includes_intro_badges(self) -> None:
        md = """# Jane Doe

[![Scholar](https://shields.io/badge/scholar-x?style=for-the-badge)](https://scholar.google.com/x)
[![ORCID](https://shields.io/badge/orcid-x?style=for-the-badge)](https://orcid.org/x)
[![Email](https://shields.io/badge/email-x?style=for-the-badge)](mailto:jane@example.com)

Researcher.
"""
        profile = MODULE.parse_profile(md)
        links = MODULE.extract_links(profile)
        hrefs = [link.href for link in links]
        self.assertIn("https://scholar.google.com/x", hrefs)
        self.assertIn("https://orcid.org/x", hrefs)
        self.assertIn("mailto:jane@example.com", hrefs)

    def test_link_label_renders_markdown_bold(self) -> None:
        md = """# Jane Doe

Researcher.

## Code
- [**myrepo**](https://github.com/x/myrepo): A tool
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        self.assertIn("<strong>myrepo</strong>", output)
        self.assertNotIn(">**myrepo**<", output)
        self.assertNotIn("**myrepo**</a>", output)

    def test_wrap_svg_lines_truncation_indicator(self) -> None:
        long_text = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron"
        lines = MODULE.wrap_svg_lines(long_text, width=20, max_lines=2)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith("..."), f"Last line should end with ...: {lines[-1]!r}")
        self.assertFalse(lines[-1].rstrip(".").endswith(("a", "e", "i", "o", "u")) and len(lines[-1]) < 5,
                         "Should not cut mid-word with single char")

    def test_wrap_svg_lines_drops_dangling_connector(self) -> None:
        text = "monitoring, concrete inspection, and wind engineering testing"
        lines = MODULE.wrap_svg_lines(text, width=42, max_lines=1)
        self.assertEqual(len(lines), 1)
        self.assertNotIn(" and...", lines[0])
        self.assertNotIn(", and", lines[0])

    def test_summarize_description_separates_intro_paragraphs(self) -> None:
        md = """# Jane Doe

**Senior researcher**

ML engineer working on robust systems
"""
        profile = MODULE.parse_profile(md)
        summary = MODULE.summarize_description(profile, [])
        self.assertIn("Senior researcher. ML engineer", summary)
        self.assertNotIn("researcher ML engineer", summary)

    def test_description_keeps_whole_paragraphs(self) -> None:
        readme = MODULE.parse_profile(MODULE.README_PATH.read_text(encoding="utf-8"))
        description = MODULE.summarize_description(readme, [])
        self.assertFalse(description.endswith("..."), description)
        self.assertLessEqual(len(description), MODULE.DESCRIPTION_LIMIT)
        self.assertNotIn(" | ", description)

        long_paragraph = "Building tools for many things: " + "careful sensing and analysis, " * 10 + "and more."
        profile = MODULE.parse_profile(f"# Jane Doe\n\n**Researcher | Lab**\n\n{long_paragraph}\n")
        # The second paragraph does not fit, so only its opening clause is kept.
        self.assertEqual(
            MODULE.summarize_description(profile, []), "Researcher \u00b7 Lab. Building tools for many things."
        )
        no_clause = "careful sensing and analysis, " * 10 + "and more."
        profile = MODULE.parse_profile(f"# Jane Doe\n\n**Researcher | Lab**\n\n{no_clause}\n")
        # Without an opening clause it is left out rather than cut.
        self.assertEqual(MODULE.summarize_description(profile, []), "Researcher \u00b7 Lab.")
        for opening in ("I build tools. My topics: ", "My interests include: ", "See the list (e.g.: "):
            # A clause that is not a sentence of its own is left out too.
            profile = MODULE.parse_profile(f"# Jane Doe\n\n**Researcher | Lab**\n\n{opening}{no_clause}\n")
            self.assertEqual(MODULE.summarize_description(profile, []), "Researcher \u00b7 Lab.", opening)
        profile = MODULE.parse_profile(f"# Jane Doe\n\n{long_paragraph}\n")
        # A first paragraph that is too long keeps its opening clause.
        self.assertEqual(MODULE.summarize_description(profile, []), "Building tools for many things.")

    def test_metric_cards_count_table_publications_and_intro_badges(self) -> None:
        md = """# Test Person

[![Site](https://shields.io/badge/site-x?style=for-the-badge)](https://example.com)
[![Scholar](https://shields.io/badge/scholar-x?style=for-the-badge)](https://scholar.google.com/x)
[![ORCID](https://shields.io/badge/orcid-x?style=for-the-badge)](https://orcid.org/x)

ML researcher.

## Focus
- Theme one
- Theme two

## Publications

| Year | Publication |
|------|-------------|
| 2025 | Paper one |
| 2024 | Paper two |
| 2023 | Paper three |

## Patents

![Granted](https://shields.io/badge/x-y) **Patent A** [[link](https://example.com/a)]

![Granted](https://shields.io/badge/x-y) **Patent B** [[link](https://example.com/b)]
"""
        profile = MODULE.parse_profile(md)
        links = MODULE.extract_links(profile)
        tags = MODULE.extract_tags(profile, limit=5)
        cards = MODULE.build_metric_cards(profile, links, tags)
        by_label = {c.label: c.value for c in cards}
        self.assertEqual(by_label["Selected Outputs"], "5")
        self.assertEqual(by_label["Public Links"], "3")
        self.assertNotEqual(by_label["Selected Outputs"], "1")
        self.assertNotEqual(by_label["Public Links"], "1")

    def test_credential_parsing_handles_empty_degree(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Background

| Degree | Field | Institution | Period |
|--------|-------|-------------|--------|
| **Ph.D.** | AI | Seoul National University | 2023-2027 |
| | Science | KAIST Science Academy | 2013-2016 |
"""
        profile = MODULE.parse_profile(md)
        creds = MODULE.extract_credentials(profile)
        self.assertEqual(len(creds), 2)
        kaist = next(c for c in creds if "KAIST" in c["recognizedBy"]["name"])
        self.assertEqual(kaist["credentialCategory"], "training")
        self.assertNotIn("educationalLevel", kaist)
        snu = next(c for c in creds if "Seoul" in c["recognizedBy"]["name"])
        self.assertEqual(snu["credentialCategory"], "degree")
        self.assertEqual(snu["educationalLevel"], "Doctorate")

    def test_og_image_url_uses_asset_base_not_canonical(self) -> None:
        artifacts = MODULE.render_site_artifacts(
            SAMPLE_MARKDOWN, generated_at=FIXED_AT, asset_base_url="https://example.org/site/"
        )
        self.assertEqual(artifacts.canonical_url, "https://example.org/site/")
        self.assertIn('<link rel="canonical" href="https://example.org/site/" />', artifacts.html)
        self.assertIn('<meta property="og:url" content="https://example.org/site/" />', artifacts.html)
        self.assertRegex(artifacts.og_image_url, r"^https://example\.org/site/og-preview\.png\?v=[0-9a-f]{8}$")
        self.assertIn(f'content="{artifacts.og_image_url}"', artifacts.html)

    def test_signal_grid_drops_separator_after_bold_label(self) -> None:
        rendered = MODULE.render_signal_grid(["**Wind Engineering**: Wind pressure prediction", "Plain item"])
        self.assertIn(
            '<li><span class="signal-name"><strong>Wind Engineering</strong></span> <span>Wind pressure prediction</span></li>',
            rendered,
        )
        self.assertNotIn("</strong>:", rendered)
        self.assertIn("<li>Plain item</li>", rendered)

    def test_summarize_names_folds_overflow_into_count(self) -> None:
        self.assertEqual(MODULE.summarize_names(["SHM", "NDT"]), "SHM, NDT.")
        folded = MODULE.summarize_names(
            ["Structural Health Monitoring", "Concrete NDT", "Wind Engineering", "AI for Building Codes"]
        )
        self.assertEqual(folded, "Structural Health Monitoring +3 more")
        self.assertLessEqual(len(folded), MODULE.METRIC_DETAIL_MAX_CHARS)
        self.assertEqual(
            MODULE.summarize_names(["Profile Site", "Google Scholar", "LinkedIn", "ORCID", "Email"]),
            "Profile Site, Google Scholar +3 more",
        )

    def test_doi_identifier_extracted_from_publisher_url(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Publications

| Year | Publication |
|:----:|-------------|
| 2025 | **J. Doe**, A. Kim. "Paper one." *J. Structural Engineering* 151(12). [[DOI](https://ascelibrary.org/doi/10.1061/JSENDH.STENG-14823)] |
| 2024 | **J. Doe**. "Paper two." *ACI Structural J.* 122(5). [[DOI](https://doi.org/10.14359/51746755)] |
"""
        profile = MODULE.parse_profile(md)
        pubs = MODULE.extract_publications(profile, "https://example.com/#person")
        by_title = {p["headline"]: p for p in pubs}
        publisher = by_title["Paper one"]
        self.assertEqual(publisher["sameAs"], "https://ascelibrary.org/doi/10.1061/JSENDH.STENG-14823")
        self.assertEqual(publisher["identifier"]["value"], "10.1061/JSENDH.STENG-14823")
        self.assertEqual(by_title["Paper two"]["identifier"]["value"], "10.14359/51746755")

    def test_two_column_tables_do_not_stack(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Publications

| Year | Publication |
|:----:|-------------|
| 2025 | Paper. |
"""
        profile = MODULE.parse_profile(md)
        html_block = next(b for s in profile.sections for b in s.blocks if b.kind == "html").items[0]
        self.assertIn('<table class="md-table md-table-dated">', html_block)
        self.assertNotIn("data-label", html_block)

    def test_link_inside_literal_brackets_keeps_brackets_outside(self) -> None:
        rendered = MODULE.render_inline("Paper. [[DOI](https://doi.org/10.1/x)]")
        self.assertIn('[<a href="https://doi.org/10.1/x" target="_blank" rel="noreferrer">DOI</a>]', rendered)

    def test_layout_section_spans_fill_each_row(self) -> None:
        md = """# Jane Doe

Applied researcher.

## News
- **2026**: Item

## Research
- **Area**: Detail

## Publications

| Year | Publication |
|:----:|-------------|
| 2025 | Paper. |

## Patents

A patent line.

## Projects
- Project

## Code
- Repo

## Background

| Degree | Field | Institution | Period |
|--------|-------|-------------|--------|
| Ph.D. | AI | SNU | 2023 |
"""
        profile = MODULE.parse_profile(md)
        spans = MODULE.layout_section_spans(profile.sections)
        widths = [int(span.rsplit("-", 1)[1]) for span in spans]
        self.assertEqual(widths, [6, 6, 12, 12, 6, 6, 12])

    def test_truncate_prefers_whole_words(self) -> None:
        text = "Building practical AI tools for infrastructure and LLM-based retrieval for building codes."
        cut = MODULE.truncate(text, 60)
        self.assertTrue(cut.endswith("..."))
        self.assertLessEqual(len(cut), 60)
        self.assertTrue(text.startswith(cut[:-3]))
        self.assertIn(text[len(cut) - 3], " ,")
        self.assertEqual(MODULE.truncate("Supercalifragilisticexpialidocious word", 12), "Supercali...")
        self.assertEqual(MODULE.truncate("short text", 60), "short text")

    def test_hero_heading_lists_up_to_four_research_themes(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Research
- Alpha
- Beta
- Gamma
- Delta
- Epsilon
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        self.assertIn("Alpha\u00a0· Beta\u00a0· Gamma\u00a0· Delta</h2>", output)
        self.assertNotIn("Epsilon</h2>", output)

    def test_person_same_as_includes_github_profile(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        match = re.search(r'<script type="application/ld\+json">(.*?)</script>', output, re.S)
        graph = json.loads(match.group(1))["@graph"]
        person = next(node for node in graph if node.get("@type") == "Person" and node["@id"].endswith("#person"))
        self.assertIn("https://github.com/concrete-sangminlee", person["sameAs"])
        self.assertEqual(person["sameAs"].count("https://github.com/concrete-sangminlee"), 1)


    def test_centered_title_wrapper_is_balanced_and_footer_moves_to_page_footer(self) -> None:
        md = """<div align="center">

# Jane Doe

**Researcher | Somewhere University**

</div>

Tagline sentence.

## Research
- **Area**: Detail

## Background

Some text.

---

<div align="center">

jane@example.com · [example.org](https://example.org/)

</div>
"""
        profile = MODULE.parse_profile(md)
        self.assertNotIn("</div>", "".join(b.items[0] for b in profile.intro_blocks))
        background = next(s for s in profile.sections if s.heading == "Background")
        self.assertNotIn("jane@example.com", "".join(b.items[0] for b in background.blocks))
        self.assertTrue(profile.footer_blocks)
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        self.assertEqual(output.count("<div"), output.count("</div>"))
        footer = output[output.index('<footer class="footer">'):output.index("</footer>")]
        self.assertIn("mailto:jane@example.com", footer)
        self.assertIn('style="text-align:center"', footer)
        self.assertNotIn('align="center"', output)
        # The bold "Role | Institution" line is the role line under the name, one part each.
        self.assertIn('<p class="hero-role"><span>Researcher</span> <span>Somewhere University</span></p>', output)
        hero = output[output.index('<div class="hero-main">'):output.index('<section class="hero-side"')]
        self.assertEqual(hero.count("Somewhere University"), 1)
        self.assertIn('<div class="hero-intro"><p>Tagline sentence.</p></div>', hero)
        # Elsewhere a spaced pipe becomes a middle dot that cannot start a line.
        self.assertEqual(MODULE.render_inline("A | B \u00b7 C"), "A\u00a0\u00b7 B\u00a0\u00b7 C")

    def test_unsafe_link_schemes_are_not_rendered_as_links(self) -> None:
        rendered = MODULE.render_inline("[click](javascript:alert(1)) and [ok](https://example.com) and [rel](#news)")
        self.assertNotIn("javascript:", rendered)
        self.assertIn("click", rendered)
        self.assertIn('href="https://example.com"', rendered)
        self.assertIn('href="#news"', rendered)
        self.assertNotIn("data:", MODULE.render_inline("[![x](a.svg)](data:text/html;base64,AAAA)"))

    def test_intraword_underscores_are_not_emphasis(self) -> None:
        rendered = MODULE.render_inline("SNU_ArchitectureAndAI and wind_tunnel_data but _real emphasis_")
        self.assertIn("SNU_ArchitectureAndAI", rendered)
        self.assertIn("wind_tunnel_data", rendered)
        self.assertIn("<em>real emphasis</em>", rendered)
        self.assertEqual(MODULE.strip_markdown("SNU_ArchitectureAndAI"), "SNU_ArchitectureAndAI")

    def test_short_heading_keywords_match_whole_words_only(self) -> None:
        self.assertTrue(MODULE.heading_has("ip and patents", ("ip",)))
        self.assertFalse(MODULE.heading_has("fellowships", ("ip",)))
        self.assertTrue(MODULE.heading_has("selected works", ("work",)))
        self.assertTrue(MODULE.heading_has("publications", ("publication",)))
        self.assertFalse(MODULE.heading_has("network", ("work",)))

    def test_research_themes_never_fall_back_to_news_items(self) -> None:
        md = """# Jane Doe

Applied researcher.

## News
- **2026**: Paper accepted

## Interests Overview
- Structural health monitoring
"""
        tags = MODULE.extract_tags(MODULE.parse_profile(md))
        self.assertNotIn("2026: Paper accepted", tags)
        self.assertIn("Structural health monitoring", tags)

    def test_json_ld_cannot_be_closed_by_readme_text(self) -> None:
        md = """# Jane </script><script>alert(1)</script> Doe

Applied researcher.
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        block = output[output.index('<script type="application/ld+json">'):]
        block = block[: block.index("</script>")]
        self.assertNotIn("<script>alert", block)
        data = json.loads(block[len('<script type="application/ld+json">'):])
        self.assertIn("</script>", data["@graph"][0]["name"])

    def test_profile_page_points_at_person_and_credentials_nest_under_person(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Background

| Degree | Institution | Period |
|--------|-------------|--------|
| **Ph.D.**, Artificial Intelligence | Seoul National University | 2023-2027 |
| **High School**, Science | Sample Science Academy | 2013-2016 |
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        match = re.search(r'<script type="application/ld\+json">(.*?)</script>', output, re.S)
        graph = json.loads(match.group(1))["@graph"]
        page = next(n for n in graph if n["@type"] == "ProfilePage")
        person = next(n for n in graph if n["@type"] == "Person" and n["@id"].endswith("#person"))
        self.assertEqual(page["mainEntity"], {"@id": person["@id"]})
        self.assertFalse(any(n["@type"] == "EducationalOccupationalCredential" for n in graph))
        phd, school = person["hasCredential"]
        self.assertEqual(phd["name"], "Ph.D. in Artificial Intelligence")
        self.assertEqual(phd["educationalLevel"], "Doctorate")
        self.assertEqual(school["name"], "High School, Science")
        self.assertEqual(school["credentialCategory"], "diploma")
        self.assertEqual(school["recognizedBy"]["@type"], "HighSchool")
        self.assertIn({"@type": "HighSchool", "name": "Sample Science Academy"}, person["alumniOf"])
        self.assertEqual(person["affiliation"]["name"], "Seoul National University")


    def test_subheadings_are_h3_and_name_the_table_after_them(self) -> None:
        md = """# Jane Doe

Applied researcher.

## Publications

### Journal Articles

| Year | Publication |
|:----:|-------------|
| 2025 | **J. Doe**. "A paper." *J. X* 1(1). [[DOI](https://doi.org/10.1234/a)] |

## Background

| Degree | Institution | Period |
|--------|-------------|--------|
| **Ph.D.**, AI | Somewhere University | 2023-2027 |
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        self.assertIn('<h3 class="subheading" id="publications-journal-articles">Journal Articles</h3>', output)
        self.assertIn('<table aria-labelledby="publications-journal-articles" class="md-table md-table-dated">', output)
        self.assertIn('<h2 class="section-title" id="background-title">Background</h2>', output)
        self.assertIn('<table aria-labelledby="background-title" class="md-table md-table-stack">', output)
        self.assertNotIn('<p class="subheading">', output)

    def test_generic_link_names_get_their_item(self) -> None:
        row = '**J. Doe**. "A paper on things." *J. X* 1(1). [[DOI](https://doi.org/10.1234/a)]'
        rendered = MODULE.add_link_context(MODULE.render_inline(row), row)
        self.assertIn('aria-label="DOI: A paper on things"', rendered)
        patent = "![KR 1](https://img.shields.io/badge/KR_1-Granted_2023-0f766e) **A patent name** [[Google Patents](https://patents.google.com/patent/KR1/en)]"
        rendered = MODULE.add_link_context(MODULE.render_inline(patent), patent)
        self.assertIn('aria-label="Google Patents: A patent name"', rendered)
        plain = "See [the site](https://example.org)."
        self.assertNotIn("aria-label", MODULE.add_link_context(MODULE.render_inline(plain), plain))

    def test_footer_is_outside_main_and_toggle_exposes_state(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        self.assertLess(output.index("</main>"), output.index('<footer class="footer">'))
        self.assertIn('aria-pressed="false"', output)
        self.assertEqual(output.count('class="theme-toggle-sun" aria-hidden="true"'), 1)
        self.assertIn("setAttribute('aria-pressed'", output)

    def test_hero_drops_badges_that_repeat_the_buttons(self) -> None:
        md = """# Jane Doe

[![Profile Site](https://img.shields.io/badge/Site-blue?style=for-the-badge)](https://example.org/) [![Scholar](https://img.shields.io/badge/Scholar-blue?style=for-the-badge)](https://scholar.example.org/)

Applied researcher.

## Patents

![KR 1, granted 2023](https://img.shields.io/badge/KR_1-Granted_2023-0f766e?style=flat-square) **A patent** [[Google Patents](https://patents.google.com/patent/KR1/en)]
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        hero = output[output.index('<div class="hero-main">'):output.index('<section class="hero-side"')]
        self.assertNotIn("<img", hero)
        self.assertIn('class="button button-primary" href="https://example.org/"', hero)
        # A logo-less shields.io badge becomes local HTML, so the page makes no image request.
        self.assertIn('<span class="badge-chip" role="img" aria-label="KR 1, granted 2023">', output)
        self.assertIn('<span class="badge-chip-label">KR 1</span>', output)
        # The chip takes its colours from the theme, not from the badge.
        self.assertIn('<span class="badge-chip-message">Granted 2023</span>', output)
        self.assertNotIn("background-color:#0f766e", output)
        self.assertNotIn("img.shields.io/badge/KR_1", output)
        # Badges with a logo stay images, with their height reserved.
        self.assertIn('height="28"', MODULE.render_image("https://img.shields.io/badge/A-0f766e?style=for-the-badge&logo=x", "A"))
        self.assertNotIn("height=", MODULE.render_image("https://example.org/photo.png", "Photo"))

    def test_badge_spec_decoding(self) -> None:
        self.assertEqual(MODULE.split_badge_spec("KR_10--2611457_B1-Granted_2023-0f766e"), ["KR 10-2611457 B1", "Granted 2023", "0f766e"])
        self.assertEqual(MODULE.split_badge_spec("snake__case-ok-blue"), ["snake_case", "ok", "blue"])
        self.assertIn(
            '<span class="badge-chip-label">build</span><span class="badge-chip-message">passing</span>',
            MODULE.badge_chip("https://img.shields.io/badge/build-passing-blue", "Build"),
        )
        self.assertIsNone(MODULE.badge_chip("https://img.shields.io/badge/a-b-notacolor", "x"))
        self.assertIsNone(MODULE.badge_chip("https://example.org/badge/a-b-blue", "x"))


    def test_long_identifiers_wrap_at_word_joins(self) -> None:
        rendered = MODULE.render_stack_grid(
            ["[**WindTimeHistoryReconstruction**](https://example.org/w): tool", "[**SNU_ArchitectureAndAI**](https://example.org/s): course"]
        )
        self.assertIn("Wind<wbr>Time<wbr>History<wbr>Reconstruction", rendered)
        self.assertIn("SNU_<wbr>Architecture<wbr>And<wbr>AI", rendered)
        self.assertIn('href="https://example.org/w"', rendered)
        self.assertIn("<strong>", rendered)
        self.assertEqual(MODULE.soft_wrap_long_words("<li>short words only</li>"), "<li>short words only</li>")

    def test_truncation_never_ends_with_four_dots(self) -> None:
        cut = MODULE.truncate('Testing of concrete structures." J. Nondestructive Evaluation 44(4).', 40)
        self.assertTrue(cut.endswith("..."))
        self.assertNotIn("....", cut)

    def test_name_in_parentheses_is_an_alternate_name(self) -> None:
        md = "# Jane Doe (\uc81c\uc778)\n\nResearcher.\n"
        profile = MODULE.parse_profile(md)
        self.assertEqual(profile.title, "Jane Doe")
        self.assertEqual(profile.alternate_name, "\uc81c\uc778")
        artifacts = MODULE.render_site_artifacts(md, generated_at=FIXED_AT)
        self.assertIn('<h1 class="hero-title">Jane Doe <span class="hero-alt-name" lang="ko">\uc81c\uc778</span></h1>', artifacts.html)
        self.assertIn("<title>Jane Doe | Research Profile</title>", artifacts.html)
        data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', artifacts.html, re.S).group(1))
        person = next(node for node in data["@graph"] if node.get("@type") == "Person" and node.get("name") == "Jane Doe")
        self.assertEqual(person["alternateName"], ["\uc81c\uc778"])
        self.assertEqual(person["familyName"], "Doe")
        plain = MODULE.parse_profile("# Jane Doe\n\nResearcher.\n")
        self.assertEqual(plain.alternate_name, "")

    def test_advisor_is_one_person_across_name_forms(self) -> None:
        artifacts = MODULE.render_site_artifacts(MODULE.README_PATH.read_text(encoding="utf-8"), generated_at=FIXED_AT)
        data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', artifacts.html, re.S).group(1))
        kangs = [node for node in data["@graph"] if node.get("@type") == "Person" and "Kang" in node.get("name", "")]
        self.assertEqual(len(kangs), 1, kangs)
        self.assertEqual(kangs[0]["name"], "T. H.-K. Kang")
        self.assertEqual(kangs[0]["alternateName"], ["T. Kang"])
        papers = [node for node in data["@graph"] if node.get("@type") == "ScholarlyArticle"]
        with_kang = [paper for paper in papers if {"@id": kangs[0]["@id"]} in paper["author"]]
        self.assertEqual(len(with_kang), len(papers))

    def test_theme_toggle_sits_in_the_hero_not_over_content(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        hero_main = output[output.index('<div class="hero-main">'):output.index('<div class="hero-copy">')]
        self.assertIn('id="theme_toggle"', hero_main)
        rule = output[output.index(".theme-toggle{"):]
        rule = rule[: rule.index("}")]
        self.assertIn("position:absolute", rule)
        self.assertNotIn("position:fixed", rule)

    def test_hero_counts_the_listed_outputs(self) -> None:
        md = """# Jane Doe

Researcher.

## News
- **2026**: [Paper A](https://doi.org/10.1/a) published at *Venue*.
- **2025**: Older news.

## Publications

### Journal Articles

| Year | Publication |
|:----:|-------------|
| 2025 | **J. Doe**. "Paper B." *J. One* 1(1). |
| 2023 | **J. Doe**. "Paper C." *J. Two* 2(2). |

### Selected Conference Papers

| Year | Publication |
|:----:|-------------|
| 2026 | **J. Doe**. "Paper A." *Venue*. |

[Full list](https://scholar.google.com)

## Patents

![KR 1, granted 2023](https://img.shields.io/badge/KR_1-Granted_2023-0f766e) **Patent one** [[Link](https://example.com/1)]

![KR 2, granted 2021](https://img.shields.io/badge/KR_2-Granted_2021-0f766e) **Patent two** [[Link](https://example.com/2)]
"""
        profile = MODULE.parse_profile(md)
        cards = [(card.value, card.label, card.detail) for card in MODULE.build_output_metrics(profile)]
        self.assertEqual(cards, [
            ("2", "Journal Articles", "2023-2025"),
            ("1", "Conference Papers", "Selected, 2026"),
            ("2", "Patents", "Granted 2021-2023"),
        ])
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        side = output[output.index('<section class="hero-side"'):output.index("</section>", output.index('<section class="hero-side"'))]
        self.assertIn('<h2 id="outputs_title">Research outputs</h2>', side)
        # Each row says what the count is a count of, and links to the list it counts.
        self.assertIn(
            '<li><a class="output-row" href="#publications-journal-articles"><span class="output-name">Journal Articles</span> '
            '<span class="output-meta">2 listed, 2023-2025</span></a></li>',
            side,
        )
        self.assertIn('href="#publications-selected-conference-papers"', side)
        self.assertIn('<span class="output-meta">1 selected, 2026</span>', side)
        self.assertIn('<a class="output-row" href="#patents">', side)
        self.assertIn('<span class="output-meta">2 granted, 2021-2023</span>', side)
        for target in re.findall(r'class="output-row" href="#([^"]+)"', side):
            self.assertIn(f'id="{target}"', output)
        self.assertIn('<span class="hero-latest-label">Latest</span> <strong>2026</strong>: <a href="https://doi.org/10.1/a"', side)
        # Sections are not repeated as truncated preview cards above themselves.
        self.assertNotIn("preview-card", output)
        self.assertNotIn("...", side)

    @staticmethod
    def person_node(markdown: str) -> dict:
        output = MODULE.render_site(markdown, generated_at=FIXED_AT)
        match = re.search(r'<script type="application/ld\+json">(.*?)</script>', output, re.S)
        return next(n for n in json.loads(match.group(1))["@graph"] if n["@id"].endswith("#person"))

    def test_link_targets_may_contain_parentheses(self) -> None:
        url = "https://doi.org/10.1061/(ASCE)ST.1943-541X.0002345"
        self.assertIn(f'<a href="{url}"', MODULE.render_inline(f"[DOI]({url})"))
        self.assertEqual(MODULE.strip_markdown(f"See [DOI]({url})."), "See DOI.")
        self.assertIn(f'href="{url}"', MODULE.render_inline(f"[![Badge](https://img.shields.io/badge/a-b-red)]({url})"))
        md = f"""# Jane Doe

Researcher.

## Publications

| Year | Publication |
|:----:|-------------|
| 2020 | **J. Doe**. "Paper title." *J. Structural Engineering* 146(1). [[DOI]({url})] |
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        self.assertIn(f'<a href="{url}"', output)
        self.assertNotIn("ST.1943-541X.0002345)", output)
        self.assertIn('"value":"10.1061/(ASCE)ST.1943-541X.0002345"', output.replace('": "', '":"'))

    def test_section_layouts_never_drop_content(self) -> None:
        table = "| Role | Place |\n|---|---|\n| **Engineer** | Sample Lab |\n"
        for heading, body, expected in (
            ("Experience", table, "Sample Lab"),
            ("Selected Publications", "- One item\n\n" + table, "Sample Lab"),
            ("Work Experience", "Two years in practice.", "Two years in practice."),
            ("Contact", "Write to the department office.", "Write to the department office."),
            ("Contact", "- [Site](https://example.com)\n- Room 101, Building 35", "Room 101, Building 35"),
            ("Contact", table, "Sample Lab"),
        ):
            with self.subTest(heading=heading, body=body):
                output = MODULE.render_site(f"# Jane Doe\n\nIntro.\n\n## {heading}\n\n{body}\n", generated_at=FIXED_AT)
                section = output[output.index('id="profile_sections"'):]
                self.assertIn(expected, section)
        output = MODULE.render_site("# Jane Doe\n\nIntro.\n\n## Contact\n\n- [Site](https://example.com)\n", generated_at=FIXED_AT)
        self.assertIn('class="link-card"', output)
        output = MODULE.render_site("# Jane Doe\n\nIntro.\n\n## Experience\n\n- First role\n", generated_at=FIXED_AT)
        self.assertIn('class="timeline-item"', output)

    def test_wrapped_list_items_stay_whole(self) -> None:
        blocks = MODULE.parse_blocks(["- First item", "  continues here", "- Second", "", "Paragraph", "1. One", "   more"])
        self.assertEqual(
            [(block.kind, block.items) for block in blocks],
            [
                ("list", ["First item continues here", "Second"]),
                ("paragraph", ["Paragraph"]),
                ("ordered_list", ["One more"]),
            ],
        )

    def test_links_inside_emphasis_are_links(self) -> None:
        self.assertIn('<strong><a href="https://example.com"', MODULE.render_inline("**[Name](https://example.com)**"))
        self.assertIn('<em><a href="https://example.com"', MODULE.render_inline("*[Name](https://example.com)*"))

    def test_year_ranges_do_not_wrap_and_urls_are_untouched(self) -> None:
        self.assertEqual(MODULE.render_inline("(2021-2027)"), '(<span class="nowrap">2021-2027</span>)')
        url = "https://example.com/2021-2027/report"
        for text in (f"[Report]({url})", url):
            self.assertIn(f'href="{url}"', MODULE.render_inline(text))
            self.assertNotIn("nowrap", MODULE.render_inline(text))
        self.assertNotIn("nowrap", MODULE.render_inline("KR 10-2611457"))

    def test_degree_in_progress_is_affiliation_not_credential(self) -> None:
        person = self.person_node("""# Jane Doe

Researcher.

## Background

| Degree | Institution | Period |
|--------|-------------|--------|
| **Ph.D.**, AI | New University | 2023-2027 (expected) |
| **M.S.**, CS | Old University | 2021-2023 |
""")
        self.assertEqual(person["affiliation"]["name"], "New University")
        self.assertEqual([c["name"] for c in person["hasCredential"]], ["M.S. in CS"])
        self.assertEqual([a["name"] for a in person["alumniOf"]], ["Old University"])
        self.assertNotIn(MODULE.IN_PROGRESS_KEY, json.dumps(person))
        # The share card is not a picture of the person.
        self.assertNotIn("image", person)

    def test_web_fonts_have_metric_matched_fallbacks(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        for family in ("Manrope", "Fraunces"):
            self.assertIn(f'@font-face{{font-family:"{family} Fallback";', output)
            stacks = output.count(f'"{family}",')
            self.assertGreater(stacks, 0)
            self.assertEqual(output.count(f'"{family}","{family} Fallback",'), stacks)

    def test_print_and_no_script_and_theme_changes(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        printed = output[output.index("@media print"):output.index("</style>")]
        self.assertIn(':root[data-theme="dark"],:root:not([data-theme="light"]){color-scheme:light;', printed)
        self.assertIn("<noscript><style>.theme-toggle{display:none}</style></noscript>", output)
        self.assertIn("m.addEventListener('change',sync)", output)

    def test_card_grids_let_a_last_odd_card_fill_its_row(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        for selector in (".stack-grid{", ".signal-grid{"):
            rule = output[output.index(selector):]
            rule = rule[: rule.index("}")]
            self.assertIn("flex-wrap:wrap", rule, selector)


    def test_person_gets_job_title_and_awards_from_the_readme(self) -> None:
        md = """# Jane Doe

**Research Scientist | Somewhere University**

Applied researcher.

## Background

| Degree | Institution | Period |
|--------|-------------|--------|
| **Ph.D.**, AI | Somewhere University | 2020-2024 |

- **Best Paper Award** (2024) · Teaching Award (2022, 2023)
- Not an award line without years

Member of a society.
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        match = re.search(r'<script type="application/ld\+json">(.*?)</script>', output, re.S)
        graph = json.loads(match.group(1))["@graph"]
        person = next(n for n in graph if n["@type"] == "Person" and n["@id"].endswith("#person"))
        self.assertEqual(person["jobTitle"], "Research Scientist")
        self.assertEqual(person["award"], ["Best Paper Award (2024)", "Teaching Award (2022, 2023)"])

    def test_no_job_title_or_awards_without_matching_lines(self) -> None:
        profile = MODULE.parse_profile(SAMPLE_MARKDOWN)
        self.assertIsNone(MODULE.extract_job_title(profile))
        self.assertEqual(MODULE.extract_awards(profile), [])


    def test_person_keeps_the_homepage_identity(self) -> None:
        artifacts = MODULE.render_site_artifacts(SAMPLE_MARKDOWN, generated_at=FIXED_AT, asset_base_url="https://example.org/site/")
        match = re.search(r'<script type="application/ld\+json">(.*?)</script>', artifacts.html, re.S)
        graph = json.loads(match.group(1))["@graph"]
        page = next(n for n in graph if n["@type"] == "ProfilePage")
        person = next(n for n in graph if n["@type"] == "Person" and n["@id"].endswith("#person"))
        self.assertEqual(page["url"], "https://example.org/site/")
        self.assertEqual(person["@id"], "https://example.com#person")
        self.assertEqual(person["url"], "https://example.com")
        self.assertEqual(page["mainEntity"], {"@id": person["@id"]})
        self.assertNotIn("https://example.com", person.get("sameAs", []))

    def test_at_a_glance_is_a_labelled_region_not_an_aside(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        self.assertNotIn("<aside", output)
        self.assertIn('<section class="hero-side" aria-labelledby="outputs_title">', output)
        self.assertIn('<h2 id="outputs_title">', output)

    def test_csp_allows_exactly_the_page_scripts(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        match = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)" />', output)
        self.assertIsNotNone(match)
        policy = match.group(1)
        self.assertLess(output.index("Content-Security-Policy"), output.index("<script"))
        scripts = re.findall(r"<script>(.*?)</script>", output, re.S)
        self.assertEqual(len(scripts), 3)
        for script in scripts:
            digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
            self.assertIn(f"'sha256-{digest}'", policy)
        # connect-src 'self': Lighthouse reads /robots.txt with a fetch from inside the page.
        for directive in ("default-src 'self'", "object-src 'none'", "base-uri 'none'", "font-src 'self'", "connect-src 'self'"):
            self.assertIn(directive, policy)
        self.assertNotIn("unsafe-eval", policy)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", policy)

    def test_dated_lists_put_the_year_in_a_key_column(self) -> None:
        dated = MODULE.render_stack_grid(["**2026**: [Paper](https://example.com), published.", "**2025**: An award."])
        self.assertIn(
            '<li class="entry"><span class="entry-key">2026</span> <span class="entry-body"><a href="https://example.com"',
            dated,
        )
        self.assertIn('<span class="entry-key">2025</span> <span class="entry-body">An award.</span>', dated)
        self.assertNotIn(":", dated.split('class="entry-body">')[2][:3])
        # One undated item keeps the whole list plain, so the rows stay aligned.
        mixed = MODULE.render_stack_grid(["**2026**: Dated.", "**Name** (2024): Funder"])
        self.assertNotIn("entry", mixed)
        self.assertIn("<strong>2026</strong>: Dated.</li>", mixed)

    def test_dated_tables_mark_the_quoted_title(self) -> None:
        md = """# Jane Doe

Researcher.

## Publications

| Year | Publication |
|:----:|-------------|
| 2025 | **J. Doe**. "A paper on [things](https://example.com)." *J. X* 1(1). [[DOI](https://doi.org/10.1234/a)] |
| 2024 | **J. Doe**. No quoted title here. |

## Background

| Degree | Institution | Period |
|--------|-------------|--------|
| **Ph.D.**, AI | Somewhere University | 2023-2027 |
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        self.assertIn(
            '<strong>J. Doe</strong>. <span class="cite-title">&quot;A paper on <a href="https://example.com"',
            output,
        )
        self.assertIn('.&quot;</span> <em>J. X</em> 1(1). [<a href="https://doi.org/10.1234/a"', output)
        self.assertIn('aria-label="DOI: A paper on things"', output)
        self.assertIn("<td><strong>J. Doe</strong>. No quoted title here.</td>", output)
        # Only year-first tables are dated lists; the degree table keeps its header and is not marked.
        background = output[output.index('id="background"'):]
        self.assertIn('class="md-table md-table-stack"', background)
        self.assertNotIn("cite-title", background)
        # A quote that sits inside a link is left alone rather than split.
        inside = 'See [the "long title" paper](https://example.com) for more.'
        self.assertEqual(MODULE.render_cited(inside), MODULE.render_inline(inside))

    def test_badge_rows_and_lone_links_are_marked(self) -> None:
        md = """# Jane Doe

Researcher.

## Patents

[![KR 1, granted 2023](https://img.shields.io/badge/KR_1-Granted_2023-0f766e)](https://example.com/1) **Patent one** [[Link](https://example.com/1)]

![KR 2](https://img.shields.io/badge/KR_2-Granted_2021-0f766e) **Patent two**

An ordinary sentence with a [link](https://example.com).

[Full list](https://scholar.google.com)
"""
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        self.assertEqual(output.count('<p class="badge-row">'), 2)
        self.assertIn('<p class="badge-row"><a class="image-link image-link-badge" href="https://example.com/1"', output)
        self.assertIn('<p class="badge-row"><span class="badge-chip"', output)
        self.assertIn('<p class="more-link"><a href="https://scholar.google.com"', output)
        self.assertIn('<p>An ordinary sentence with a <a href="https://example.com"', output)

    THEMED = """# Jane Doe

Researcher.

## Research

- **Structural Monitoring**: Anomaly detection with deep one-class models
- **Wind Engineering**: Pressure prediction
- **Building Codes**: Retrieval for wind load design codes

## Publications

### Selected Journal Articles

| Year | Publication |
|:----:|-------------|
| 2025 | **J. Doe**. "Clustering wind pressure taps." *J. Wind* 1(2). [[DOI](https://doi.org/10.1/a)] |
| 2024 | **J. Doe**. "Retrieval for design codes." *CONF 2024*. |

## Patents

[![KR 1](https://img.shields.io/badge/KR_1-Granted_2023-0f766e)](https://example.com/1) **Wind load estimation** [[Link](https://example.com/1)]

## Code

- [**WindTool**](https://example.com/w): "Quoted" helper
- [**other**](https://example.com/o): Unrelated
"""

    def test_research_areas_link_to_their_work(self) -> None:
        profile = MODULE.parse_profile(self.THEMED)
        research = profile.sections[0]
        themes = {theme.name: [(w.title, w.note) for w in theme.work] for theme in MODULE.build_themes(profile, research)}
        self.assertEqual(themes["Structural Monitoring"], [])
        self.assertEqual(themes["Building Codes"], [("Retrieval for design codes", "Journal Article, 2024")])
        # "wind load" is in the codes area's text too, but wind is another area's name.
        self.assertNotIn("Wind load estimation", [title for title, _ in themes["Building Codes"]])
        output = MODULE.render_site(self.THEMED, generated_at=FIXED_AT)
        self.assertEqual(output.count('role="tab"'), 3)
        self.assertEqual(output.count('aria-selected="true">'), 1)
        ids = re.findall(r'\bid="([^"]+)"', output)
        self.assertEqual(len(ids), len(set(ids)))
        for target in re.findall(r'(?:href="#|aria-controls=")([^"]+)"', output):
            self.assertIn(target, ids)
        self.assertNotIn('id="work_other"', output)

    def test_wind_area_collects_every_kind_of_work(self) -> None:
        text = self.THEMED.replace("Pressure prediction", "Wind pressure and wind load prediction")
        profile = MODULE.parse_profile(text)
        wind = MODULE.build_themes(profile, profile.sections[0])[1]
        self.assertEqual(
            [(w.title, w.note) for w in wind.work],
            [("Clustering wind pressure taps", "Journal Article, 2025"), ("Wind load estimation", "Patent, granted 2023"), ("WindTool", "Code")],
        )

    def test_research_without_related_work_stays_a_plain_grid(self) -> None:
        output = MODULE.render_site(self.THEMED[: self.THEMED.index("## Publications")], generated_at=FIXED_AT)
        self.assertIn('<ul class="signal-grid" role="list">', output)
        self.assertNotIn('role="tab"', output)

    def test_citations_can_be_copied(self) -> None:
        output = MODULE.render_site(self.THEMED, generated_at=FIXED_AT)
        self.assertIn(
            'data-copy="J. Doe. &quot;Clustering wind pressure taps.&quot; J. Wind 1(2), 2025. https://doi.org/10.1/a"', output
        )
        # A venue that names the year does not get it twice.
        self.assertIn('data-copy="J. Doe. &quot;Retrieval for design codes.&quot; CONF 2024."', output)
        self.assertIn('aria-label="Copy citation: Clustering wind pressure taps"', output)

    def test_everything_shows_without_javascript_and_on_paper(self) -> None:
        output = MODULE.render_site(self.THEMED, generated_at=FIXED_AT)
        css = output[output.index("<style>"):output.index("</style>")]
        # Closed areas are hidden only by script and only on screen, so paper shows them all.
        self.assertEqual(css.count(".theme-panel:not(.is-open)"), 1)
        self.assertIn("@media screen{.js .theme-panel:not(.is-open){display:none}}", css)
        self.assertIn("html:not(.js) .theme-tabs,html:not(.js) .copy", css)

    def test_area_markup_for_keyboard_and_screen_readers(self) -> None:
        output = MODULE.render_site(self.THEMED, generated_at=FIXED_AT)
        self.assertEqual(output.count('class="theme-panel is-open"'), 1)
        self.assertEqual(output.count('aria-selected="false" tabindex="-1"'), 2)
        self.assertEqual(output.count('<h3 class="theme-name">'), 3)
        self.assertIn("<p>Retrieval for wind load design codes</p>", output)
        self.assertIn('id="page_status" role="status"', output)

    def test_published_titles_land_in_the_right_area(self) -> None:
        def areas(title: str) -> list[str]:
            row = f'| 2026 | **J. Doe**. "{title}." *J. Test* 1(1). |\n'
            text = """# Jane Doe

## Research

- **Concrete NDT**: Nondestructive testing (NDT) by automated impact-echo, and crack image classification
- **Structural Health Monitoring**: Finding damage in a building with deep support vector data description (SVDD)
- **Wind Engineering**: Estimating wind loads and pressures from fewer pressure taps in wind tunnel tests
- **AI for Building Codes**: Retrieval that finds the right clause in building and wind load design codes

## Publications

| Year | Publication |
|:----:|-------------|
""" + row + """| 2025 | **J. Doe**. "Impact-echo testing of concrete." *J. Test* 1(1). |
| 2025 | **J. Doe**. "Retrieval for design codes." *J. Test* 1(1). |
"""
            profile = MODULE.parse_profile(text)
            return [t.name for t in MODULE.build_themes(profile, profile.sections[0]) if title in [w.title for w in t.work]]

        # A field's own words, such as "building", do not decide on their own.
        self.assertEqual(areas("Modified impact-echo testing of concrete in nuclear containment buildings"), ["Concrete NDT"])
        self.assertEqual(areas("Wind tunnel testing of tall buildings"), ["Wind Engineering"])
        self.assertEqual(areas("Predicting expected wind speed from satellite images"), ["Wind Engineering"])
        self.assertEqual(areas("Health monitoring of tall buildings"), ["Structural Health Monitoring"])
        self.assertEqual(areas("An analysis of building structures"), [])

    def test_items_keep_their_ids_wherever_they_are_listed(self) -> None:
        listed = "- [**WindTool**](https://example.com/w)"
        for before, after in ((listed, "Open source tools:\n\n" + listed), (listed, "### Tools\n\n" + listed)):
            text = self.THEMED.replace("Pressure prediction", "Wind tool and pressure prediction").replace(before, after)
            output = MODULE.render_site(text, generated_at=FIXED_AT)
            self.assertIn('href="#work_windtool"', output)
            self.assertEqual(output.count('id="work_windtool"'), 1)

    def test_headings_cannot_take_the_pages_own_ids(self) -> None:
        names = ("Work Experience", "Work", "Status", "Page status", "Theme toggle", "Outputs", "Profile sections", "Main content")
        output = MODULE.render_site("# Jane Doe\n\n" + "".join(f"## {name}\n\nText.\n\n" for name in names), generated_at=FIXED_AT)
        ids = re.findall(r'\bid="([^"]+)"', output)
        self.assertEqual(len(ids), len(set(ids)))
        for target in re.findall(r'(?:href="#|aria-labelledby=")([^"]+)"', output):
            self.assertIn(target, ids)

    def test_policy_does_not_allow_a_script_from_the_readme(self) -> None:
        clean = MODULE.render_site(self.THEMED, generated_at=FIXED_AT)
        output = MODULE.render_site(self.THEMED + "\n## Notes\n\n<script>document.title = 1</script>\n", generated_at=FIXED_AT)
        policy = re.compile(r"script-src ([^;]*)")
        self.assertIn("<script>document.title = 1</script>", output)
        self.assertEqual(policy.search(output).group(1), policy.search(clean).group(1))

    def test_every_header_badge_is_a_button(self) -> None:
        for count in (5, 6, 7):
            badges = "\n".join(f"[![Link {n}](https://img.shields.io/badge/Link_{n}-000)](https://example.com/{n})" for n in range(count))
            output = MODULE.render_site(f"# Jane Doe\n\n{badges}\n\nText.\n", generated_at=FIXED_AT)
            self.assertEqual(output.count('<a class="button '), count)
            self.assertNotIn("<img", output)

    def test_page_drops_the_readmes_link_to_itself(self) -> None:
        link = f"[Read this profile as a web page]({MODULE.PAGES_URL})"
        plain = "# Jane Doe\n\nBuilding careful tools.\n"
        self.assertEqual(MODULE.render_site(f"{plain}\n{link}\n"), MODULE.render_site(plain))

    def test_references_with_pages_and_more_links(self) -> None:
        row = '**J. Doe**. "A title." *Journal of Tests* 44(4), 97-106. [[DOI](https://doi.org/10.1/a)] [[PDF](https://example.com/a.pdf)]'
        self.assertEqual(MODULE.citation_text("2025", row), 'J. Doe. "A title." Journal of Tests 44(4), 97-106, 2025. https://doi.org/10.1/a')
        profile = MODULE.parse_profile(f"# Jane Doe\n\n## Publications\n\n| Year | Publication |\n|---|---|\n| 2025 | {row} |\n")
        article = MODULE.extract_publications(profile, "#me")[0]
        self.assertEqual(article["pagination"], "97-106")
        self.assertEqual(article["isPartOf"]["issueNumber"], "4")
        self.assertEqual(article["isPartOf"]["isPartOf"]["volumeNumber"], "44")

    def test_patents_name_their_co_inventors(self) -> None:
        text = self.THEMED.replace("**Wind load estimation**", "**Wind load estimation** (with T. Kang)")
        output = MODULE.render_site(text, generated_at=FIXED_AT)
        graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', output, re.S).group(1))["@graph"]
        patent = next(node for node in graph if node.get("additionalType"))
        names = {node["@id"]: node["name"] for node in graph if node.get("@type") == "Person"}
        self.assertEqual([names[person["@id"]] for person in patent["creator"]], ["Jane Doe", "T. H.-K. Kang"])
        self.assertIn('href="#work_wind-load-estimation"', output)

    def test_quotes_are_curly_on_the_page_only(self) -> None:
        output = MODULE.render_site(self.THEMED, generated_at=FIXED_AT)
        self.assertIn("\u201cClustering wind pressure taps.\u201d", output)
        self.assertIn('data-copy="J. Doe. &quot;Clustering', output)
        self.assertEqual(MODULE.escape_text('a 5" bar and a 6" bar'), "a 5&quot; bar and a 6&quot; bar")

    def test_two_list_cards_split_by_length(self) -> None:
        def section(heading: str, count: int, kind: str = "list") -> object:
            return MODULE.Section(heading=heading, anchor=heading.lower(), blocks=[MODULE.Block(kind=kind, items=["x"] * count)])

        spans = MODULE.layout_section_spans([section("News", 3), section("Research", 4), section("Projects", 5), section("Code", 2)])
        self.assertEqual(spans, ["section-span-5", "section-span-7", "section-span-7", "section-span-5"])
        self.assertEqual(
            MODULE.layout_section_spans([section("News", 3), section("Code", 3)]), ["section-span-6", "section-span-6"]
        )
        # A card that holds a table is never squeezed into the narrow side.
        table = MODULE.Section(heading="Notes", anchor="notes", blocks=[MODULE.Block(kind="html", items=["<table></table>"])])
        self.assertEqual(
            MODULE.layout_section_spans([table, section("Research", 9)]), ["section-span-7", "section-span-5"]
        )

    def test_footer_says_where_the_page_comes_from_and_when(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        footer = output[output.index('<footer class="footer">'):output.index("</footer>")]
        stamp = FIXED_AT.strftime("%Y-%m-%d %H:%M UTC")
        self.assertIn('>README on GitHub</a>. Updated <time datetime="', footer)
        self.assertIn(f'title="{stamp}">{FIXED_AT.strftime("%Y-%m-%d")}</time></span>', footer)
        undated = MODULE.render_site(SAMPLE_MARKDOWN)
        self.assertIn(">README on GitHub</a>.</span>", undated)
        self.assertNotIn("<time", undated)

    def test_browser_bars_follow_the_theme(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        light, dark = MODULE.THEME_COLOR_LIGHT, MODULE.THEME_COLOR_DARK
        self.assertIn(f'<meta name="theme-color" content="{light}" media="(prefers-color-scheme: light)" />', output)
        self.assertIn(f'<meta name="theme-color" content="{dark}" media="(prefers-color-scheme: dark)" />', output)
        # The same two colours are the page background in each theme, and both scripts repaint the bars.
        self.assertIn(f":root{{color-scheme:light dark;--bg:{light};", output)
        self.assertIn(f'[data-theme="dark"]{{color-scheme:dark;--bg:{dark};', output)
        for script in re.findall(r"<script>(.*?)</script>", output, re.S)[:2]:
            self.assertIn("meta[name=theme-color]", script)
            self.assertIn(dark, script)

    def test_link_preview_says_who_and_what(self) -> None:
        artifacts = MODULE.render_site_artifacts(
            self.THEMED.replace("# Jane Doe\n", "# Jane Doe\n\n**Research Scientist | Somewhere University**\n", 1), generated_at=FIXED_AT
        )
        svg = artifacts.og_image
        self.assertIn(">Research Scientist</text>", svg)
        self.assertIn(">Somewhere University</text>", svg)
        self.assertIn('y="114">Research</text>', svg)
        self.assertEqual(svg.count('class="area"'), 3)
        self.assertNotIn("https://example", svg)
        self.assertIn(
            'og:image:alt" content="Jane Doe, Research Scientist, Somewhere University. '
            'Research: Structural Monitoring, Wind Engineering, Building Codes."', artifacts.html
        )

    def test_link_preview_fits_long_names(self) -> None:
        areas = "".join(f"- **Area {n} with a rather long descriptive name**: text\n" for n in range(6))
        md = f"# Alexandra Konstantinopoulou\n\n**{'Long role ' * 5}| {'Long place ' * 5}**\n\n## Research\n\n{areas}"
        svg = MODULE.render_site_artifacts(md, generated_at=FIXED_AT).og_image
        self.assertEqual(svg.count('class="area"'), 4)
        for top, inner in re.findall(r'<text[^>]* y="(\d+)"[^>]*>(.*?)</text>', svg):
            last = int(top) + sum(int(dy) for dy in re.findall(r' dy="(\d+)"', inner))
            self.assertLess(last, 580, inner)

    def test_only_the_listed_item_carries_its_id(self) -> None:
        claim = 'My paper "Clustering wind pressure taps" won an award.'
        text = self.THEMED.replace("Pressure prediction", "Wind pressure and wind load prediction")
        text = text.replace("Researcher.\n", f"Researcher.\n\n{claim}\n", 1)
        text = text.replace("## Publications", f"## Highlights\n\n{claim}\n\n- {claim}\n\n## Publications", 1)
        output = MODULE.render_site(text + f"\n---\n\n{claim}\n", generated_at=FIXED_AT)
        self.assertEqual(re.findall(r'<(\w+)[^>]* id="work_clustering-wind-pressure-taps"', output), ["tr"])

    def test_preview_caption_is_the_image_alt(self) -> None:
        output = MODULE.render_site(self.THEMED, generated_at=FIXED_AT)
        alt = re.search(r'property="og:image:alt" content="([^"]*)"', output).group(1)
        graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', output, re.S).group(1))["@graph"]
        caption = next(node["caption"] for node in graph if node["@type"] == "ImageObject")
        self.assertEqual(caption, alt)
        self.assertIn("Wind Engineering", caption)

    def test_homepage_is_the_profile_site_badge(self) -> None:
        badge = "[![{0}](https://img.shields.io/badge/x-y-z)]({1})"
        md = "# Jane Doe\n\n" + "\n".join([
            badge.format("Google Scholar Profile", "https://scholar.google.com/x"),
            badge.format("Profile Site", "https://jane.example/"),
        ]) + "\n\nText.\n\n## Code\n\n- [**tool**](https://example.com): x\n"
        output = MODULE.render_site(md, generated_at=FIXED_AT)
        self.assertRegex(output, r'href="https://jane\.example/"[^>]*>Homepage</a>')
        self.assertRegex(output, r'href="https://scholar\.google\.com/x"[^>]*>Google Scholar Profile</a>')
        self.assertEqual(self.person_node(md)["url"], "https://jane.example/")

    def test_co_inventors_are_separate_people(self) -> None:
        for written, names in (
            ("A. Kim and B. Lee", ["A. Kim", "B. Lee"]),
            ("A. Kim, B. Lee, and C. Park", ["A. Kim", "B. Lee", "C. Park"]),
            ("A. Kim & B. Lee", ["A. Kim", "B. Lee"]),
            ("\uac15\ud604\uad6c, \uc774\uc0c1\ubbfc", ["\uac15\ud604\uad6c", "\uc774\uc0c1\ubbfc"]),
        ):
            with self.subTest(written=written):
                md = f"# Jane Doe\n\nText.\n\n## Patents\n\n![KR 1](https://img.shields.io/badge/KR_1-Granted_2023-0f766e) **Thing** (with {written}) [[Link](https://example.com/1)]\n"
                output = MODULE.render_site(md, generated_at=FIXED_AT)
                graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', output, re.S).group(1))["@graph"]
                people = [node for node in graph if node["@type"] == "Person" and node["name"] != "Jane Doe"]
                self.assertEqual([node["name"] for node in people], names)
                self.assertEqual(len({node["@id"] for node in people}), len(names))

    def test_item_labels_are_singular_words(self) -> None:
        for heading, label in (
            ("Journal Articles", "Journal Article"), ("Patents", "Patent"), ("Repositories", "Repository"),
            ("Ph.D. Thesis", "Ph.D. Thesis"), ("Data Analysis", "Data Analysis"), ("Book Series", "Book Series"), ("Code", "Code"),
        ):
            self.assertEqual(MODULE.singular(heading), label)

    def test_conference_pages_reach_the_structured_data(self) -> None:
        md = "# Jane Doe\n\nText.\n\n## Publications\n\n### Conference Papers\n\n| Year | Publication |\n|---|---|\n| 2026 | **J. Doe**. \"A paper.\" *Big Conference (BC 2026)*, 1-5. |\n"
        paper = MODULE.extract_publications(MODULE.parse_profile(md), "https://example.com/#person")[0]
        self.assertEqual(paper["pagination"], "1-5")
        self.assertEqual(paper["publication"]["name"], "Big Conference (BC 2026)")

    def test_long_words_wrap_anywhere_on_the_page(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        rule = output[output.index("body{"):]
        self.assertIn("overflow-wrap:break-word", rule[: rule.index("}")])

    def test_page_has_no_entrance_animation_or_decoration(self) -> None:
        output = MODULE.render_site(SAMPLE_MARKDOWN, generated_at=FIXED_AT)
        css = output[output.index("<style>"):output.index("</style>")]
        screen = css[: css.index("@media print")]
        for gone in ("@keyframes", "animation:", "box-shadow", "backdrop-filter", "gradient(", "translateY(-2px)"):
            self.assertNotIn(gone, screen, gone)

    def test_link_preview_text_is_not_cut_mid_sentence(self) -> None:
        md = """# Jane Doe

**Research Scientist | Somewhere University**

Building careful tools for infrastructure: monitoring, inspection, wind engineering, and retrieval for building codes.
"""
        profile = MODULE.parse_profile(md)
        summary = MODULE.og_summary(profile, "fallback")
        self.assertEqual(summary, "Building careful tools for infrastructure.")
        svg = MODULE.render_site_artifacts(md, generated_at=FIXED_AT).og_image
        self.assertNotIn("...", svg.split("<desc")[0] + svg.split("</desc>")[1])
        # With no publication or patent sections the panel counts what the page holds.
        self.assertIn('<text class="panel-title" x="834" y="114">On this page</text>', svg)
        self.assertIn('<text class="row-meta" x="834" y="220">1 listed</text>', svg)


if __name__ == "__main__":
    unittest.main()
