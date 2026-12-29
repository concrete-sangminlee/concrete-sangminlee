"""Check the built site in docs/ for regressions a browser or crawler would notice.

Usage: python3 scripts/check_site.py [--site-dir docs] [--require-preview-png]

Run it after `make build`; `make check` does. The unit tests check the
generator's pieces one at a time. This reads the finished page the way a
visitor's browser and a search engine do, and fails when the whole stops
holding together:

- document: a language, one title, a meta description that ends on a whole
  sentence, one h1, headings that do not skip a level
- references: unique ids, and every in-page link, aria-labelledby and
  aria-describedby pointing at an id that exists
- landmarks: one main, a page footer outside it, no aside inside it, a label
  on every nav
- accessible names: alt text on every image, a label on every role="img"
  element, hidden decorative SVGs, a name on every link and button, a label
  and header scopes on every table
- links: safe schemes only, and new-tab links that do not leak the opener
- metadata: canonical and og:url naming this page, a PNG og:image at 1200x630
  served from this site, structured data that parses with every @id
  reference resolved
- security: a Content-Security-Policy whose script hashes match the page's
  inline scripts exactly, and that still lets audit tools read /robots.txt
- requests: no scripts, styles, fonts or frames from other sites, and every
  local file the page loads present in the build
- style: no em dash or en dash in visible text or metadata
- size: the page, its fonts and the whole first load within budget

Some things only warn, because README content rather than a regression causes
them: images from other sites or without a size, and a description outside
50-220 characters.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = ROOT / "docs"
PAGE_URL = "https://concrete-sangminlee.github.io/concrete-sangminlee/"

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "source", "track", "wbr",
}
TEXT_ATTRIBUTES = ("alt", "title", "aria-label", "content")
DASHES = {"\u2014": "em dash", "\u2013": "en dash"}
SAFE_SCHEMES = {"http", "https", "mailto"}
DESCRIPTION_RANGE = (50, 220)
PREVIEW_SIZE = ("1200", "630")
CSS_URL_RE = re.compile(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)")
CSS_IMPORT_RE = re.compile(r"@import\b")

# Budgets in bytes. The first load is the page, the favicon and the two fonts.
PAGE_BUDGET = 80_000
FONT_BUDGET = 50_000
FIRST_LOAD_BUDGET = 160_000


@dataclass
class Node:
    tag: str
    attrs: dict[str, str]
    line: int
    parent: Node | None = None
    children: list[Node] = field(default_factory=list)
    text: list[str] = field(default_factory=list)

    def ancestors(self) -> list[Node]:
        found: list[Node] = []
        node = self.parent
        while node is not None:
            found.append(node)
            node = node.parent
        return found

    def inside(self, tag: str) -> bool:
        return any(node.tag == tag for node in self.ancestors())

    def all_text(self) -> str:
        parts = list(self.text)
        for child in self.children:
            parts.append(child.all_text())
        return " ".join(part for part in parts if part.strip())

    def accessible_text(self) -> str:
        """Text a screen reader would announce: text, image alt and inner labels."""
        parts = list(self.text)
        if self.tag == "img":
            parts.append(self.attrs.get("alt", ""))
        if self.attrs.get("aria-label"):
            parts.append(self.attrs["aria-label"])
        for child in self.children:
            if child.attrs.get("aria-hidden") != "true":
                parts.append(child.accessible_text())
        return " ".join(part for part in parts if part.strip())

    def iter(self):
        yield self
        for child in self.children:
            yield from child.iter()


class TreeBuilder(HTMLParser):
    """A small, forgiving DOM: enough structure for nesting and text checks."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#document", {}, 1)
        self.current = self.root
        self.raw_scripts: list[tuple[dict[str, str], str, int]] = []
        self.styles: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {name: value or "" for name, value in attrs}, self.getpos()[0], self.current)
        self.current.children.append(node)
        if tag not in VOID_TAGS:
            self.current = node

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {name: value or "" for name, value in attrs}, self.getpos()[0], self.current)
        self.current.children.append(node)

    def handle_endtag(self, tag: str) -> None:
        node: Node | None = self.current
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.current = node.parent

    def handle_data(self, data: str) -> None:
        if self.current.tag == "script":
            self.raw_scripts.append((self.current.attrs, data, self.current.line))
        elif self.current.tag == "style":
            self.styles.append(data)
        else:
            self.current.text.append(data)


@dataclass(frozen=True)
class Problem:
    line: int
    message: str
    warning: bool = False


class SiteChecker:
    def __init__(self, page: str, site_dir: Path, page_url: str, require_preview_png: bool) -> None:
        self.page = page
        self.site_dir = site_dir
        self.page_url = page_url
        self.require_preview_png = require_preview_png
        builder = TreeBuilder()
        builder.feed(page)
        builder.close()
        self.root = builder.root
        self.scripts = builder.raw_scripts
        self.styles = builder.styles
        self.nodes = list(self.root.iter())
        self.problems: list[Problem] = []

    def error(self, line: int, message: str) -> None:
        self.problems.append(Problem(line, message))

    def warn(self, line: int, message: str) -> None:
        self.problems.append(Problem(line, message, warning=True))

    def find(self, tag: str) -> list[Node]:
        return [node for node in self.nodes if node.tag == tag]

    def meta(self, key: str, value: str) -> list[Node]:
        return [node for node in self.find("meta") if node.attrs.get(key) == value]

    def run(self) -> list[Problem]:
        for check in (
            self.check_document,
            self.check_headings,
            self.check_references,
            self.check_landmarks,
            self.check_names,
            self.check_links,
            self.check_metadata,
            self.check_structured_data,
            self.check_csp,
            self.check_requests,
            self.check_dashes,
            self.check_sizes,
        ):
            check()
        return sorted(self.problems, key=lambda problem: (problem.line, problem.message))

    # Document ---------------------------------------------------------------

    def check_document(self) -> None:
        html_nodes = self.find("html")
        if not html_nodes or not html_nodes[0].attrs.get("lang"):
            self.error(1, "<html> has no lang attribute.")
        titles = self.find("title")
        if len(titles) != 1 or not titles[0].all_text().strip():
            self.error(1, f"Expected one non-empty <title>, found {len(titles)}.")
        descriptions = self.meta("name", "description")
        if len(descriptions) != 1:
            self.error(1, f"Expected one meta description, found {len(descriptions)}.")
            return
        description = descriptions[0].attrs.get("content", "")
        low, high = DESCRIPTION_RANGE
        if not low <= len(description) <= high:
            self.warn(descriptions[0].line, f"Meta description is {len(description)} characters; keep it within {low}-{high}.")
        if description.endswith("...") or description[-1:] not in ".!?":
            self.error(descriptions[0].line, "Meta description is cut off; it should end on a whole sentence.")

    def check_headings(self) -> None:
        headings = [node for node in self.nodes if re.fullmatch(r"h[1-6]", node.tag)]
        h1s = [node for node in headings if node.tag == "h1"]
        if len(h1s) != 1:
            self.error(h1s[1].line if len(h1s) > 1 else 1, f"Expected one <h1>, found {len(h1s)}.")
        previous = 0
        for node in headings:
            level = int(node.tag[1])
            if previous and level > previous + 1:
                self.error(node.line, f"<{node.tag}> follows <h{previous}> and skips a level.")
            if not node.all_text().strip():
                self.error(node.line, f"<{node.tag}> is empty.")
            previous = level

    def check_references(self) -> None:
        seen: dict[str, int] = {}
        for node in self.nodes:
            node_id = node.attrs.get("id")
            if node_id is None:
                continue
            if node_id in seen:
                self.error(node.line, f'Duplicate id "{node_id}" (first on line {seen[node_id]}).')
            else:
                seen[node_id] = node.line
        for node in self.nodes:
            href = node.attrs.get("href", "")
            if node.tag == "a" and href.startswith("#") and len(href) > 1 and href[1:] not in seen:
                self.error(node.line, f'Link to "{href}" has no matching id.')
            for attribute in ("aria-labelledby", "aria-describedby", "aria-controls"):
                for target in node.attrs.get(attribute, "").split():
                    if target not in seen:
                        self.error(node.line, f'{attribute} names "{target}", which is not an id on the page.')

    def check_landmarks(self) -> None:
        mains = self.find("main")
        if len(mains) != 1:
            self.error(1, f"Expected one <main>, found {len(mains)}.")
        for node in self.find("aside"):
            if node.inside("main"):
                self.error(node.line, "<aside> inside <main> is not a top-level landmark; use a labelled <section>.")
        page_footers = [node for node in self.find("footer") if not node.inside("main") and not node.inside("article")]
        if not page_footers:
            self.error(1, "No page <footer> outside <main>, so the page has no contentinfo landmark.")
        for node in self.find("nav"):
            if not (node.attrs.get("aria-label") or node.attrs.get("aria-labelledby")):
                self.error(node.line, "<nav> has no aria-label.")

    # Accessible names -------------------------------------------------------

    def check_names(self) -> None:
        for node in self.find("img"):
            if "alt" not in node.attrs:
                self.error(node.line, f'<img src="{node.attrs.get("src", "")}"> has no alt attribute.')
            if not (node.attrs.get("width") and node.attrs.get("height")):
                # The generator sizes the images it knows (badges); README images of unknown size are a warning.
                self.warn(node.line, f'<img src="{node.attrs.get("src", "")}"> has no width and height, so it can shift the layout.')
        for node in self.nodes:
            if node.attrs.get("role") == "img" and not (node.attrs.get("aria-label") or node.attrs.get("aria-labelledby")):
                self.error(node.line, f'<{node.tag} role="img"> has no aria-label.')
        for node in self.find("svg"):
            labelled = node.attrs.get("role") == "img" and (node.attrs.get("aria-label") or node.attrs.get("aria-labelledby"))
            if not labelled and node.attrs.get("aria-hidden") != "true":
                self.error(node.line, "<svg> is neither labelled (role=\"img\" with a label) nor aria-hidden.")
        for node in self.find("a") + self.find("button"):
            if not (node.accessible_text().strip() or node.attrs.get("aria-labelledby")):
                self.error(node.line, f"<{node.tag}> has no accessible name.")
        for node in self.find("button"):
            if node.attrs.get("type") not in {"button", "submit", "reset"}:
                self.error(node.line, "<button> has no type.")
        for node in self.find("table"):
            has_caption = any(child.tag == "caption" for child in node.children)
            if not (has_caption or node.attrs.get("aria-labelledby") or node.attrs.get("aria-label")):
                self.error(node.line, "<table> has no caption or label.")
            for header in (cell for cell in node.iter() if cell.tag == "th"):
                if header.attrs.get("scope") not in {"col", "row", "colgroup", "rowgroup"}:
                    self.error(header.line, "<th> has no scope.")

    def check_links(self) -> None:
        for node in self.find("a"):
            href = node.attrs.get("href")
            if href is None:
                self.error(node.line, "<a> has no href.")
                continue
            scheme = urlsplit(href).scheme.lower()
            if scheme and scheme not in SAFE_SCHEMES:
                self.error(node.line, f'Link uses the "{scheme}:" scheme.')
            if node.attrs.get("target") == "_blank":
                rel = node.attrs.get("rel", "").split()
                if "noopener" not in rel and "noreferrer" not in rel:
                    self.error(node.line, f'New-tab link to {href} has no rel="noopener" or "noreferrer".')

    # Metadata ---------------------------------------------------------------

    def check_metadata(self) -> None:
        canonical = [node for node in self.find("link") if "canonical" in node.attrs.get("rel", "").split()]
        if len(canonical) != 1:
            self.error(1, f"Expected one canonical link, found {len(canonical)}.")
        elif canonical[0].attrs.get("href") != self.page_url:
            self.error(canonical[0].line, f'Canonical is {canonical[0].attrs.get("href")}, not this page ({self.page_url}).')
        og_url = self.meta("property", "og:url")
        if not og_url or og_url[0].attrs.get("content") != self.page_url:
            self.error(og_url[0].line if og_url else 1, f"og:url does not name this page ({self.page_url}).")
        for key in ("og:title", "og:description", "og:image", "og:image:alt", "twitter:card"):
            attribute = "name" if key.startswith("twitter:") else "property"
            if not any(node.attrs.get("content") for node in self.meta(attribute, key)):
                self.error(1, f"No {key}.")
        images = self.meta("property", "og:image")
        if not images:
            return
        # The address ends in "?v=..." so that sites which cached an older preview fetch the new one.
        image = images[0].attrs.get("content", "").partition("?")[0]
        if not image.startswith(self.page_url) or not image.endswith(".png"):
            self.error(images[0].line, f"og:image {image} should be a PNG served from {self.page_url}.")
        else:
            name = image[len(self.page_url):]
            svg_source = self.site_dir / (Path(name).stem + ".svg")
            if not svg_source.is_file():
                self.error(images[0].line, f"The preview image source {svg_source.name} was not built.")
            if self.require_preview_png and not (self.site_dir / name).is_file():
                self.error(images[0].line, f"og:image {name} was not rendered.")
        width = self.meta("property", "og:image:width")
        height = self.meta("property", "og:image:height")
        size = (width[0].attrs.get("content") if width else None, height[0].attrs.get("content") if height else None)
        if size != PREVIEW_SIZE:
            self.error(images[0].line, f"og:image size is {size}, expected {PREVIEW_SIZE}.")

    def check_structured_data(self) -> None:
        blocks = [(text, line) for attrs, text, line in self.scripts if attrs.get("type") == "application/ld+json"]
        if not blocks:
            self.error(1, "No JSON-LD structured data.")
        for text, line in blocks:
            try:
                data = json.loads(text)
            except json.JSONDecodeError as error:
                self.error(line, f"JSON-LD does not parse: {error}.")
                continue
            nodes = data.get("@graph", [data]) if isinstance(data, dict) else data
            defined = {node.get("@id") for node in nodes if isinstance(node, dict) and node.get("@id")}
            references: set[str] = set()

            def walk(value: object) -> None:
                if isinstance(value, dict):
                    if set(value) == {"@id"}:
                        references.add(value["@id"])
                    for child in value.values():
                        walk(child)
                elif isinstance(value, list):
                    for child in value:
                        walk(child)

            walk(nodes)
            for missing in sorted(references - defined):
                self.error(line, f"JSON-LD refers to {missing}, which no node defines.")
            types = {node.get("@type") for node in nodes if isinstance(node, dict)}
            if "ProfilePage" not in types or "Person" not in types:
                self.error(line, "JSON-LD has no ProfilePage and Person.")

    def check_csp(self) -> None:
        policies = self.meta("http-equiv", "Content-Security-Policy")
        if len(policies) != 1:
            self.error(1, f"Expected one Content-Security-Policy, found {len(policies)}.")
            return
        directives: dict[str, list[str]] = {}
        for part in policies[0].attrs.get("content", "").split(";"):
            words = part.split()
            if words:
                directives[words[0]] = words[1:]
        line = policies[0].line
        if directives.get("default-src") != ["'self'"]:
            self.error(line, "CSP default-src should be 'self'.")
        if directives.get("object-src") != ["'none'"]:
            self.error(line, "CSP object-src should be 'none'.")
        if directives.get("connect-src") == ["'none'"]:
            self.error(line, "CSP connect-src 'none' stops Lighthouse from reading /robots.txt, which costs the SEO score; use 'self'.")
        script_sources = directives.get("script-src", [])
        for unsafe in ("'unsafe-inline'", "'unsafe-eval'", "*", "https:"):
            if unsafe in script_sources:
                self.error(line, f"CSP script-src allows {unsafe}.")
        allowed = {source for source in script_sources if source.startswith("'sha256-")}
        needed = {
            "'sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode("ascii") + "'"
            for attrs, text, _ in self.scripts
            if not attrs and text
        }
        for missing in sorted(needed - allowed):
            self.error(line, f"CSP blocks an inline script on the page ({missing} is not allowed).")
        for extra in sorted(allowed - needed):
            self.error(line, f"CSP allows {extra}, which matches no script on the page.")

    # Requests ---------------------------------------------------------------

    def resources(self) -> list[tuple[str, str, int]]:
        """(kind, url, line) for everything the page loads on its own."""
        found: list[tuple[str, str, int]] = []
        for node in self.nodes:
            attrs = node.attrs
            if node.tag == "script" and attrs.get("src"):
                found.append(("script", attrs["src"], node.line))
            elif node.tag == "link":
                rel = set(attrs.get("rel", "").split())
                if rel & {"stylesheet", "preload", "modulepreload", "icon", "apple-touch-icon", "manifest"}:
                    found.append(("style" if "stylesheet" in rel else "link", attrs.get("href", ""), node.line))
            elif node.tag in {"img", "source", "iframe", "embed", "object", "video", "audio"}:
                url = attrs.get("src") or attrs.get("data") or ""
                if url:
                    found.append(("image" if node.tag in {"img", "source"} else "frame", url, node.line))
        for css in self.styles:
            # One lost brace turns every rule after it off, and a browser says nothing.
            opened, closed = css.count("{"), css.count("}")
            if opened != closed:
                self.error(1, f"The stylesheet has {opened} opening and {closed} closing braces.")
            for url in CSS_URL_RE.findall(css):
                if not url.startswith(("#", "data:")):
                    found.append(("style", url, 1))
            if CSS_IMPORT_RE.search(css):
                self.error(1, "The stylesheet uses @import, which adds a blocking request.")
        return found

    def check_requests(self) -> None:
        for kind, url, line in self.resources():
            parts = urlsplit(url)
            if parts.scheme == "data":
                continue
            if parts.scheme or parts.netloc:
                if kind == "image":
                    self.warn(line, f"The page loads an image from another site: {url}")
                else:
                    self.error(line, f"The page loads a {kind} from another site: {url}")
                continue
            if not (self.site_dir / parts.path).is_file():
                self.error(line, f"The page loads {url}, which is not in the build.")

    def check_dashes(self) -> None:
        for node in self.nodes:
            if node.tag in {"script", "style"}:
                continue
            texts = [("text", text) for text in node.text]
            texts += [(attribute, node.attrs[attribute]) for attribute in TEXT_ATTRIBUTES if attribute in node.attrs]
            for where, text in texts:
                for char, name in DASHES.items():
                    if char in text:
                        snippet = " ".join(text.split())[:60]
                        self.error(node.line, f'An {name} in <{node.tag}> {where}: "{snippet}". Use a comma, colon or hyphen.')

    def check_sizes(self) -> None:
        page_size = len(self.page.encode("utf-8"))
        if page_size > PAGE_BUDGET:
            self.error(1, f"The page is {page_size:,} bytes, over the {PAGE_BUDGET:,} byte budget.")
        first_load = page_size
        counted: set[Path] = set()
        for _, url, line in self.resources():
            parts = urlsplit(url)
            if parts.scheme or parts.netloc:
                continue
            path = self.site_dir / parts.path
            if not path.is_file() or path in counted:
                continue
            counted.add(path)
            size = path.stat().st_size
            first_load += size
            if path.suffix == ".woff2" and size > FONT_BUDGET:
                self.error(line, f"{path.name} is {size:,} bytes, over the {FONT_BUDGET:,} byte font budget.")
        if first_load > FIRST_LOAD_BUDGET:
            self.error(1, f"The first load is {first_load:,} bytes, over the {FIRST_LOAD_BUDGET:,} byte budget.")


def check_site(
    site_dir: Path = SITE_DIR,
    page_url: str = PAGE_URL,
    require_preview_png: bool = False,
) -> list[Problem]:
    page_path = site_dir / "index.html"
    if not page_path.is_file():
        return [Problem(0, f"{page_path} does not exist; run `make build` first.")]
    page = page_path.read_text(encoding="utf-8")
    return SiteChecker(page, site_dir, page_url, require_preview_png).run()


def report(problem: Problem) -> None:
    level = "warning" if problem.warning else "error"
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::{level} file=docs/index.html,line={problem.line}::{problem.message}")
    else:
        print(f"{level}: index.html:{problem.line}: {problem.message}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--site-dir", type=Path, default=SITE_DIR)
    parser.add_argument("--page-url", default=PAGE_URL)
    parser.add_argument("--require-preview-png", action="store_true", help="fail when the PNG link preview was not rendered")
    args = parser.parse_args(argv[1:])
    problems = check_site(args.site_dir, args.page_url, args.require_preview_png)
    for problem in problems:
        report(problem)
    errors = [problem for problem in problems if not problem.warning]
    if errors:
        print(f"Site check: {len(errors)} problem(s).")
        return 1
    print("Site check: OK.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
