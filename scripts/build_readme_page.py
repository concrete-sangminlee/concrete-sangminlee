#!/usr/bin/env python3

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import shutil
import textwrap
import urllib.parse
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin


ROOT = Path(__file__).resolve().parent.parent
README_PATH = ROOT / "README.md"
# Self-hosted variable fonts (SIL OFL 1.1), copied into docs/fonts/ by build().
FONTS_DIR = ROOT / "assets" / "fonts"
FONTS_OUTPUT_DIRNAME = "fonts"
DOCS_DIR = ROOT / "docs"
OUTPUT_PATH = DOCS_DIR / "index.html"
OG_IMAGE_FILENAME = "og-preview.svg"
# Social platforms do not render SVG previews, so pages reference a PNG that
# scripts/render_og_png.py rasterizes from the SVG after the build.
OG_RASTER_FILENAME = "og-preview.png"
FAVICON_FILENAME = "favicon.svg"
NOJEKYLL_FILENAME = ".nojekyll"
REPO_URL = "https://github.com/concrete-sangminlee/concrete-sangminlee"
# The README is this account's profile README, so its owner is the profile's person.
GITHUB_PROFILE_URL = REPO_URL.rsplit("/", 1)[0]
SITE_URL = "https://concrete-sangminlee.github.io/"
# Where this repository's Pages build is served: the page's canonical URL and
# the base for its generated assets. The README's "Profile Site" link is the
# person's homepage in the structured data.
PAGES_URL = "https://concrete-sangminlee.github.io/concrete-sangminlee/"
SITE_LOCALE = "en_US"
# The page background in each theme (--bg), so the browser's own bars match the page.
THEME_COLOR_LIGHT = "#f6efe3"
THEME_COLOR_DARK = "#0f1c1a"
OG_IMAGE_WIDTH = 1200
OG_IMAGE_HEIGHT = 630

AUTOLINK_RE = re.compile(r"https?://\S+|[\w.+-]+@[\w.-]+\.\w+")
# A link target may contain balanced parentheses, as in https://doi.org/10.1061/(ASCE)ST.1943-541X.0002345.
LINK_TARGET = r"(?:[^()]|\([^()]*\))+"
LINKED_IMAGE_RE = re.compile(rf"\[!\[([^\]]*)\]\(({LINK_TARGET})\)\]\(({LINK_TARGET})\)")
IMAGE_RE = re.compile(rf"!\[([^\]]*)\]\(({LINK_TARGET})\)")
INLINE_LINK_RE = re.compile(rf"\[([^\[\]]+)\]\(({LINK_TARGET})\)")
INLINE_TOKEN_RE = re.compile(
    rf"(\[!\[[^\]]*\]\({LINK_TARGET}\)\]\({LINK_TARGET}\)|!\[[^\]]*\]\({LINK_TARGET}\)|\[[^\[\]]+\]\({LINK_TARGET}\)|"
    r"`[^`]+`|\*\*.+?\*\*|(?<![A-Za-z0-9])__.+?__(?![A-Za-z0-9])"
    r"|\*[^*\n]+\*|(?<![A-Za-z0-9_])_[^_\n]+_(?![A-Za-z0-9_]))",
    re.DOTALL,
)
LINK_ITEM_RE = re.compile(r"^(?P<label>[^:]+):\s*(?P<target>\S.+)$")
ORDERED_ITEM_RE = re.compile(r"^\d+\.\s+(?P<item>.+)$")
HORIZONTAL_RULES = {"---", "***", "___"}
WRAPPER_OPEN_RE = re.compile(r"^<(div|p|center|section)\b[^>]*>$", re.IGNORECASE)
# Presentational align attributes are obsolete in HTML5; emit the CSS equivalent.
ALIGN_ATTR_RE = re.compile(r'\salign="(left|center|right)"', re.IGNORECASE)
# Link targets may be http(s), mailto, or scheme-less (relative paths and #anchors).
URL_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):")
SAFE_URL_SCHEMES = {"http", "https", "mailto"}


@dataclass
class Block:
    kind: str
    items: list[str]
    table_data: list[list[str]] | None = None


@dataclass
class Section:
    heading: str
    anchor: str
    blocks: list[Block]
    # Research areas with the work that belongs to them; see build_themes.
    themes: list[Theme] = field(default_factory=list)


@dataclass
class Profile:
    title: str
    intro: list[str]
    intro_blocks: list[Block]
    sections: list[Section]
    footer_blocks: list[Block] = field(default_factory=list)
    alternate_name: str = ""


@dataclass
class Link:
    label: str
    href: str


@dataclass
class Work:
    """A paper, patent, project or repository on the page, as a research area links to it."""

    title: str
    anchor: str
    note: str
    words: set[str]


@dataclass
class Theme:
    name: str
    text: str
    work: list[Work]


@dataclass
class MetricCard:
    value: str
    label: str
    detail: str
    # Shown on the page: where the row links to, and the count written out ("3 selected, 2025").
    href: str = ""
    note: str = ""


@dataclass
class SiteArtifacts:
    html: str
    og_image: str
    favicon: str
    nojekyll: str
    canonical_url: str
    og_image_url: str


HTML_TEMPLATE = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
__CSP_META__
    <title>__PAGE_TITLE__</title>
    <meta name="description" content="__DESCRIPTION__" />
    <meta name="keywords" content="__KEYWORDS__" />
    <meta name="author" content="__TITLE__" />
    <meta name="generator" content="build_readme_page.py" />
    <meta name="robots" content="index,follow,max-image-preview:large" />
    <meta name="theme-color" content="__THEME_COLOR_LIGHT__" media="(prefers-color-scheme: light)" />
    <meta name="theme-color" content="__THEME_COLOR_DARK__" media="(prefers-color-scheme: dark)" />
    <meta property="og:title" content="__PAGE_TITLE__" />
    <meta property="og:description" content="__DESCRIPTION__" />
    <meta property="og:type" content="profile" />
    <meta property="profile:first_name" content="__PROFILE_FIRST_NAME__" />
    <meta property="profile:last_name" content="__PROFILE_LAST_NAME__" />
    <meta property="og:url" content="__CANONICAL_URL__" />
    <meta property="og:site_name" content="__TITLE__" />
    <meta property="og:locale" content="__SITE_LOCALE__" />
    <meta property="og:image" content="__OG_IMAGE_URL__" />
    <meta property="og:image:type" content="image/png" />
    <meta property="og:image:width" content="1200" />
    <meta property="og:image:height" content="630" />
    <meta property="og:image:alt" content="__OG_IMAGE_ALT__" />
__MODIFIED_META__
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:title" content="__PAGE_TITLE__" />
    <meta name="twitter:description" content="__DESCRIPTION__" />
    <meta name="twitter:image" content="__OG_IMAGE_URL__" />
    <meta name="twitter:image:alt" content="__OG_IMAGE_ALT__" />
    <link rel="canonical" href="__CANONICAL_URL__" />
    <link rel="icon" type="image/svg+xml" href="favicon.svg" />
    <link rel="preload" href="fonts/manrope-latin.woff2" as="font" type="font/woff2" crossorigin />
    <link rel="preload" href="fonts/fraunces-latin.woff2" as="font" type="font/woff2" crossorigin />
    <style>
      @font-face {
        font-family: "Fraunces";
        font-style: normal;
        font-weight: 100 900;
        font-display: swap;
        src: url("fonts/fraunces-latin.woff2") format("woff2");
        unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD;
      }

      @font-face {
        font-family: "Manrope";
        font-style: normal;
        font-weight: 200 800;
        font-display: swap;
        src: url("fonts/manrope-latin.woff2") format("woff2");
        unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD;
      }

      /* System fonts resized to the web fonts' metrics, so the page does not jump when those arrive. */
      @font-face {
        font-family: "Manrope Fallback";
        src: local("Arial"), local("Liberation Sans");
        size-adjust: 104%;
        ascent-override: 102.5%;
        descent-override: 28.8%;
        line-gap-override: 0%;
      }

      @font-face {
        font-family: "Fraunces Fallback";
        src: local("Times New Roman"), local("Liberation Serif");
        size-adjust: 110%;
        ascent-override: 88.9%;
        descent-override: 23.2%;
        line-gap-override: 0%;
      }

      /* Colour roles: ink is what a reader scans for, ink-2 is sentences, muted is keys and
         meta, accent marks links and focus. The dark panel keeps its own set in both themes. */
      :root {
        color-scheme: light dark;
        --bg: #f6efe3;
        --surface: #fefaf3;
        --ink: #102522;
        --ink-2: #33443f;
        --muted: #556762;
        --line: rgba(16, 37, 34, 0.12);
        --line-strong: rgba(16, 37, 34, 0.28);
        --line-ctl: rgba(16, 37, 34, 0.55);
        --accent: #ca5a3f;
        --accent-text: #a8452d;
        --mark: #f9dccb;
        --panel: #12211f;
        --panel-ink: #f8f2ea;
        --panel-muted: rgba(248, 242, 234, 0.72);
        --panel-line: rgba(248, 242, 234, 0.16);
        --gap: 20px;
        --pad: 28px;
        --r-card: 20px;
        --key: 3.5rem;
        --key-gap: 12px;
      }

      @media (prefers-color-scheme: dark) {
        :root:not([data-theme="light"]) {
          --bg: #0f1c1a;
          --surface: #19302d;
          --ink: #f8f2ea;
          --ink-2: #ccd6d0;
          --muted: #8fa69e;
          --line: rgba(248, 242, 234, 0.12);
          --line-strong: rgba(248, 242, 234, 0.3);
          --line-ctl: rgba(248, 242, 234, 0.5);
          --accent: #e07050;
          --accent-text: #f29a7f;
          --mark: #6b3a2c;
          --panel: #0a1412;
        }
      }

      :root[data-theme="light"] { color-scheme: light; }

      :root[data-theme="dark"] {
        color-scheme: dark;
        --bg: #0f1c1a;
        --surface: #19302d;
        --ink: #f8f2ea;
        --ink-2: #ccd6d0;
        --muted: #8fa69e;
        --line: rgba(248, 242, 234, 0.12);
        --line-strong: rgba(248, 242, 234, 0.3);
        --line-ctl: rgba(248, 242, 234, 0.5);
        --accent: #e07050;
        --accent-text: #f29a7f;
        --mark: #6b3a2c;
        --panel: #0a1412;
      }

      * {
        box-sizing: border-box;
      }

      html {
        background: var(--bg);
        scroll-behavior: smooth;
        scroll-padding-top: 60px;
        -webkit-text-size-adjust: 100%;
        text-size-adjust: 100%;
      }

      body {
        margin: 0;
        min-height: 100vh;
        overflow-wrap: break-word;
        font-family: "Manrope", "Manrope Fallback", sans-serif;
        color: var(--ink);
        background: var(--bg);
      }

      a {
        color: inherit;
      }

      code {
        padding: 0.12rem 0.36rem;
        border-radius: 6px;
        background: var(--line);
        font-family: "SFMono-Regular", "SF Mono", Menlo, Consolas, monospace;
        font-size: 0.92em;
      }

      img {
        max-width: 100%;
        height: auto;
      }

      .page {
        width: min(1160px, 100% - 32px);
        margin: 0 auto;
        padding: 28px 0 40px;
      }

      .hero {
        display: grid;
        grid-template-columns: minmax(0, 2fr) minmax(300px, 1fr);
        gap: var(--gap);
      }

      .hero-main,
      .hero-side,
      .section-card {
        padding: var(--pad);
        border: 1px solid var(--line);
        border-radius: var(--r-card);
      }

      .hero-main,
      .section-card {
        background: var(--surface);
      }

      .hero-main {
        position: relative;
        display: flex;
      }

      /* A column, so the link buttons sit on the card's bottom edge whatever the panel's height. */
      .hero-copy {
        flex: 1;
        min-width: 0;
        display: flex;
        flex-direction: column;
      }

      /* The right padding keeps the name clear of the theme toggle in the corner. */
      .hero-title {
        margin: 0;
        padding-right: 48px;
        font-family: "Fraunces", "Fraunces Fallback", serif;
        font-size: clamp(3.4rem, 7vw, 5.8rem);
        line-height: 0.95;
        letter-spacing: -0.04em;
        overflow-wrap: anywhere;
      }

      .hero-alt-name {
        display: block;
        margin-top: 10px;
        font-family: "Manrope", "Manrope Fallback", "Apple SD Gothic Neo", "Noto Sans KR", "Malgun Gothic", sans-serif;
        font-size: clamp(1.15rem, 2.2vw, 1.5rem);
        font-weight: 600;
        line-height: 1.2;
        letter-spacing: 0.02em;
        color: var(--muted);
      }

      .hero-role {
        margin: 18px 0 0;
        color: var(--ink);
        font-size: 1rem;
        font-weight: 700;
        line-height: 1.5;
      }

      .hero-role span {
        display: inline-block;
      }

      .hero-role span + span {
        margin-left: 0.5em;
        padding-left: 0.75em;
        border-left: 1px solid var(--line-strong);
        color: var(--muted);
        font-weight: 600;
      }

      .hero-intro {
        max-width: 38rem;
        margin-top: 10px;
      }

      .hero-intro p {
        margin: 0;
        color: var(--ink);
        font-size: 1.125rem;
        line-height: 1.55;
      }

      .hero-intro p + p,
      .hero-intro .media-group + p {
        margin-top: 10px;
      }

      .media-group {
        display: flex;
        flex-wrap: wrap;
        gap: 10px;
        align-items: center;
        margin: 0 0 16px;
      }

      .media-group-stats {
        align-items: stretch;
      }

      .media-group-banner,
      .media-group-snake {
        display: grid;
      }

      .section-body .media-group:last-child,
      .hero-intro .media-group:last-child {
        margin-bottom: 0;
      }

      .image-link {
        display: inline-flex;
        text-decoration: none;
      }

      .markdown-image {
        display: block;
        border: 1px solid var(--line);
        border-radius: 12px;
      }

      .markdown-image-badge {
        border: none;
        border-radius: 0;
      }

      .section-body p .markdown-image-badge {
        display: inline-block;
        margin-right: 8px;
        vertical-align: -4px;
      }

      .markdown-image-stats {
        width: min(100%, 420px);
      }

      .markdown-image-banner,
      .markdown-image-snake {
        width: 100%;
      }

      /* A shields.io badge drawn locally: an outlined two-cell label that follows the theme. */
      .badge-chip {
        display: inline-flex;
        flex-wrap: wrap;
        max-width: 100%;
        margin-right: 10px;
        border: 1px solid var(--line-strong);
        border-radius: 6px;
        overflow: hidden;
        font-size: 0.75rem;
        font-weight: 600;
        line-height: 22px;
        font-variant-numeric: tabular-nums;
        vertical-align: 1px;
        overflow-wrap: anywhere;
      }

      .badge-row .badge-chip {
        margin-right: 0;
      }

      .badge-chip > span {
        padding: 0 8px;
        color: var(--ink);
      }

      .badge-chip > span + span {
        border-left: 1px solid var(--line);
        color: var(--muted);
      }

      .nowrap {
        white-space: nowrap;
      }

      /* The only pills on the page: links that leave it. */
      .cta-row {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
      }

      /* A line that rings like an impact-echo signal when a pointer strikes it. */
      .signal {
        display: block;
        width: 100%;
        height: 40px;
        margin: auto 0 12px;
        overflow: visible;
        touch-action: pan-y;
      }

      .signal path {
        fill: none;
        stroke: var(--accent);
        stroke-width: 1.5px;
        vector-effect: non-scaling-stroke;
      }

      .visually-hidden {
        position: absolute;
        width: 1px;
        height: 1px;
        margin: 0;
        overflow: hidden;
        clip: rect(0 0 0 0);
        white-space: nowrap;
      }

      .button {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        min-height: 44px;
        padding: 0 14px;
        border: 1px solid transparent;
        border-radius: 999px;
        font-size: 0.9375rem;
        font-weight: 600;
        text-decoration: none;
        transition: background-color 160ms ease, border-color 160ms ease;
      }

      .button-primary {
        background: var(--ink);
        color: var(--bg);
      }

      .button-secondary {
        border-color: var(--line-ctl);
      }

      .hero-side {
        display: flex;
        flex-direction: column;
        background: var(--panel);
        color: var(--panel-ink);
      }

      .hero-side h2 {
        margin: 0;
        font-family: "Fraunces", "Fraunces Fallback", serif;
        font-size: 1.5rem;
        line-height: 1.15;
        letter-spacing: -0.03em;
      }

      .output-list {
        margin: 16px 0 20px;
        padding: 0;
        list-style: none;
      }

      .output-row {
        display: block;
        padding: 11px 0;
        border-top: 1px solid var(--panel-line);
        color: inherit;
        text-decoration: none;
      }

      .output-name,
      .output-meta {
        display: block;
      }

      .output-name {
        font-weight: 700;
        line-height: 1.4;
      }

      .output-meta {
        color: var(--panel-muted);
        font-size: 0.875rem;
        line-height: 1.5;
        font-variant-numeric: tabular-nums;
      }

      a.output-row:focus-visible .output-name {
        text-decoration: underline;
        text-decoration-thickness: 1px;
        text-underline-offset: 4px;
      }

      .hero-latest {
        margin: auto 0 0;
        padding-top: 14px;
        border-top: 1px solid var(--panel-line);
        color: rgba(248, 242, 234, 0.82);
        font-size: 0.875rem;
        line-height: 1.55;
      }

      .hero-latest a {
        margin: 0 -2px;
        padding: 4px 2px;
        color: var(--panel-ink);
      }

      .hero-latest strong {
        color: var(--panel-ink);
      }

      .hero-latest-label {
        margin-right: 8px;
        color: var(--panel-muted);
        font-size: 0.75rem;
        font-weight: 700;
        letter-spacing: 0.08em;
        text-transform: uppercase;
      }

      /* Section links are plain text on a rule, so they do not read as more buttons. */
      .nav-wrap {
        position: sticky;
        top: 0;
        z-index: 5;
        margin-top: 12px;
        background: var(--bg);
        border-bottom: 1px solid var(--line);
      }

      /* One row at every width: it scrolls sideways on phones and follows the current section. */
      .nav {
        position: relative;
        display: flex;
        gap: 8px;
        margin: 0 -8px;
        overflow-x: auto;
        scrollbar-width: none;
      }

      .nav::-webkit-scrollbar {
        display: none;
      }

      .nav::after {
        content: "";
        position: absolute;
        left: 8px;
        bottom: 0;
        width: 100px;
        height: 2px;
        background: var(--accent);
        transform: translateX(var(--x, 0)) scaleX(var(--w, 0));
        transform-origin: 0 50%;
        transition: transform 220ms ease;
      }

      .nav a {
        display: inline-flex;
        align-items: center;
        flex: none;
        min-height: 44px;
        padding: 0 8px;
        /* Undoes the page's scroll padding: focusing a link in the sticky bar must not scroll the page. */
        scroll-margin-top: -60px;
        color: var(--muted);
        font-size: 0.9375rem;
        font-weight: 600;
        text-decoration: none;
      }

      .nav a:focus-visible,
      .nav a[aria-current] {
        color: var(--ink);
      }

      .nav a:focus-visible {
        outline-offset: -3px;
      }

      .content-grid {
        display: grid;
        grid-template-columns: repeat(12, minmax(0, 1fr));
        gap: var(--gap);
        margin-top: var(--gap);
      }

      .section-card {
        grid-column: span 6;
        min-width: 0;
      }

      .section-card.section-span-12 {
        grid-column: span 12;
      }

      .section-card.section-span-7 {
        grid-column: span 7;
      }

      .section-card.section-span-5 {
        grid-column: span 5;
      }

      .section-title {
        margin: 0;
        font-family: "Fraunces", "Fraunces Fallback", serif;
        font-size: 1.75rem;
        line-height: 1.15;
        letter-spacing: -0.03em;
      }

      .section-body {
        margin-top: 14px;
      }

      .section-body p,
      .section-body li,
      .section-body blockquote {
        color: var(--ink-2);
        line-height: 1.6;
      }

      .section-body p {
        margin: 0 0 12px;
      }

      /* Rows carry their own padding; the last one leaves it to the card. */
      .section-body > ul:last-child > li:last-child,
      .section-body > .badge-row:last-child,
      .theme-work li:last-child {
        padding-bottom: 0;
      }

      .section-body > :last-child {
        margin-bottom: 0;
      }

      .section-body strong,
      .hero-intro strong {
        color: var(--ink);
        font-weight: 700;
      }

      .section-body a strong {
        color: inherit;
      }

      .subheading {
        margin: 24px 0 8px;
        color: var(--ink);
        font-family: inherit;
        font-size: 1rem;
        font-weight: 700;
        line-height: 1.4;
      }

      .subheading:first-child {
        margin-top: 0;
      }

      /* One link style everywhere: the text keeps its colour and the accent draws the underline.
         The inline padding makes each link at least 24px tall without moving the lines. */
      .section-body a:not(.image-link):not(.link-card),
      .hero-intro a:not(.image-link),
      .footer a {
        margin: 0 -2px;
        padding: 4px 2px;
        color: inherit;
        text-decoration: underline;
        text-decoration-color: var(--accent);
        text-decoration-thickness: 1px;
        text-underline-offset: 0.24em;
      }

      .section-body .more-link {
        margin: 16px 0 0;
      }

      .more-link a {
        font-weight: 600;
      }

      .signal-grid,
      .stack-grid,
      .link-grid,
      .timeline-list,
      .detail-list {
        margin: 0;
        padding: 0;
        list-style: none;
      }

      /* Lists are ruled rows inside their card rather than boxes inside a box. */
      .stack-grid {
        display: flex;
        flex-wrap: wrap;
        gap: 0 28px;
      }

      .signal-grid {
        display: flex;
        flex-wrap: wrap;
        gap: 0 28px;
      }

      .stack-grid li,
      .signal-grid li,
      .detail-list li {
        min-width: 0;
        padding: 13px 0;
        border-top: 1px solid var(--line);
        color: var(--ink-2);
        line-height: 1.55;
        overflow-wrap: break-word;
      }

      .stack-grid li {
        flex: 1 1 100%;
      }

      .signal-grid li {
        flex: 1 1 calc(50% - 14px);
        min-width: min(100%, 16rem);
      }

      .signal-name {
        display: block;
        margin-bottom: 2px;
      }

      /* Research areas: a list of names on the left, the chosen area's text and work on the right. */
      .themes {
        display: grid;
        grid-template-columns: minmax(0, min(15rem, 41%)) minmax(0, 1fr);
        gap: 0 36px;
        align-items: start;
      }

      html:not(.js) .themes {
        display: block;
      }

      html:not(.js) .theme-tabs,
      html:not(.js) .copy,
      .js .theme-name {
        display: none;
      }

      .theme-tabs {
        border-bottom: 1px solid var(--line);
      }

      .theme-tab {
        position: relative;
        display: block;
        width: 100%;
        min-height: 48px;
        padding: 11px 0;
        border: 0;
        border-top: 1px solid var(--line);
        background: none;
        color: var(--muted);
        font: inherit;
        font-weight: 600;
        line-height: 1.5;
        text-align: left;
        cursor: pointer;
        transition: color 160ms ease, padding 160ms ease;
      }

      .theme-tab::before {
        content: "";
        position: absolute;
        inset: 14px auto 14px 0;
        width: 3px;
        background: var(--accent);
        transform: scaleY(0);
        transition: transform 160ms ease;
      }

      .theme-tab[aria-selected="true"] {
        padding-left: 14px;
        color: var(--ink);
        font-weight: 700;
      }

      .theme-tab[aria-selected="true"]::before {
        transform: none;
      }

      /* Only on screen: paper shows every area. */
      @media screen {
        .js .theme-panel:not(.is-open) {
          display: none;
        }
      }

      .theme-panel p {
        margin: 0;
        padding: 12px 0;
        color: var(--ink);
      }

      .theme-name {
        margin: 16px 0 0;
        font-size: 1rem;
      }

      .theme-work {
        margin: 0;
        padding: 0;
        list-style: none;
      }

      .theme-work li {
        padding: 10px 0;
        border-top: 1px solid var(--line);
        line-height: 1.5;
      }

      .theme-work span {
        display: block;
        color: var(--muted);
        font-size: 0.875rem;
      }

      /* The gap is a space, so it vanishes when the button starts a new line. */
      .copy-gap {
        word-spacing: 10px;
      }

      /* 28px to hit, but no taller than the text for the line it sits on. */
      .copy {
        min-height: 28px;
        margin: -6px -4px;
        padding: 0 4px;
        border: 0;
        background: none;
        color: var(--muted);
        font: inherit;
        font-size: 0.875rem;
        text-align: left;
        cursor: pointer;
      }

      /* The item a link on this page led to is marked like a highlighter stroke. */
      tr:target .cite-title,
      .badge-row:target strong,
      li[id^="work_"]:target strong {
        background: var(--mark);
        box-decoration-break: clone;
        -webkit-box-decoration-break: clone;
      }

      /* Land with the lines above in view, not cut through by the section bar. */
      [id^="work_"] {
        scroll-margin-top: 26px;
      }

      /* A dated item: the year is a key in its own column, shared with dated tables. */
      .stack-grid li.entry {
        display: grid;
        grid-template-columns: var(--key) minmax(0, 1fr);
        column-gap: var(--key-gap);
      }

      .entry-key {
        color: var(--muted);
        font-weight: 600;
        font-variant-numeric: tabular-nums;
      }

      .detail-list + p {
        margin: 0;
        padding-top: 13px;
        border-top: 1px solid var(--line);
      }

      /* What follows a table starts a new group of rows, not another table row. */
      .table-wrap + p:not(.more-link),
      .table-wrap + .detail-list {
        margin: 28px 0 0;
        border-top: 1px solid var(--line-strong);
      }

      .table-wrap + p:not(.more-link) {
        padding: 13px 0;
      }

      .table-wrap + .detail-list li:first-child {
        border-top: 0;
      }

      .table-wrap + p {
        margin-top: 18px;
      }

      .timeline-item {
        display: grid;
        grid-template-columns: 2.5rem minmax(0, 1fr);
        gap: 12px;
        padding: 13px 0;
        border-top: 1px solid var(--line);
      }

      .timeline-item > strong {
        color: var(--muted);
        font-weight: 600;
        font-variant-numeric: tabular-nums;
      }

      .timeline-item > span {
        color: var(--ink-2);
        line-height: 1.55;
      }

      .quote-block {
        margin: 16px 0;
        padding: 2px 0 2px 16px;
        border-left: 2px solid var(--accent);
      }

      .quote-block p {
        margin: 0;
        color: var(--ink);
      }

      .link-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
        gap: 12px;
      }

      .link-card {
        display: grid;
        gap: 8px;
        min-height: 100%;
        padding: 18px;
        border-radius: 12px;
        background: var(--panel);
        color: var(--panel-ink);
        text-decoration: none;
      }

      .link-card strong {
        color: inherit;
        font-size: 1.05rem;
      }

      .link-card span {
        color: var(--panel-muted);
        line-height: 1.5;
      }

      .link-card small {
        color: var(--panel-muted);
        font-size: 0.75rem;
        font-weight: 700;
        letter-spacing: 0.08em;
        text-transform: uppercase;
      }

      /* The badge is a key beside its text, or above it where they do not fit side by side. */
      .section-body .badge-row {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        gap: 4px 14px;
        margin: 0;
        padding: 12px 0;
        border-top: 1px solid var(--line);
      }

      .badge-row > .badge-text {
        flex: 1 1 26rem;
        min-width: 0;
      }

      .table-wrap {
        overflow-x: auto;
        -webkit-overflow-scrolling: touch;
      }

      .md-table {
        width: 100%;
        border-collapse: collapse;
        line-height: 1.55;
      }

      .md-table th,
      .md-table td {
        padding: 12px 20px 12px 0;
        border-top: 1px solid var(--line);
        color: var(--ink-2);
        text-align: left;
        vertical-align: baseline;
      }

      .md-table th:last-child,
      .md-table td:last-child {
        padding-right: 0;
      }

      .md-table thead th {
        padding-top: 0;
        padding-bottom: 8px;
        border-top: 0;
        border-bottom: 1px solid var(--line-strong);
        color: var(--muted);
        font-size: 0.75rem;
        font-weight: 700;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        white-space: nowrap;
      }

      /* The row header is regular weight so the README's own bold shows inside it. */
      .md-table tbody th {
        color: var(--ink);
        font-weight: 400;
        white-space: nowrap;
      }

      .md-table tbody th strong {
        font-weight: 700;
      }

      .md-table-stack tbody th {
        width: 46%;
        white-space: normal;
      }

      /* A table whose first column is all years reads as a dated list. Its heading and
         aria-labelledby already name it, so the header row is kept for screen readers only. */
      .md-table-dated thead {
        position: absolute;
        width: 1px;
        height: 1px;
        overflow: hidden;
        clip: rect(0 0 0 0);
        white-space: nowrap;
      }

      .md-table-dated tbody th {
        width: calc(var(--key) + var(--key-gap));
        padding-right: var(--key-gap);
        color: var(--muted);
        font-weight: 600;
        font-variant-numeric: tabular-nums;
      }

      .cite-title {
        color: var(--ink);
        font-weight: 600;
      }

      .footer {
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        align-items: baseline;
        gap: 4px 24px;
        margin-top: var(--gap);
        color: var(--muted);
        font-size: 0.875rem;
        line-height: 1.6;
      }

      .footer a {
        font-weight: 600;
      }

      .footer-contact p {
        margin: 0;
      }

      /* The README centres its closing line; in the footer it sits on the left edge. */
      .footer-contact [style] {
        text-align: inherit !important;
      }

      .footer-contact a {
        white-space: nowrap;
      }

      /* In em, so it follows the reader's text size: at 200% on a phone the address has to wrap. */
      @media (max-width: 16em) {
        .footer-contact a {
          white-space: normal;
          overflow-wrap: anywhere;
        }
      }

      .skip-link {
        position: absolute;
        top: 0;
        left: 8px;
        z-index: 200;
        padding: 10px 16px;
        background: var(--ink);
        color: var(--bg);
        text-decoration: none;
        font-weight: 700;
        border-radius: 6px;
        transform: translateY(-110%);
        transition: transform 160ms ease;
      }

      .skip-link:focus {
        transform: translateY(8px);
      }

      :focus-visible {
        outline: 2px solid var(--accent);
        outline-offset: 3px;
      }

      .theme-toggle:focus-visible,
      .skip-link:focus-visible {
        outline-offset: 2px;
      }

      /* In the hero's corner rather than floating, where it covered text while scrolling. */
      .theme-toggle {
        position: absolute;
        top: 20px;
        right: 20px;
        z-index: 2;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 44px;
        height: 44px;
        padding: 0;
        border: 1px solid var(--line-ctl);
        border-radius: 999px;
        background: transparent;
        color: var(--ink);
        cursor: pointer;
        transition: background-color 160ms ease;
      }

      .theme-toggle-sun { display: none; }
      .theme-toggle-moon { display: block; }

      @media (prefers-color-scheme: dark) {
        :root:not([data-theme="light"]) .theme-toggle-sun { display: block; }
        :root:not([data-theme="light"]) .theme-toggle-moon { display: none; }
      }
      :root[data-theme="dark"] .theme-toggle-sun { display: block; }
      :root[data-theme="dark"] .theme-toggle-moon { display: none; }
      :root[data-theme="light"] .theme-toggle-sun { display: none; }
      :root[data-theme="light"] .theme-toggle-moon { display: block; }

      /* Hover changes colour only, and only where there is a pointer that hovers. */
      @media (hover: hover) {
        .button-primary:hover {
          background: var(--accent-text);
        }

        .button-secondary:hover {
          border-color: var(--ink);
        }

        .theme-toggle:hover {
          background: var(--line);
        }

        .nav a:hover {
          color: var(--ink);
        }

        .theme-tab:hover,
        .copy:hover {
          color: var(--ink);
        }

        .copy:hover {
          text-decoration: underline;
          text-underline-offset: 0.2em;
        }

        a.output-row:hover .output-name {
          text-decoration: underline;
          text-decoration-thickness: 1px;
          text-underline-offset: 4px;
        }

        .section-body a:not(.image-link):not(.link-card):hover,
        .hero-intro a:not(.image-link):hover,
        .footer a:hover {
          color: var(--accent-text);
        }
      }

      /* Full-width cards put their title in a left rail, which shortens the lines beside it. */
      @media (min-width: 1200px) {
        [id^="work_"] {
          scroll-margin-top: 48px;
        }

        .section-card.section-span-12 {
          display: grid;
          grid-template-columns: 13rem minmax(0, 1fr);
          column-gap: 28px;
          align-items: start;
        }

        .section-span-12 > .section-body {
          margin-top: 0;
          padding-top: 6px;
        }

        .section-span-12 .section-body > :first-child {
          margin-top: 0;
        }
      }

      @media (min-width: 681px) and (max-width: 940px) {
        .output-list {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(min(100%, 11.25rem), 1fr));
          gap: 0 24px;
        }
      }

      /* Stacked, the panel sits right above the sections, so it drops the line that repeats them. */
      @media (max-width: 940px) {
        .hero {
          grid-template-columns: 1fr;
        }

        .hero-latest {
          display: none;
        }

        .output-list {
          margin-bottom: 0;
        }

        .section-card,
        .section-card.section-span-12,
        .section-card.section-span-7,
        .section-card.section-span-5 {
          grid-column: span 12;
        }
      }

      /* No room for two columns: each area opens under its own name. In em, so large text gets it too;
         42.5em is 680px at the default size. */
      @media screen and (max-width: 42.5em) {
        .js .themes {
          display: flex;
          flex-direction: column;
          align-items: stretch;
        }

        .js .theme-tabs,
        .js .theme-panels {
          display: contents;
        }

        .js .theme-tab {
          order: calc(var(--i) * 2);
        }

        .js .theme-tab[aria-selected="false"]::after {
          content: "";
          position: absolute;
          top: 18px;
          right: 4px;
          width: 7px;
          height: 7px;
          border: solid;
          border-width: 0 1.5px 1.5px 0;
          transform: rotate(45deg);
        }

        .js .theme-panel {
          order: calc(var(--i) * 2 + 1);
          padding: 0 0 18px 14px;
          scroll-margin-top: 48px;
        }

        .js .theme-panel p {
          padding-top: 2px;
        }
      }

      @media (max-width: 680px) {
        :root {
          --gap: 12px;
          --key: 3rem;
          --key-gap: 10px;
        }

        .page {
          width: min(1160px, 100% - 24px);
          padding: 12px 0 28px;
        }

        .hero-main,
        .hero-side,
        .section-card {
          padding: 20px 18px;
          border-radius: 16px;
        }

        .theme-toggle {
          top: 12px;
          right: 12px;
        }

        .hero-title {
          font-size: clamp(2.6rem, 15vw, 3.4rem);
        }

        .hero-role {
          margin-top: 14px;
        }

        .hero-role span {
          display: block;
        }

        .hero-role span + span {
          margin: 0;
          padding: 0;
          border: 0;
        }

        .hero-intro p {
          font-size: 1rem;
          line-height: 1.6;
        }

        .signal {
          margin: 6px 0;
        }

        /* Name and count share a line; the last row's padding is the card's. */
        .output-row {
          display: flex;
          flex-wrap: wrap;
          justify-content: space-between;
          align-items: baseline;
          gap: 0 8px;
        }

        .output-meta {
          font-size: 0.8125rem;
        }

        .output-list {
          margin-bottom: -11px;
        }

        .nav-wrap {
          margin-top: 6px;
        }

        .nav {
          gap: 4px;
          margin: 0 -12px;
          padding: 0 4px;
        }

        .section-title {
          font-size: 1.5rem;
        }

        .md-table th,
        .md-table td {
          padding: 10px 10px 10px 0;
          font-size: 0.875rem;
        }

        .md-table thead th {
          white-space: normal;
        }

        .table-wrap + p:not(.more-link),
        .table-wrap + .detail-list {
          margin-top: 14px;
        }

        /* Tables with three or more columns become one block per row: the first cell, then the others on one line. */
        .md-table-stack thead {
          position: absolute;
          width: 1px;
          height: 1px;
          overflow: hidden;
          clip: rect(0 0 0 0);
          white-space: nowrap;
        }

        .md-table-stack,
        .md-table-stack tbody {
          display: block;
        }

        .md-table-stack tr {
          display: flex;
          flex-wrap: wrap;
          gap: 0 0.25em;
          padding: 10px 0;
          border-top: 1px solid var(--line);
        }

        .md-table-stack tbody th,
        .md-table-stack td {
          padding: 1px 0;
          border-top: 0;
          text-align: left !important;
          white-space: normal;
        }

        .md-table-stack tbody th {
          flex: 1 0 100%;
          width: auto;
          font-size: 1rem;
        }

        .md-table-stack td:not(:last-child)::after {
          content: "\\00a0\\00b7";
          color: var(--muted);
        }

        .footer,
        .footer > span {
          display: block;
        }
      }

      /* Screen only: on paper these can push a line onto the next page. */
      @media screen {
        .hero-intro p {
          text-wrap: balance;
        }

        .section-body p,
        .section-body li,
        .md-table td {
          text-wrap: pretty;
        }
      }

      /* The theme's cross-fade. The page ignores clicks while it runs, so it is short. */
      ::view-transition-group(root) {
        animation-duration: 120ms;
      }

      /* High contrast drops author backgrounds; these mark where the reader is. */
      @media (forced-colors: active) {
        .nav::after,
        .theme-tab::before {
          background: Highlight;
        }

        tr:target .cite-title,
        .badge-row:target strong,
        li[id^="work_"]:target strong {
          background: Mark;
          color: MarkText;
        }
      }

      @media (prefers-reduced-motion: reduce) {
        *, *::before, *::after {
          animation-duration: 0.01ms !important;
          animation-iteration-count: 1 !important;
          transition-duration: 0.01ms !important;
          scroll-behavior: auto !important;
        }
      }

      @page {
        margin: 14mm 15mm;
      }

      @media print {
        /* Paper is always light, whichever theme is on screen. */
        :root, :root[data-theme="dark"], :root:not([data-theme="light"]) {
          color-scheme: light;
          --bg: #fff;
          --surface: #fff;
          --ink: #000;
          --ink-2: #222;
          --muted: #555;
          --line: #ccc;
          --line-strong: #999;
          --line-ctl: #999;
          --accent: #888;
          --accent-text: #000;
        }

        *, *::before, *::after {
          animation: none !important;
          transition: none !important;
        }

        html, body {
          background: #fff;
        }

        body {
          font-size: 9.5pt;
        }

        .page {
          width: 100%;
          padding: 0;
        }

        /* The panel repeats what the sections list, and the nav and toggle do nothing on paper. */
        .hero-side, .nav-wrap, .theme-toggle, .signal, .theme-tabs, .theme-work, .copy {
          display: none;
        }

        .hero, .content-grid, .section-card.section-span-12, .themes, .js .theme-name {
          display: block;
        }

        .theme-panels {
          display: grid;
          grid-template-columns: 1fr 1fr;
          gap: 0 20pt;
        }

        .theme-name {
          margin: 5pt 0 0;
        }

        .theme-panel p {
          padding: 0;
        }

        :target * {
          background: none !important;
        }

        .hero-main, .section-card {
          padding: 0;
          border: 0;
          border-radius: 0;
          background: none;
        }

        .hero-title {
          padding: 0;
          font-size: 26pt;
          line-height: 1;
        }

        .hero-alt-name {
          margin-top: 4pt;
          font-size: 12pt;
        }

        .hero-role {
          margin-top: 8pt;
          font-size: 10.5pt;
        }

        .hero-intro {
          max-width: none;
          margin-top: 4pt;
        }

        .hero-intro p {
          font-size: 10.5pt;
        }

        .cta-row {
          display: block;
          padding-top: 5pt;
          font-size: 9pt;
        }

        .content-grid {
          margin-top: 7pt;
        }

        .section-card,
        .section-card.section-span-12,
        .section-card.section-span-7,
        .section-card.section-span-5 {
          margin: 0 0 6pt;
          padding-top: 6pt;
          border-top: 0.75pt solid #999;
        }

        .section-title {
          font-size: 13pt;
        }

        .section-body,
        .section-span-12 > .section-body {
          margin-top: 3pt;
          padding-top: 0;
        }

        .stack-grid li, .signal-grid li, .detail-list li, .timeline-item, .section-body .badge-row {
          padding: 2pt 0;
          border: 0;
        }

        .section-body p, .section-body li, .timeline-item > span {
          line-height: 1.4;
        }

        /* A clipped or scrolling box keeps Chrome from breaking a table well, or from holding a heading to it. */
        .table-wrap {
          overflow: visible;
        }

        .md-table-dated thead {
          display: none;
        }

        .detail-list + p,
        .table-wrap + p:not(.more-link),
        .table-wrap + .detail-list {
          margin: 0;
          padding: 2pt 0;
          border: 0;
        }

        .subheading {
          margin: 6pt 0 2pt;
        }

        .subheading, .theme-name {
          font-size: 10pt;
        }

        .section-body .more-link {
          margin-top: 4pt;
        }

        .md-table {
          line-height: 1.4;
        }

        .md-table th, .md-table td {
          padding: 2pt 8pt 2pt 0;
          border: 0;
        }

        .md-table thead th {
          padding-bottom: 2pt;
          border: 0;
        }

        .section-body a:not(.image-link):not(.link-card), .hero-intro a:not(.image-link), .footer a {
          margin: 0;
          padding: 0;
          text-decoration: none;
        }

        .link-card {
          padding: 0;
          background: none;
          color: #000;
        }

        .link-card span, .link-card small {
          color: #555;
        }

        a[href^="http"]::after {
          content: " (" attr(href) ")";
          font-size: 0.8em;
          font-weight: 400;
          color: #555;
          overflow-wrap: anywhere;
        }

        a.image-link::after {
          content: none;
        }

        /* Each profile link prints as its name and address on a line of its own. */
        a.button {
          display: block;
          min-height: 0;
          padding: 0;
          border: 0;
          background: none;
          color: #000;
          line-height: 1.4;
        }

        /* The closing line prints the address. */
        a.button[href^="mailto:"] {
          display: none;
        }

        a.button::after {
          content: "  " attr(href);
          font-size: 1em;
          font-weight: 400;
          color: #555;
        }

        .footer {
          display: block;
          margin: 8pt 0 0;
          padding-top: 6pt;
          border-top: 0.75pt solid #999;
          font-size: 8.5pt;
        }

        tr, li, .badge-row, img {
          page-break-inside: avoid;
          break-inside: avoid;
        }

        h1, h2, h3 {
          page-break-after: avoid;
          break-after: avoid;
        }
      }
    </style>
    <noscript><style>.theme-toggle{display:none}</style></noscript>
    <script>(function(){document.documentElement.classList.add('js');try{var t=localStorage.getItem('theme');if(t){document.documentElement.setAttribute('data-theme',t);var c=t==='dark'?'__THEME_COLOR_DARK__':'__THEME_COLOR_LIGHT__';document.querySelectorAll('meta[name=theme-color]').forEach(function(m){m.setAttribute('content',c);});}}catch(e){}})()</script>
    <script type="application/ld+json">__STRUCTURED_DATA__</script>
  </head>
  <body>
    <a class="skip-link" href="#profile_sections">Skip to profile sections</a>
    <div class="page">
    <main id="main_content">
      <section class="hero">
        <div class="hero-main">
          <button class="theme-toggle" id="theme_toggle" type="button" aria-label="Dark mode" aria-pressed="false">
            <svg class="theme-toggle-sun" aria-hidden="true" focusable="false" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>
            <svg class="theme-toggle-moon" aria-hidden="true" focusable="false" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>
          </button>
          <div class="hero-copy">
            <h1 class="hero-title">__TITLE____ALT_NAME_HTML__</h1>__ROLE_HTML____INTRO_HTML__
            <svg class="signal" aria-hidden="true" focusable="false" viewBox="0 0 600 40" preserveAspectRatio="none"><path d="M0 20H600"/></svg>
            <div class="cta-row">__CTA_HTML__</div>
          </div>
        </div>
        <section class="hero-side" aria-labelledby="outputs_title">
          <h2 id="outputs_title">__HERO_SIDE_HEADING__</h2>
          __METRIC_HTML____LATEST_HTML__
        </section>
      </section>

__NAV_SECTION__

__CONTENT_SECTION__
    </main>
    <p class="visually-hidden" id="page_status" role="status"></p>

      <footer class="footer">__FOOTER_CONTACT_HTML__
        <span>Built from the <a href="__REPO_URL__" target="_blank" rel="noreferrer">README on GitHub</a>.__BUILD_STAMP_HTML__</span>
      </footer>
    </div>
    <script>(function(){var b=document.getElementById('theme_toggle');if(!b)return;var r=document.documentElement;function dark(){var c=r.getAttribute('data-theme');return c==='dark'||(c!=='light'&&window.matchMedia('(prefers-color-scheme:dark)').matches);}function sync(){b.setAttribute('aria-pressed',dark()?'true':'false');}sync();var m=window.matchMedia('(prefers-color-scheme:dark)');if(m.addEventListener)m.addEventListener('change',sync);b.addEventListener('click',function(){var n=dark()?'light':'dark';function paint(){r.setAttribute('data-theme',n);document.querySelectorAll('meta[name=theme-color]').forEach(function(m){m.setAttribute('content',n==='dark'?'__THEME_COLOR_DARK__':'__THEME_COLOR_LIGHT__');});sync();}try{localStorage.setItem('theme',n);}catch(e){}if(document.startViewTransition&&!window.matchMedia('(prefers-reduced-motion:reduce)').matches)document.startViewTransition(paint).ready.catch(function(){});else paint();});})()</script>
    <script>__PAGE_SCRIPT__</script>
  </body>
</html>
"""


# The page's behaviour: section tracking, research tabs, copying citations and the hero line.
# With JavaScript off the page shows all content in place.
PAGE_SCRIPT = """
(function () {
  var still = window.matchMedia('(prefers-reduced-motion:reduce)');
  function all(selector, root) { return [].slice.call((root || document).querySelectorAll(selector)); }

  // Research areas: tabs with arrow keys.
  all('[role=tablist]').forEach(function (list) {
    var tabs = all('[role=tab]', list);
    function open(tab) {
      var top = tab.getBoundingClientRect().top, shown;
      tabs.forEach(function (t) {
        var on = t === tab;
        t.setAttribute('aria-selected', on);
        t.tabIndex = on ? 0 : -1;
        var panel = document.getElementById(t.getAttribute('aria-controls'));
        panel.classList.toggle('is-open', on);
        if (on) shown = panel;
      });
      // On phones areas open under their names. A longer one may have closed above this name,
      // so keep the name where it was tapped, then bring in what opened if it is off the screen.
      window.scrollBy({ top: tab.getBoundingClientRect().top - top, behavior: 'instant' });
      tab.scrollIntoView({ block: 'nearest', behavior: 'instant' });
      if (shown.getBoundingClientRect().top >= tab.getBoundingClientRect().bottom - 1) shown.scrollIntoView({ block: 'nearest' });
    }
    tabs.forEach(function (tab, i) {
      tab.addEventListener('click', function () { open(tab); });
      tab.addEventListener('keydown', function (e) {
        var step = { ArrowDown: i + 1, ArrowRight: i + 1, ArrowUp: i - 1, ArrowLeft: i - 1, Home: 0, End: -1 }[e.key];
        if (step === undefined || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
        e.preventDefault();
        var next = tabs[(step + tabs.length) % tabs.length];
        next.focus({ preventScroll: true });
        open(next);
      });
    });
  });

  // Section links: mark the section being read.
  var nav = document.querySelector('.nav');
  if (nav) {
    var links = all('a', nav).filter(function (a) { return document.getElementById(a.hash.slice(1)); });
    var targets = links.map(function (a) { return document.getElementById(a.hash.slice(1)); });
    var current = null, goal = null, landed = false, waiting = false;
    var mark = function (link) {
      if (link !== current) {
        if (current) current.removeAttribute('aria-current');
        current = link;
        if (link) {
          link.setAttribute('aria-current', 'true');
          center(link, still.matches ? 'auto' : 'smooth');
        }
      }
      nav.style.setProperty('--x', (link ? link.offsetLeft : 0) + 'px');
      nav.style.setProperty('--w', link ? (link.offsetWidth - 16) / 100 : 0);
    };
    var center = function (link, how) { nav.scrollTo({ left: link.offsetLeft - (nav.clientWidth - link.offsetWidth) / 2, behavior: how }); };
    var track = function () {
      waiting = false;
      var tops = targets.map(function (target) { return target.getBoundingClientRect().top; });
      var most = document.documentElement.scrollHeight - window.innerHeight, left = most - window.scrollY;
      // The reading line sits just under the bar. Where the page ends before the last section
      // reaches it, the line moves down to meet that section over the final stretch.
      var line = 140, short = tops[tops.length - 1] - line - left, found = -1, top = 0;
      if (short > 0 && most > 0) line += short * Math.max(0, 1 - left / Math.min(short, most));
      // Side-by-side cards share a top edge: the first one counts.
      tops.forEach(function (y, i) { if (y <= line + 4 && (found < 0 || y > top + 4)) { found = i; top = y; } });
      // A link names its own section for as long as the page stays where the link led.
      if (goal) {
        var rest = goal.getBoundingClientRect().top - 60 - parseFloat(getComputedStyle(goal).scrollMarginTop);
        if (Math.abs(Math.min(rest, left)) < 3) {
          landed = true;
          targets.forEach(function (target, i) { if (target.contains(goal)) found = i; });
        } else if (landed) goal = null;
      }
      mark(found < 0 ? null : links[found]);
    };
    var ask = function () { if (!waiting) { waiting = true; requestAnimationFrame(track); } };
    var aim = function () { goal = document.getElementById(decodeURIComponent(location.hash.slice(1))); landed = false; ask(); };
    document.addEventListener('click', function (e) { if (e.target.closest('a[href^="#"]')) setTimeout(aim); });
    // From the keyboard, a link cut off at the edge comes into view. Not on a press: it would move from under the pointer.
    nav.addEventListener('focusin', function (e) { if (e.target.matches(':focus-visible')) center(e.target, 'auto'); });
    window.addEventListener('hashchange', aim);
    window.addEventListener('scroll', ask, { passive: true });
    window.addEventListener('resize', ask);
    if (document.fonts) document.fonts.ready.then(ask);
    aim();
  }

  // Copy a reference.
  var status = document.getElementById('page_status');
  all('.copy').forEach(function (button) {
    var label = button.textContent, timer;
    function say(text) {
      // Hold the width, or the shorter word could move to the line above.
      button.style.minWidth = button.getBoundingClientRect().width + 'px';
      button.textContent = text;
      status.textContent = text;
      clearTimeout(timer);
      timer = setTimeout(function () { button.textContent = label; status.textContent = ''; }, 2000);
    }
    // For browsers that refuse the clipboard API, such as some in-app ones.
    function byHand() {
      var box = document.createElement('textarea'), done = false;
      box.value = button.dataset.copy;
      box.style.cssText = 'position:fixed;top:0;opacity:0;font-size:16px';
      document.body.appendChild(box);
      box.select();
      try { done = document.execCommand('copy'); } catch (e) {}
      box.remove();
      button.focus({ preventScroll: true });
      say(done ? 'Copied' : 'Copy failed');
    }
    button.addEventListener('click', function () {
      if (navigator.clipboard) navigator.clipboard.writeText(button.dataset.copy).then(function () { say('Copied'); }, byHand);
      else byHand();
    });
  });

  // The hero line: a string fixed at both ends, struck by the pointer. The wave runs out,
  // reflects at the ends and dies away, as an impact echo does.
  var svg = document.querySelector('.signal');
  if (!svg || !window.requestAnimationFrame) return;
  var path = svg.querySelector('path'), N = 120, y = [], v = [], running = false, last = 0;
  for (var i = 0; i <= N; i++) { y.push(0); v.push(0); }
  function draw() {
    var d = '';
    for (var i = 0; i <= N; i++) d += (i ? 'L' : 'M') + i * 600 / N + ' ' + (20 + Math.max(-18, Math.min(18, y[i]))).toFixed(1);
    path.setAttribute('d', d);
  }
  function frame(now) {
    var steps = Math.min(6, Math.max(1, Math.round((now - last) / 5))), energy = 0, i;
    last = now;
    while (steps--) {
      for (i = 1; i < N; i++) v[i] = (v[i] + 0.35 * (y[i - 1] + y[i + 1] - 2 * y[i])) * 0.984;
      for (i = 1; i < N; i++) y[i] += v[i];
    }
    for (i = 1; i < N; i++) energy = Math.max(energy, Math.abs(y[i]), Math.abs(v[i]));
    if (energy < 0.08) { for (i = 0; i <= N; i++) y[i] = v[i] = 0; running = false; } else requestAnimationFrame(frame);
    draw();
  }
  function strike(at, force) {
    if (still.matches) return;
    for (var i = 1; i < N; i++) { var d = (i - at * N) / 3; y[i] += force * Math.exp(-d * d); }
    if (!running) { running = true; last = performance.now(); requestAnimationFrame(frame); }
  }
  function place(e) { var box = svg.getBoundingClientRect(); return (e.clientX - box.left) / box.width; }
  var before = null;
  svg.addEventListener('pointerdown', function (e) { strike(place(e), 16); });
  svg.addEventListener('pointermove', function (e) {
    var box = svg.getBoundingClientRect(), side = e.clientY < box.top + box.height / 2 ? 1 : -1;
    if (before !== null && side !== before) strike(place(e), 12 * before);
    before = side;
  });
  svg.addEventListener('pointerleave', function () { before = null; });
  setTimeout(function () { strike(0.12, 14); }, 500);
})();
"""


def minify_css(css: str) -> str:
    """Remove comments and layout whitespace from a stylesheet without changing what it means.

    Spaces are only removed next to braces, semicolons, commas and after colons,
    so descendant selectors, calc() operators and quoted strings are unaffected.
    """
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    css = re.sub(r"\s+", " ", css)
    css = re.sub(r"\s*([{};,])\s*", r"\1", css)
    css = re.sub(r":\s+", ":", css)
    css = css.replace(";}", "}")
    return css.strip()


def _minify_template_style(template: str) -> str:
    start = template.index("<style>") + len("<style>")
    end = template.index("</style>", start)
    return template[:start] + minify_css(template[start:end]) + template[end:]


HTML_TEMPLATE = _minify_template_style(HTML_TEMPLATE)


def heading_has(heading: str, tokens: tuple[str, ...]) -> bool:
    """True if a token starts a word in the lower-cased heading.

    Plain substring tests misfire on short tokens: "ip" is inside "Fellowships" and
    "work" is inside "Network". Tokens of three letters or fewer must be whole words.
    """
    for token in tokens:
        pattern = r"(?<![a-z0-9])" + re.escape(token)
        if len(token) <= 3:
            pattern += r"(?![a-z0-9])"
        if re.search(pattern, heading):
            return True
    return False


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "section"


def strip_markdown(text: str) -> str:
    output = LINKED_IMAGE_RE.sub(lambda match: match.group(1), text)
    output = IMAGE_RE.sub(lambda match: match.group(1), output)
    output = INLINE_LINK_RE.sub(lambda match: match.group(1), output)
    output = re.sub(r"`([^`]+)`", r"\1", output)
    output = re.sub(r"\*\*(.+?)\*\*", r"\1", output)
    output = re.sub(r"(?<![A-Za-z0-9])__(.+?)__(?![A-Za-z0-9])", r"\1", output)
    output = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1", output)
    output = re.sub(r"(?<![A-Za-z0-9_])_([^_\n]+)_(?![A-Za-z0-9_])", r"\1", output)
    return " ".join(output.split())


def is_media_only_text(text: str) -> bool:
    stripped = LINKED_IMAGE_RE.sub("", text)
    stripped = IMAGE_RE.sub("", stripped)
    return not stripped.strip()


def classify_image_kind(src: str, alt: str) -> str:
    lower_src = src.lower()
    lower_alt = alt.lower()
    if "shields.io" in lower_src:
        return "badge"
    if "github-readme-stats" in lower_src or "streak-stats" in lower_src:
        return "stats"
    if "snake" in lower_src or "snake" in lower_alt:
        return "snake"
    if "banner" in lower_src or "banner" in lower_alt:
        return "banner"
    return "content"


def collect_media_kinds(text: str) -> list[str]:
    kinds: list[str] = []

    def collect_linked(match: re.Match[str]) -> str:
        kinds.append(classify_image_kind(match.group(2), match.group(1)))
        return " "

    intermediate = LINKED_IMAGE_RE.sub(collect_linked, text)

    def collect_image(match: re.Match[str]) -> str:
        kinds.append(classify_image_kind(match.group(2), match.group(1)))
        return " "

    IMAGE_RE.sub(collect_image, intermediate)
    return kinds


def media_group_class(text: str) -> str:
    kinds = collect_media_kinds(text)
    classes = ["media-group"]
    if kinds and all(kind == "badge" for kind in kinds):
        classes.append("media-group-badges")
    elif "stats" in kinds:
        classes.append("media-group-stats")
    elif "banner" in kinds:
        classes.append("media-group-banner")
    elif "snake" in kinds:
        classes.append("media-group-snake")
    return " ".join(classes)


def truncate(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    if limit <= 3:
        return cleaned[:limit]
    cut = cleaned[: limit - 3]
    # Prefer ending on a whole word, unless that would drop most of the text.
    if cleaned[limit - 3] != " " and " " in cut:
        word_cut = cut.rsplit(" ", 1)[0]
        if len(word_cut) >= (limit - 3) * 0.6:
            cut = word_cut
    return cut.rstrip(" ,;:.") + "..."


def parse_blocks(lines: list[str]) -> list[Block]:
    blocks: list[Block] = []
    paragraph: list[str] = []
    bullets: list[str] = []
    ordered: list[str] = []
    quote: list[str] = []
    html_block: list[str] = []
    table_rows: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            blocks.append(Block(kind="paragraph", items=[" ".join(paragraph)]))
            paragraph.clear()

    def flush_bullets() -> None:
        if bullets:
            blocks.append(Block(kind="list", items=bullets.copy()))
            bullets.clear()

    def flush_ordered() -> None:
        if ordered:
            blocks.append(Block(kind="ordered_list", items=ordered.copy()))
            ordered.clear()

    def flush_quote() -> None:
        if quote:
            blocks.append(Block(kind="quote", items=[" ".join(quote)]))
            quote.clear()

    def flush_html() -> None:
        if html_block:
            blocks.append(Block(kind="html", items=["\n".join(html_block)]))
            html_block.clear()

    def flush_table() -> None:
        if table_rows:
            rows = [r.strip().strip("|").split("|") for r in table_rows]
            rows = [[c.strip() for c in r] for r in rows]
            header = rows[0] if rows else []
            aligns: list[str] = []
            if len(rows) > 1:
                for cell in rows[1]:
                    cell = cell.strip()
                    if cell.startswith(":") and cell.endswith(":"):
                        aligns.append("center")
                    elif cell.endswith(":"):
                        aligns.append("right")
                    else:
                        aligns.append("left")
            data = [r for i, r in enumerate(rows) if i >= 2] if len(rows) > 1 else []

            # A first column of nothing but years makes the table a dated list: the
            # year is a key column on the left edge and each entry's title stands out.
            dated = bool(data) and all(
                row and YEAR_CELL_RE.match(strip_markdown(row[0]).strip()) for row in data
            )

            def align_attr(col_idx: int) -> str:
                if dated and col_idx == 0:
                    return ""
                if col_idx < len(aligns) and aligns[col_idx] != "left":
                    return f' style="text-align:{aligns[col_idx]}"'
                return ""

            # Tables with three or more columns stack into labeled rows on phones.
            stack = len(header) >= 3
            labels = [html.escape(strip_markdown(c).strip(), quote=True) for c in header]

            def label_attr(col_idx: int) -> str:
                if stack and col_idx < len(labels) and labels[col_idx]:
                    return f' data-label="{labels[col_idx]}"'
                return ""

            head_html = "".join(
                f'<th scope="col"{align_attr(i)}>{render_inline(c)}</th>'
                for i, c in enumerate(header)
            )
            body_html = "".join(
                f"<tr{id_attr(r[1]) if dated and len(r) > 1 and QUOTED_TITLE_RE.search(r[1]) else ''}>"
                + "".join(
                    (f'<th scope="row"{align_attr(i)}{label_attr(i)}>{render_inline(c)}</th>'
                     if i == 0 else
                     f"<td{align_attr(i)}{label_attr(i)}>"
                     f"{add_link_context(render_cited(c) if dated else render_inline(c), c)}"
                     f"{copy_button(r[0], c) if dated else ''}</td>")
                    for i, c in enumerate(r)
                )
                + "</tr>"
                for r in data
            )
            blocks.append(Block(
                kind="html",
                items=[
                    f'<div class="table-wrap"><table class="md-table{" md-table-stack" if stack else ""}'
                    f'{" md-table-dated" if dated else ""}"><thead><tr>{head_html}</tr></thead>'
                    f"<tbody>{body_html}</tbody></table></div>"
                ],
                table_data=[header, *data],
            ))
            table_rows.clear()

    def flush_all() -> None:
        flush_paragraph()
        flush_bullets()
        flush_ordered()
        flush_quote()
        flush_html()
        flush_table()

    for line in [*lines, ""]:
        stripped = line.strip()
        if stripped in HORIZONTAL_RULES:
            flush_all()
            continue
        if not stripped:
            flush_all()
            continue
        if stripped.startswith("### "):
            flush_all()
            blocks.append(Block(kind="subheading", items=[stripped[4:].strip()]))
            continue
        if stripped.startswith("> "):
            flush_paragraph()
            flush_bullets()
            flush_ordered()
            flush_html()
            quote.append(stripped[2:].strip())
            continue
        if stripped.startswith(("- ", "* ")):
            flush_paragraph()
            flush_ordered()
            flush_quote()
            flush_html()
            bullets.append(stripped[2:].strip())
            continue
        ordered_match = ORDERED_ITEM_RE.match(stripped)
        if ordered_match:
            flush_paragraph()
            flush_bullets()
            flush_quote()
            flush_html()
            ordered.append(ordered_match.group("item").strip())
            continue

        if stripped.startswith("|") and "|" in stripped[1:]:
            flush_paragraph()
            flush_bullets()
            flush_ordered()
            flush_quote()
            flush_html()
            table_rows.append(stripped)
            continue

        flush_table()

        if stripped.startswith("<"):
            flush_paragraph()
            flush_bullets()
            flush_ordered()
            flush_quote()
            html_block.append(stripped)
            continue

        # A line that starts nothing new continues an open list item, as on GitHub.
        open_list = bullets or ordered
        if open_list:
            open_list[-1] += f" {stripped}"
            continue

        flush_quote()
        flush_html()
        paragraph.append(stripped)

    return blocks


# "# Sang Min Lee (\uc774\uc0c1\ubbfc)": the name in parentheses is another form of the
# name, shown beside it on the site and listed as alternateName.
TITLE_ALT_RE = re.compile(r"^(?P<name>[^()]+?)\s*\((?P<alt>[^()]+)\)$")
HANGUL_RE = re.compile(r"[\uac00-\ud7a3]")


def parse_profile(markdown: str) -> Profile:
    lines = [line.rstrip() for line in markdown.strip().splitlines()]
    title = "Profile"
    alternate_name = ""
    body_start = 0

    for index, line in enumerate(lines):
        if line.startswith("# "):
            title = line[2:].strip()
            match = TITLE_ALT_RE.match(title)
            if match:
                title, alternate_name = match.group("name").strip(), match.group("alt").strip()
            body_start = index + 1
            break

    # A wrapper such as <div align="center"> that opens before the title is dropped
    # together with the title line, so its closing tag has to go too. Otherwise a
    # stray </div> reaches the page and closes the hero markup early.
    body_lines = lines[body_start:]
    for line in lines[: max(body_start - 1, 0)]:
        opener = WRAPPER_OPEN_RE.match(line.strip())
        if not opener:
            continue
        closer = f"</{opener.group(1).lower()}>"
        for index, candidate in enumerate(body_lines):
            if candidate.startswith("## "):
                break
            if candidate.strip().lower() == closer:
                del body_lines[index]
                break

    intro_lines: list[str] = []
    sections: list[Section] = []
    current_heading: str | None = None
    current_lines: list[str] = []
    # The page's own ids contain an underscore, which slugify never writes, so no heading can take one.
    used_anchors: set[str] = set()

    def next_anchor(heading: str) -> str:
        base = slugify(heading)
        anchor = base
        suffix = 2
        while anchor in used_anchors:
            anchor = f"{base}-{suffix}"
            suffix += 1
        used_anchors.add(anchor)
        return anchor

    def flush() -> None:
        nonlocal current_lines
        if current_heading is None:
            intro_lines.extend(current_lines)
        else:
            blocks = parse_blocks(current_lines)
            if blocks:
                sections.append(
                    Section(
                        heading=current_heading,
                        anchor=next_anchor(current_heading),
                        blocks=blocks,
                    )
                )
        current_lines = []

    for line in body_lines:
        if line.startswith("## "):
            flush()
            current_heading = line[3:].strip()
            continue
        current_lines.append(line)

    # Whatever follows the last horizontal rule of the last section is the README's
    # closing footer (for example a contact line), not part of that section.
    footer_lines: list[str] = []
    if current_heading is not None:
        rules = [index for index, line in enumerate(current_lines) if line.strip() in HORIZONTAL_RULES]
        if rules:
            last_rule = rules[-1]
            tail = current_lines[last_rule + 1:]
            if any(line.strip() for line in tail) and any(line.strip() for line in current_lines[:last_rule]):
                footer_lines = tail
                current_lines = current_lines[:last_rule]
    flush()

    # On GitHub the README links to this site. On the site that would be a link to itself.
    intro_blocks = [
        block
        for block in parse_blocks(intro_lines)
        if not (
            block.kind == "paragraph"
            and (link := INLINE_LINK_RE.fullmatch(block.items[0].strip()))
            and normalize_href(link.group(2)) == PAGES_URL
        )
    ]
    intro = [
        block.items[0]
        for block in intro_blocks
        if block.kind == "paragraph" and not is_media_only_text(block.items[0])
    ]
    return Profile(
        title=title,
        intro=intro,
        intro_blocks=intro_blocks,
        sections=sections,
        footer_blocks=parse_blocks(footer_lines),
        alternate_name=alternate_name,
    )


def normalize_href(target: str) -> str:
    stripped = target.strip()
    if stripped.startswith(("http://", "https://", "mailto:")):
        return stripped
    if "@" in stripped and " " not in stripped:
        return f"mailto:{stripped}"
    return stripped


def is_safe_href(href: str) -> bool:
    """Reject script-bearing schemes such as javascript: and data: in link targets."""
    scheme = URL_SCHEME_RE.match(href.strip())
    return scheme is None or scheme.group(1).lower() in SAFE_URL_SCHEMES


def parse_link_item(item: str) -> Link | None:
    markdown_match = INLINE_LINK_RE.fullmatch(item.strip())
    if markdown_match:
        label, target = markdown_match.groups()
        return Link(label=label, href=normalize_href(target))

    match = LINK_ITEM_RE.match(item)
    if match:
        return Link(
            label=match.group("label").strip(),
            href=normalize_href(match.group("target").strip()),
        )

    href = normalize_href(item)
    if href.startswith(("http://", "https://", "mailto:")):
        label = href.removeprefix("mailto:").split("/")[-1] or "Link"
        return Link(label=label, href=href)
    return None


def is_link_section(section: Section) -> bool:
    heading = section.heading.lower()
    return heading_has(heading, ("link", "contact", "connect"))


def extract_links(profile: Profile) -> list[Link]:
    links: list[Link] = []
    seen: set[str] = set()

    def add(link: Link | None) -> None:
        if link and link.href not in seen:
            seen.add(link.href)
            links.append(link)

    for block in profile.intro_blocks:
        for item in block.items:
            for match in LINKED_IMAGE_RE.finditer(item):
                alt, _src, target = match.groups()
                add(Link(label=strip_markdown(alt).strip() or "Link", href=normalize_href(target)))

    for section in profile.sections:
        if not is_link_section(section):
            continue
        for block in section.blocks:
            if block.kind not in {"list", "ordered_list"}:
                continue
            for item in block.items:
                add(parse_link_item(item))
    return links


def build_cta_priority(label: str) -> tuple[int, str]:
    lower = label.lower()
    priority = [
        "profile",
        "site",
        "homepage",
        "portfolio",
        "cv",
        "github",
        "scholar",
        "linkedin",
        "orcid",
        "email",
    ]
    for index, token in enumerate(priority):
        if token in lower:
            return index, lower
    return len(priority), lower


def is_profile_site(link: Link) -> bool:
    """The badge that lint requires, whose link is the person's homepage."""
    return link.label.strip().lower() == "profile site"


def pick_primary_url(links: list[Link]) -> str:
    for link in links:
        if is_profile_site(link) and link.href.startswith("http"):
            return link.href
    preferred_tokens = ("profile", "site", "homepage", "portfolio")
    for link in links:
        lower = link.label.lower()
        if any(token in lower for token in preferred_tokens) and link.href.startswith("http"):
            return link.href
    for link in links:
        if link.href.startswith("http"):
            return link.href
    return SITE_URL


def describe_link(href: str) -> str:
    if href.startswith("mailto:"):
        return href.removeprefix("mailto:")
    return href.removeprefix("https://").removeprefix("http://").rstrip("/")


NEWS_HEADING_TOKENS = ("highlight", "news", "update")


def collect_focus_items(profile: Profile, limit: int = 6) -> list[str]:
    keyword_groups = (
        ("research area", "research areas", "focus", "theme", "interest", "expertise"),
        ("collaboration", "approach", "services"),
        ("research",),
    )

    for keywords in keyword_groups:
        items: list[str] = []
        for section in profile.sections:
            heading = section.heading.lower()
            if not heading_has(heading, keywords):
                continue
            for block in section.blocks:
                if block.kind in {"list", "ordered_list"}:
                    items.extend(block.items)
        if items:
            return items[:limit]

    for section in profile.sections:
        if is_link_section(section) or heading_has(section.heading.lower(), NEWS_HEADING_TOKENS):
            continue
        for block in section.blocks:
            if block.kind in {"list", "ordered_list"}:
                return block.items[:limit]
    return []


def compact_tag(text: str, limit: int = 44) -> str:
    cleaned = strip_markdown(text).strip().rstrip(".")
    if len(cleaned) <= limit:
        return cleaned

    for delimiter in (";", ",", ":", " with ", " under ", " using ", " tailored to "):
        if delimiter not in cleaned:
            continue
        candidate = cleaned.split(delimiter, 1)[0].strip()
        if 12 <= len(candidate) <= limit:
            return candidate

    words = cleaned.split()
    for word_limit in (7, 6, 5):
        candidate = " ".join(words[:word_limit]).strip()
        if len(candidate) >= 18:
            return truncate(candidate, limit)

    return truncate(cleaned, limit)


def extract_tags(profile: Profile, limit: int = 5) -> list[str]:
    tags: list[str] = []
    for item in collect_focus_items(profile, limit=limit + 2):
        compacted = compact_tag(item)
        if compacted and compacted not in tags:
            tags.append(compacted)
        if len(tags) >= limit:
            break
    return tags


DESCRIPTION_LIMIT = 220


# A clause before a colon that cannot end a sentence: it spans sentences, opens
# a parenthesis, or stops at the word that introduces the list.
OPEN_CLAUSE_RE = re.compile(r"[.!?]\s|\(|\b(?:include|includes|including|are|is|as|following)$", re.IGNORECASE)


def summarize_description(profile: Profile, tags: list[str]) -> str:
    """The meta description: whole intro paragraphs, never cut mid-sentence.

    Search results and link previews shorten long text themselves, so a
    complete sentence reads better than one this page already cut with "...".
    Paragraphs are kept while they fit; the first one that does not fit keeps
    its opening clause (text before ": ") when that reads as a sentence. Only a
    first paragraph with no such clause is truncated.
    """
    cleaned: list[str] = []
    for paragraph in profile.intro:
        text = strip_markdown(paragraph).replace(" | ", " \u00b7 ").strip()
        if not text:
            continue
        if text[-1] not in ".!?":
            text += "."
        cleaned.append(text)
    if not cleaned:
        if tags:
            return f"{profile.title} profile. Focus areas include {', '.join(tags[:3])}."
        return f"{profile.title} profile."
    summary = ""
    for text in cleaned:
        candidate = f"{summary} {text}".strip()
        if len(candidate) > DESCRIPTION_LIMIT:
            head, separator, _ = text.partition(": ")
            opening = f"{summary} {head.rstrip('.')}.".strip()
            if separator and not OPEN_CLAUSE_RE.search(head) and len(opening) <= DESCRIPTION_LIMIT:
                summary = opening
            elif not summary:
                summary = truncate(text, DESCRIPTION_LIMIT)
            break
        summary = candidate
    return summary


def build_keywords(profile: Profile, tags: list[str]) -> str:
    seen: set[str] = set()
    ordered: list[str] = []
    for candidate in [profile.title, *tags]:
        cleaned = strip_markdown(candidate).strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        ordered.append(cleaned)
        if len(ordered) >= 12:
            break
    return ", ".join(ordered)


def section_variant(section: Section) -> str:
    """The card layout for a section.

    "links" and "timeline" can only draw lists, so a section also needs the
    right content for them; anything else keeps its blocks in "story".
    """
    if section.themes:
        return "themes"
    heading = section.heading.lower()
    has_list = any(block.kind in {"list", "ordered_list"} for block in section.blocks)
    only_lists = has_list and all(block.kind in {"list", "ordered_list"} for block in section.blocks)
    if is_link_section(section) and only_lists and all(
        parse_link_item(item) for block in section.blocks for item in block.items
    ):
        return "links"
    if has_list and not any(block.kind == "html" for block in section.blocks):
        if any(block.kind == "ordered_list" for block in section.blocks):
            return "timeline"
        if heading_has(heading, ("timeline", "experience", "journey", "selected", "featured", "work")):
            return "timeline"
    if heading_has(heading, ("research", "focus", "theme", "interest", "expertise")):
        return "focus"
    if heading_has(heading, ("collaboration", "services", "approach", "offer")):
        return "collaboration"
    if only_lists:
        return "stack"
    return "story"


def section_has_media(section: Section) -> bool:
    return any(
        block.kind == "paragraph" and any(is_media_only_text(item) for item in block.items)
        for block in section.blocks
    )


def section_span(section: Section) -> str:
    if section_has_media(section):
        return "section-span-12"
    variant = section_variant(section)
    if variant in {"links", "timeline", "themes"}:
        return "section-span-12"
    if variant == "focus":
        return "section-span-5"
    if variant == "collaboration":
        return "section-span-7"
    if variant == "story":
        return "section-span-7"
    return "section-span-6"


def section_item_count(section: Section) -> int:
    count = 0
    for block in section.blocks:
        if block.kind in {"list", "ordered_list"}:
            count += len(block.items)
        elif block.table_data and len(block.table_data) > 1:
            count += len(block.table_data) - 1
    if count == 0:
        for block in section.blocks:
            if block.kind == "paragraph" and block.items:
                if not is_media_only_text(block.items[0]):
                    count += 1
    return count


def count_intro_badges(profile: Profile) -> int:
    count = 0
    for block in profile.intro_blocks:
        for item in block.items:
            count += len(LINKED_IMAGE_RE.findall(item))
    return count


def count_items_for_sections(profile: Profile, keywords: tuple[str, ...]) -> int:
    count = 0
    for section in profile.sections:
        heading = section.heading.lower()
        if heading_has(heading, keywords):
            count += section_item_count(section)
    return count


METRIC_DETAIL_MAX_CHARS = 36


def summarize_names(names: list[str], max_chars: int = METRIC_DETAIL_MAX_CHARS) -> str:
    """Join names and fold the overflow into '+N more' so SVG text stays inside its card."""
    shown: list[str] = []
    for index, name in enumerate(names):
        remaining = len(names) - index - 1
        candidate = ", ".join([*shown, name]) + (f" +{remaining} more" if remaining else "")
        if shown and len(candidate) > max_chars:
            break
        shown.append(name)
    hidden = len(names) - len(shown)
    return ", ".join(shown) + (f" +{hidden} more" if hidden else ".")


def build_metric_cards(profile: Profile, links: list[Link], tags: list[str]) -> list[MetricCard]:
    output_keywords = ("publication", "paper", "patent", "output")
    selected_outputs = count_items_for_sections(profile, output_keywords)
    external_links = sum(1 for link in links if link.href.startswith("http"))
    intro_badges = count_intro_badges(profile)
    public_links = max(external_links, intro_badges)

    if tags:
        research_themes_detail = summarize_names(tags)
    else:
        research_themes_detail = "Focus areas drawn from the profile."

    output_section_names = [
        section.heading
        for section in profile.sections
        if heading_has(section.heading.lower(), output_keywords)
    ]
    if output_section_names:
        selected_outputs_detail = ", ".join(output_section_names) + "."
    else:
        selected_outputs_detail = "Highlighted outputs from the profile."

    link_labels = [link.label for link in links[:5]]
    if link_labels:
        public_links_detail = summarize_names(link_labels)
    else:
        public_links_detail = "Direct contact and profile endpoints."

    return [
        MetricCard(
            value=str(max(len(tags), 1)),
            label="Research Themes",
            detail=research_themes_detail,
        ),
        MetricCard(
            value=str(max(selected_outputs, 1)),
            label="Selected Outputs",
            detail=selected_outputs_detail,
        ),
        MetricCard(
            value=str(max(public_links, 1)),
            label="Public Links",
            detail=public_links_detail,
        ),
    ]


YEAR_CELL_RE = re.compile(r"^(\d{4})$")
PUBLICATION_HEADING_TOKENS = ("publication", "paper")
PATENT_HEADING_TOKENS = ("patent",)
OUTPUT_METRIC_LIMIT = 3


def year_span(years: list[int]) -> str:
    if not years:
        return ""
    low, high = min(years), max(years)
    return str(low) if low == high else f"{low}-{high}"


def build_output_metrics(profile: Profile) -> list[MetricCard]:
    """Counts of what the profile lists: one card per publication table, then patents.

    A publication section split into "### Journal Articles" and "### Selected
    Conference Papers" gives one card each, with the span of years in its Year
    column. "Selected" moves from the label to that line ("Selected, 2022-2026"),
    so a partial list is not presented as a total. Patents count their
    paragraphs and read years from the Granted_YYYY badges. Each card also
    carries the page's wording of the same facts ("3 selected, 2022-2026") and
    the anchor of the table or section it counts.
    """
    cards: list[MetricCard] = []
    for section in profile.sections:
        heading = section.heading.lower()
        if heading_has(heading, PUBLICATION_HEADING_TOKENS):
            label = section.heading
            anchor = section.anchor
            for block in section.blocks:
                if block.kind == "subheading":
                    label = block.items[0]
                    # The id render_blocks gives this subheading.
                    anchor = f"{section.anchor}-{slugify(label)}"
                    continue
                if not block.table_data or len(block.table_data) < 2:
                    continue
                rows = block.table_data[1:]
                years = [
                    int(cell)
                    for row in rows
                    for cell in (strip_markdown(row[0]).strip(),)
                    if YEAR_CELL_RE.match(cell)
                ]
                full_name = strip_markdown(label).strip()
                name = re.sub(r"^selected\s+", "", full_name, flags=re.IGNORECASE)
                qualifier = "Selected" if name != full_name else ""
                detail = ", ".join(part for part in (qualifier, year_span(years)) if part)
                counted = f"{len(rows)} selected" if qualifier else f"{len(rows)} listed"
                cards.append(MetricCard(
                    value=str(len(rows)),
                    label=name,
                    detail=detail,
                    href=f"#{anchor}",
                    note=", ".join(part for part in (counted, year_span(years)) if part),
                ))
        elif heading_has(heading, PATENT_HEADING_TOKENS):
            count = section_item_count(section)
            if not count:
                continue
            years = [
                int(year)
                for block in section.blocks
                for item in block.items
                for year in PATENT_BADGE_YEAR_RE.findall(item)
            ]
            span = year_span(years)
            cards.append(MetricCard(
                value=str(count),
                label=section.heading if count > 1 else section.heading.rstrip("s"),
                detail=f"Granted {span}" if span else "",
                href=f"#{section.anchor}",
                note=f"{count} granted, {span}" if span else f"{count} listed",
            ))
    return cards[:OUTPUT_METRIC_LIMIT]


def latest_news_item(profile: Profile) -> str | None:
    """The first News item, which the README keeps newest first."""
    for section in profile.sections:
        if heading_has(section.heading.lower(), NEWS_HEADING_TOKENS):
            for block in section.blocks:
                if block.kind in {"list", "ordered_list"} and block.items:
                    return block.items[0]
    return None


def collect_knows_about(profile: Profile, tags: list[str]) -> list[str]:
    topics: list[str] = []
    for candidate in tags:
        cleaned = strip_markdown(candidate).strip()
        if not cleaned or cleaned in topics:
            continue
        topics.append(cleaned)
        if len(topics) >= 12:
            break
    return topics


def render_anchor(href: str, label: str) -> str:
    safe_href = html.escape(href, quote=True)
    safe_label = html.escape(label)
    attrs = ' target="_blank" rel="noreferrer"' if href.startswith("http") else ""
    return f'<a href="{safe_href}"{attrs}>{safe_label}</a>'


YEAR_RANGE_RE = re.compile(r"(?<![\w-])((?:19|20)\d{2}-(?:19|20)\d{2})(?![\w-])")


# A pair of straight quotes around words; an inch mark such as 5" has no partner.
QUOTE_PAIR_RE = re.compile(r'(?<![\w"])"(?=\S)([^"]+)(?<=\S)"(?!\w)')


def escape_text(text: str) -> str:
    """Escape visible text, with curly quotes and year ranges such as 2021-2027 kept on one line."""
    text = QUOTE_PAIR_RE.sub("\u201c\\1\u201d", text)
    return YEAR_RANGE_RE.sub(r'<span class="nowrap">\1</span>', html.escape(text))


def autolink_plain_text(text: str) -> str:
    # In the display font a "|" between words reads as a capital I ("AI | Seoul"),
    # so show spaced pipes as the middle dot the page already uses as a separator.
    # The no-break space lets a line end after a separator but never start with one.
    text = text.replace(" | ", " \u00b7 ").replace(" \u00b7 ", "\u00a0\u00b7 ")
    parts: list[str] = []
    last_index = 0

    for match in AUTOLINK_RE.finditer(text):
        token = match.group(0)
        end = len(token)
        while end and token[end - 1] in ".,;:)":
            end -= 1
        linked = token[:end]
        trailing = token[end:]
        parts.append(escape_text(text[last_index:match.start()]))
        if linked:
            href = linked if linked.startswith("http") else f"mailto:{linked}"
            parts.append(render_anchor(href, linked))
        parts.append(html.escape(trailing))
        last_index = match.end()

    parts.append(escape_text(text[last_index:]))
    return "".join(parts)


SHIELDS_BADGE_RE = re.compile(r"^https://img\.shields\.io/badge/(?P<spec>[^?#]+)(?:\?(?P<query>[^#]*))?$")
HEX_COLOR_RE = re.compile(r"^(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
SHIELDS_NAMED_COLORS = {
    "brightgreen": "#2f7d32", "green": "#2f7d32", "yellowgreen": "#5f7d1f", "yellow": "#8a6d00",
    "orange": "#b35400", "red": "#c62828", "blue": "#0b6aa2", "lightgrey": "#5c5c5c", "grey": "#555555",
    "gray": "#555555", "success": "#2f7d32", "important": "#b35400", "critical": "#c62828",
    "informational": "#0b6aa2", "inactive": "#5c5c5c",
}


def split_badge_spec(spec: str) -> list[str]:
    """Split a shields.io static badge path into label, message and color.

    "--" is a literal dash, "__" a literal underscore and "_" a space.
    """
    decoded = urllib.parse.unquote(spec)
    parts = re.split(r"(?<!-)-(?!-)", decoded)
    return [part.replace("--", "-").replace("__", "\0").replace("_", " ").replace("\0", "_") for part in parts]


def badge_chip(src: str, alt: str) -> str | None:
    """Render a logo-less shields.io badge as local HTML, so the page needs no image request."""
    match = SHIELDS_BADGE_RE.match(src.strip())
    if not match:
        return None
    query = urllib.parse.parse_qs(match.group("query") or "")
    if "logo" in query:
        return None
    parts = split_badge_spec(match.group("spec"))
    if len(parts) == 3:
        label, message, color = parts
    elif len(parts) == 2:
        label, (message, color) = "", parts
    else:
        return None
    # The colour only tells a real badge from other text; the chip itself takes the page's colours.
    color = color.strip()
    if not (HEX_COLOR_RE.match(color) or color.lower() in SHIELDS_NAMED_COLORS) or not message.strip():
        return None
    name = html.escape((alt or f"{label} {message}").strip(), quote=True)
    label_html = f'<span class="badge-chip-label">{html.escape(label.strip())}</span>' if label.strip() else ""
    return (
        f'<span class="badge-chip" role="img" aria-label="{name}">{label_html}'
        f'<span class="badge-chip-message">{html.escape(message.strip())}</span></span>'
    )


def badge_height(src: str) -> int | None:
    """shields.io badges are 28px tall in for-the-badge style and 20px otherwise."""
    if not src.startswith("https://img.shields.io/"):
        return None
    return 28 if "style=for-the-badge" in src else 20


def render_image(src: str, alt: str) -> str:
    chip = badge_chip(src, alt)
    if chip:
        return chip
    kind = classify_image_kind(src, alt)
    safe_src = html.escape(src.strip(), quote=True)
    safe_alt = html.escape((alt or "image").strip(), quote=True)
    height = badge_height(src.strip())
    size = f' height="{height}"' if height else ""
    return (
        f'<img class="markdown-image markdown-image-{kind}" src="{safe_src}" '
        f'alt="{safe_alt}"{size} loading="lazy" decoding="async" />'
    )


GENERIC_LINK_RE = re.compile(
    r'<a (?![^>]*aria-label)([^>]*)>(DOI|PDF|Code|Slides|Link|Google Patents)</a>'
)
QUOTED_TITLE_RE = re.compile(r'"([^"]{4,})"')
BOLD_NAME_RE = re.compile(r"\*\*([^*]{4,})\*\*")
ROLE_LINE_RE = re.compile(r"^\*\*([^*]+)\*\*$")


def add_link_context(rendered: str, source: str) -> str:
    """Give links named only "DOI" or "Google Patents" an accessible name with their item.

    Several links with the same name are indistinguishable in a screen reader's
    link list, so name each after the quoted title, or else the bold name, in
    the same row or paragraph.
    """
    match = QUOTED_TITLE_RE.search(source) or BOLD_NAME_RE.search(source)
    if not match or not GENERIC_LINK_RE.search(rendered):
        return rendered
    context = html.escape(strip_markdown(match.group(1)).strip().rstrip("."), quote=True)
    return GENERIC_LINK_RE.sub(lambda m: f'<a {m.group(1)} aria-label="{m.group(2)}: {context}">{m.group(2)}</a>', rendered)


def render_cited(text: str) -> str:
    """render_inline, with the first quoted title wrapped so a citation's title stands out."""
    match = QUOTED_TITLE_RE.search(text)
    if not match or any(
        token.start() < edge < token.end()
        for token in INLINE_TOKEN_RE.finditer(text)
        for edge in (match.start(), match.end())
    ):
        return render_inline(text)
    return (
        render_inline(text[: match.start()])
        + f'<span class="cite-title">{render_inline(match.group(0))}</span>'
        + render_inline(text[match.end():])
    )


def render_inline(text: str) -> str:
    parts: list[str] = []
    last_index = 0

    for match in INLINE_TOKEN_RE.finditer(text):
        parts.append(autolink_plain_text(text[last_index:match.start()]))
        token = match.group(0)
        linked_image_match = LINKED_IMAGE_RE.fullmatch(token)
        image_match = IMAGE_RE.fullmatch(token)
        if linked_image_match:
            alt, src, href = linked_image_match.groups()
            if not is_safe_href(normalize_href(href)):
                parts.append(render_image(src, alt))
                last_index = match.end()
                continue
            safe_href = html.escape(normalize_href(href), quote=True)
            attrs = ' target="_blank" rel="noreferrer"' if href.startswith("http") else ""
            kind = classify_image_kind(src, alt)
            parts.append(f'<a class="image-link image-link-{kind}" href="{safe_href}"{attrs}>{render_image(src, alt)}</a>')
        elif image_match:
            alt, src = image_match.groups()
            parts.append(render_image(src, alt))
        elif token.startswith("["):
            label, target = INLINE_LINK_RE.fullmatch(token).groups()
            href = normalize_href(target)
            inner = render_inline(label)
            if not is_safe_href(href):
                parts.append(inner)
                last_index = match.end()
                continue
            safe_href = html.escape(href, quote=True)
            link_attrs = ' target="_blank" rel="noreferrer"' if href.startswith("http") else ""
            if HANGUL_RE.search(label) and not re.search(r"[A-Za-z]", label):
                link_attrs += ' lang="ko"'
            parts.append(f'<a href="{safe_href}"{link_attrs}>{inner}</a>')
        elif token.startswith("`"):
            parts.append(f"<code>{html.escape(token[1:-1])}</code>")
        elif token.startswith(("**", "__")):
            parts.append(f"<strong>{render_inline(token[2:-2])}</strong>")
        elif token.startswith(("*", "_")):
            parts.append(f"<em>{render_inline(token[1:-1])}</em>")
        last_index = match.end()

    parts.append(autolink_plain_text(text[last_index:]))
    return "".join(parts)


LABELED_ITEM_RE = re.compile(r"^(\*\*[^*]+\*\*)\s*[:\-]\s*(.+)$", re.DOTALL)


def render_signal_grid(items: list[str]) -> str:
    """Research themes: '**Name**: text' shows the name on its own line above the text."""
    rendered_items: list[str] = []
    for item in items:
        match = LABELED_ITEM_RE.match(item.strip())
        if match:
            rendered_items.append(
                f'<li><span class="signal-name">{render_inline(match.group(1))}</span> '
                f"<span>{render_inline(match.group(2))}</span></li>"
            )
        else:
            rendered_items.append(f"<li>{render_inline(item)}</li>")
    return f'<ul class="signal-grid" role="list">{"".join(rendered_items)}</ul>'


LONG_WORD_RE = re.compile(r"[A-Za-z0-9_]{18,}")


def soft_wrap_long_words(rendered: str) -> str:
    """Offer line breaks inside long identifiers such as WindTimeHistoryReconstruction.

    Breaks go before inner capitals and after underscores, so a narrow card
    wraps "WindTimeHistory" / "Reconstruction" instead of cutting mid-word.
    """

    def wrap(word: re.Match[str]) -> str:
        text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "<wbr>", word.group(0))
        return text.replace("_", "_<wbr>")

    return re.sub(r">([^<]+)<", lambda m: ">" + LONG_WORD_RE.sub(wrap, m.group(1)) + "<", rendered)


YEAR_LABEL_RE = re.compile(r"^\*\*((?:19|20)\d{2})\*\*$")


def render_stack_grid(items: list[str]) -> str:
    """A list as ruled rows. When every item starts '**2026**: ...', the years form a key column."""
    labeled = [LABELED_ITEM_RE.match(item.strip()) for item in items]
    years = [YEAR_LABEL_RE.match(match.group(1)) if match else None for match in labeled]
    if items and all(years):
        rendered_items = "".join(
            f'<li class="entry"><span class="entry-key">{year.group(1)}</span> '
            f'<span class="entry-body">{soft_wrap_long_words(render_inline(match.group(2)))}</span></li>'
            for match, year in zip(labeled, years)
        )
    else:
        rendered_items = "".join(f"<li{id_attr(item)}>{soft_wrap_long_words(render_inline(item))}</li>" for item in items)
    return f'<ul class="stack-grid" role="list">{rendered_items}</ul>'


def render_detail_list(items: list[str]) -> str:
    rendered_items = "".join(f"<li{id_attr(item)}>{render_inline(item)}</li>" for item in items)
    return f'<ul class="detail-list" role="list">{rendered_items}</ul>'


def render_timeline(items: list[str]) -> str:
    rendered_items = "".join(
        textwrap.dedent(
            f"""
            <li class="timeline-item"{id_attr(item)}>
              <strong>{index:02d}</strong>
              <span>{render_inline(item)}</span>
            </li>"""
        ).strip()
        for index, item in enumerate(items, start=1)
    )
    return f'<ol class="timeline-list" role="list">{rendered_items}</ol>'


# A paragraph that opens with a locally drawn badge, linked or not, such as a patent line.
BADGE_ROW_RE = re.compile(
    r'^(<a class="image-link image-link-badge"[^>]*><span class="badge-chip".*?</a>|<span class="badge-chip".*?</span></span>)\s*'
)

TABLE_OPEN = '<div class="table-wrap"><table '


# Words too common in research titles to say what a piece of work is about.
THEME_STOPWORDS = frozenset(
    "a an and for from in into of on or the to with by using use used based via at as is are "
    "ai method model system study analysis approach automated automating engineering research".split()
)
# Words of a whole field: in an area's name they count only together with a second shared word.
FIELD_WORDS = frozenset("building structure structural code".split())
CAMEL_RE = re.compile(r"(?<=[a-z])(?=[A-Z])")
WORK_HEADING_TOKENS = (*PUBLICATION_HEADING_TOKENS, *PATENT_HEADING_TOKENS, "project", "funding", "code", "software", "repository")
PERIOD_RE = re.compile(r"\((\d{4}(?:-\d{4})?)\)")


def theme_words(text: str) -> set[str]:
    """The telling words of a text, lower case and without a plural s."""
    words = re.findall(r"[a-z]{2,}", CAMEL_RE.sub(" ", strip_markdown(text)).replace("_", " ").lower())
    singular = (word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "is")) else word for word in words)
    return {word for word in singular if word not in THEME_STOPWORDS}


# "**Name** ..." or "[**name**](link) ...", but not a citation, whose bold name is an author's.
WORK_NAME_RE = re.compile(r"^\[?\*\*([^*]{4,})\*\*(?!\s*[.,])")


def work_title(source: str) -> str:
    """The bold name a patent, project or repository starts with, or else a citation's quoted title."""
    opening = LINKED_IMAGE_RE.sub("", source, count=1) if source.startswith("[!") else IMAGE_RE.sub("", source, count=1)
    match = WORK_NAME_RE.match(opening.strip()) or QUOTED_TITLE_RE.search(source)
    return strip_markdown(match.group(1)).strip().rstrip(".") if match else ""


def work_id(source: str) -> str:
    title = work_title(source)
    return f"work_{slugify(title)[:60].rstrip('-')}" if title else ""


def id_attr(source: str) -> str:
    anchor = work_id(source)
    return f' id="{anchor}"' if anchor else ""


def singular(heading: str) -> str:
    """"Journal Articles" as the label of one item: "Journal Article"."""
    if heading.lower().endswith("series"):
        return heading
    if heading.endswith("ies"):
        return heading[:-3] + "y"
    return heading[:-1] if heading.endswith("s") and not heading.endswith(("ss", "is")) else heading


def without_work_ids(rendered: str) -> str:
    """Only a listed item may carry its id, not a sentence elsewhere that mentions the same title."""
    return re.sub(r' id="work_[^"]*"', "", rendered)


def collect_work(profile: Profile, themed: Section | None = None) -> list[Work]:
    """Every paper, patent, project and repository the profile lists outside the themed section, in page order."""
    found: dict[str, Work] = {}

    def add(source: str, kind: str, when: str, text: str) -> None:
        anchor = work_id(source)
        if anchor and anchor not in found:
            found[anchor] = Work(
                title=work_title(source), anchor=anchor, note=", ".join(part for part in (singular(kind), when) if part),
                words=theme_words(text),
            )

    for section in profile.sections:
        if section is themed or not heading_has(section.heading.lower(), WORK_HEADING_TOKENS):
            continue
        kind = strip_markdown(section.heading)
        for block in section.blocks:
            if block.kind == "subheading":
                kind = re.sub(r"^selected\s+", "", strip_markdown(block.items[0]), flags=re.IGNORECASE)
            elif block.table_data:
                for row in block.table_data[1:]:
                    year = strip_markdown(row[0]).strip() if row else ""
                    if len(row) > 1 and YEAR_CELL_RE.match(year) and QUOTED_TITLE_RE.search(row[1]):
                        # The title only: a venue such as "J. Structural Engineering" is not a topic.
                        add(row[1], kind, year, work_title(row[1]))
            elif block.kind in {"paragraph", "list"}:
                for item in block.items:
                    granted = PATENT_BADGE_YEAR_RE.search(item)
                    period = PERIOD_RE.search(item)
                    when = f"granted {granted.group(1)}" if granted else period.group(1) if period else ""
                    add(item, kind, when, IMAGE_RE.sub("", LINKED_IMAGE_RE.sub("", item)))
    return list(found.values())


def build_themes(profile: Profile, section: Section) -> list[Theme]:
    """The section's '**Area**: text' items, each with the listed work that shares its words.

    Work belongs to an area when it shares two telling words with the area's name
    and text, not counting another area's name, or one word of its name that no
    other area's name has and that is not a FIELD_WORDS entry. Returns nothing
    unless every item has that shape and at least two areas have work to show.
    """
    items = [item for block in section.blocks if block.kind == "list" for item in block.items]
    matches = [LABELED_ITEM_RE.match(item.strip()) for item in items]
    if len(items) < 2 or not all(matches) or any(block.kind != "list" for block in section.blocks):
        return []
    names = [theme_words(match.group(1)) for match in matches]
    words = [theme_words(match.group(0)) for match in matches]
    work = collect_work(profile, section)
    themes = []
    for index, match in enumerate(matches):
        other_names = set().union(*(name for position, name in enumerate(names) if position != index))
        own = names[index] - other_names - FIELD_WORDS
        telling = words[index] - other_names
        related = [entry for entry in work if entry.words & own or len(entry.words & telling) >= 2]
        themes.append(Theme(name=strip_markdown(match.group(1)), text=match.group(2), work=related))
    return themes if sum(bool(theme.work) for theme in themes) >= 2 else []


def render_themes(themes: list[Theme], anchor: str) -> str:
    """Tabs, one per research area. Without JavaScript and on paper every panel shows, with its name."""
    tabs: list[str] = []
    panels: list[str] = []
    for index, theme in enumerate(themes, start=1):
        tab, panel, first = f"{anchor}-tab-{index}", f"{anchor}-panel-{index}", index == 1
        state = 'aria-selected="true"' if first else 'aria-selected="false" tabindex="-1"'
        tabs.append(
            f'<button class="theme-tab" type="button" role="tab" id="{tab}" style="--i:{index}" aria-controls="{panel}" '
            f'{state}>{html.escape(theme.name)}</button>'
        )
        rows = "".join(
            f'<li><a href="#{entry.anchor}">{html.escape(entry.title)}</a> <span>{escape_text(entry.note)}</span></li>'
            for entry in theme.work
        )
        panels.append(
            f'<div class="theme-panel{" is-open" if first else ""}" role="tabpanel" id="{panel}" style="--i:{index}" aria-labelledby="{tab}" tabindex="0">'
            f'<h3 class="theme-name">{html.escape(theme.name)}</h3><p>{render_inline(theme.text)}</p>'
            + (f'<ul class="theme-work" role="list">{rows}</ul>' if rows else "")
            + "</div>"
        )
    return (
        f'<div class="themes"><div class="theme-tabs" role="tablist" aria-labelledby="{anchor}-title" aria-orientation="vertical">'
        f'{"".join(tabs)}</div><div class="theme-panels">{"".join(panels)}</div></div>'
    )


def copy_button(year: str, source: str) -> str:
    """A button that copies the reference; the page's script does the copying."""
    title = work_title(source)
    if not title or not QUOTED_TITLE_RE.search(source):
        return ""
    text = html.escape(citation_text(strip_markdown(year).strip(), source), quote=True)
    label = html.escape(f"Copy citation: {title}", quote=True)
    return f'<span class="copy-gap"> </span><button class="copy" type="button" data-copy="{text}" aria-label="{label}">Copy citation</button>'


def citation_text(year: str, source: str) -> str:
    """A table row as one plain-text reference, with its DOI, or else its first link, as an address."""
    link = DOI_LINK_RE.search(source) or ITEM_LINK_RE.search(source)
    text = strip_markdown(ITEM_LINK_RE.sub("", source)).strip()
    if year not in text:
        text = f"{text.rstrip('. ')}, {year}."
    return f"{text} {link['url']}" if link else text


def label_table(table_html: str, label_id: str | None) -> str:
    """Name a rendered table after the heading that introduces it."""
    if not label_id or not table_html.startswith(TABLE_OPEN):
        return table_html
    return table_html.replace(TABLE_OPEN, f'{TABLE_OPEN}aria-labelledby="{label_id}" ', 1)


def render_blocks(blocks: list[Block], id_prefix: str = "", default_label_id: str | None = None) -> str:
    parts: list[str] = []
    label_id = default_label_id
    for block in blocks:
        if block.kind == "paragraph":
            if is_media_only_text(block.items[0]):
                parts.append(f'<div class="{media_group_class(block.items[0])}">{render_inline(block.items[0])}</div>')
            else:
                rendered = add_link_context(render_inline(block.items[0]), block.items[0])
                if BADGE_ROW_RE.match(rendered):
                    rendered = BADGE_ROW_RE.sub(r'\1<span class="badge-text">', rendered, count=1) + "</span>"
                    css_class = ' class="badge-row"'
                elif INLINE_LINK_RE.fullmatch(block.items[0].strip()):
                    css_class = ' class="more-link"'
                else:
                    css_class = ""
                parts.append(f"<p{css_class}{id_attr(block.items[0])}>{rendered}</p>")
        elif block.kind == "subheading":
            heading_id = "-".join(part for part in (id_prefix, slugify(block.items[0])) if part)
            parts.append(f'<h3 class="subheading" id="{heading_id}">{html.escape(block.items[0])}</h3>')
            label_id = heading_id
        elif block.kind == "quote":
            parts.append(f'<blockquote class="quote-block"><p>{render_inline(block.items[0])}</p></blockquote>')
        elif block.kind == "list":
            parts.append(render_detail_list(block.items))
        elif block.kind == "ordered_list":
            parts.append(render_timeline(block.items))
        elif block.kind == "html":
            rendered = ALIGN_ATTR_RE.sub(lambda m: f' style="text-align:{m.group(1).lower()}"', block.items[0])
            parts.append(label_table(rendered, label_id))
    return "".join(parts)


SPAN_WIDTHS = {"section-span-5": 5, "section-span-6": 6, "section-span-7": 7, "section-span-12": 12}


def layout_section_spans(sections: list[Section]) -> list[str]:
    """Pack section cards into 12-column rows and widen the last card of each row to fill it.

    A row of two list cards is then split 7 to 5 in favour of the longer list.
    """
    widths = [SPAN_WIDTHS[section_span(section)] for section in sections]
    rows: list[list[int]] = []
    used = 12
    for index, width in enumerate(widths):
        if used + width > 12:
            rows.append([])
            used = 0
        rows[-1].append(index)
        used += width
    for row in rows:
        widths[row[-1]] += 12 - sum(widths[i] for i in row)
        # Two list cards side by side: the longer list gets the wider card, so the pair ends level.
        if len(row) == 2 and all(section_variant(sections[i]) in {"stack", "focus"} for i in row):
            first, second = (section_item_count(sections[i]) for i in row)
            if first != second:
                widths[row[0]], widths[row[1]] = (7, 5) if first > second else (5, 7)
    return [f"section-span-{width}" for width in widths]


def render_section(section: Section, span_class: str | None = None) -> str:
    variant = section_variant(section)
    classes = f"section-card {span_class or section_span(section)} section-{variant}"
    title = html.escape(section.heading)
    title_id = f"{section.anchor}-title"

    if variant == "themes":
        body_html = render_themes(section.themes, section.anchor)
    elif variant == "links":
        link_cards: list[str] = []
        for block in section.blocks:
            if block.kind not in {"list", "ordered_list"}:
                continue
            for item in block.items:
                parsed = parse_link_item(item)
                if not parsed:
                    continue
                safe_href = html.escape(parsed.href, quote=True)
                target = ' target="_blank" rel="noreferrer"' if parsed.href.startswith("http") else ""
                link_cards.append(
                    textwrap.dedent(
                        f"""
                        <a class="link-card" href="{safe_href}"{target}>
                          <small>Open Link</small>
                          <strong>{html.escape(parsed.label)}</strong>
                          <span>{html.escape(describe_link(parsed.href))}</span>
                        </a>"""
                    ).strip()
                )
        body_html = f'<div class="link-grid">{"".join(link_cards)}</div>'
    elif variant == "focus":
        list_items = [
            item
            for block in section.blocks
            if block.kind in {"list", "ordered_list"}
            for item in block.items
        ]
        non_list_blocks = [block for block in section.blocks if block.kind not in {"list", "ordered_list"}]
        body_html = render_blocks(non_list_blocks, section.anchor, title_id)
        if list_items:
            body_html += render_signal_grid(list_items)
    elif variant == "timeline":
        intro_blocks = [block for block in section.blocks if block.kind in {"paragraph", "quote", "subheading"}]
        timeline_items = [
            item
            for block in section.blocks
            if block.kind in {"ordered_list", "list"}
            for item in block.items
        ]
        body_html = render_blocks(intro_blocks, section.anchor, title_id)
        if timeline_items:
            body_html += render_timeline(timeline_items)
    elif variant == "stack":
        stack_items = [
            item
            for block in section.blocks
            if block.kind in {"list", "ordered_list"}
            for item in block.items
        ]
        body_html = render_stack_grid(stack_items) if stack_items else render_blocks(section.blocks, section.anchor, title_id)
    else:
        body_html = render_blocks(section.blocks, section.anchor, title_id)

    if not heading_has(section.heading.lower(), WORK_HEADING_TOKENS):
        body_html = without_work_ids(body_html)

    return textwrap.dedent(
        f"""
        <article class="{classes}" id="{section.anchor}">
          <h2 class="section-title" id="{title_id}">{title}</h2>
          <div class="section-body">{body_html}</div>
        </article>"""
    ).strip()


def render_output_rows(metrics: list[MetricCard]) -> str:
    """The hero panel's rows: what the profile lists, each a link to that list."""
    rows: list[str] = []
    for metric in metrics:
        inner = (
            f'<span class="output-name">{html.escape(metric.label)}</span> '
            f'<span class="output-meta">{html.escape(metric.note or metric.detail)}</span>'
        )
        if metric.href:
            rows.append(f'<li><a class="output-row" href="{html.escape(metric.href, quote=True)}">{inner}</a></li>')
        else:
            rows.append(f'<li><span class="output-row">{inner}</span></li>')
    return f'<ul class="output-list" role="list">{"".join(rows)}</ul>'


def wrap_svg_lines(text: str, width: int, *, max_lines: int | None = None) -> list[str]:
    lines = textwrap.wrap(strip_markdown(text), width=width)
    if not lines:
        return [""]
    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1].rstrip()
        target = max(0, width - 3)
        if len(last) > target:
            cut = last[:target]
            last_space = cut.rfind(" ")
            if last_space >= int(target * 0.5):
                cut = cut[:last_space]
            last = cut.rstrip()
        # Drop a dangling short connector word after a comma (e.g., "and", "or")
        if "," in last:
            head, _, tail = last.rpartition(",")
            if 0 < len(tail.strip()) <= 4:
                last = head.rstrip(", ")
        last = last.rstrip(",;:- ")
        lines[-1] = last + "..."
    return lines


def render_svg_text_block(lines: list[str], x: int, y: int, line_height: int, class_name: str) -> str:
    tspans = "".join(
        f'<tspan x="{x}" dy="{line_height if index else 0}">{html.escape(line)}</tspan>'
        for index, line in enumerate(lines)
    )
    return f'<text class="{class_name}" x="{x}" y="{y}">{tspans}</text>'


# The panel heading when the profile lists publications or patents, on the page and in the preview.
OG_PANEL_TITLE = "Research outputs"
# Width of the preview's left card inside its margins, and what an average character takes of the font size.
OG_TEXT_WIDTH = 642
OG_CHAR_WIDTH = 0.53
# Sizes for the areas in the dark panel, largest first: font size, characters to a line, line height.
OG_AREA_SIZES = ((31, 17, 40), (25, 21, 33), (21, 26, 28))
OG_AREA_SPACE = 420


def role_parts(profile: Profile) -> list[str]:
    """"**Role | Institution**" as the first line of text, split at its bars."""
    match = ROLE_LINE_RE.match(profile.intro[0].strip()) if profile.intro else None
    return [strip_markdown(part).strip() for part in match.group(1).split(" | ") if part.strip()] if match else []


def research_areas(profile: Profile) -> tuple[str, list[str]]:
    """The heading and the bold labels of the section that lists "**Area**: text" items."""
    for section in profile.sections:
        if section_variant(section) in {"focus", "themes"}:
            items = [item for block in section.blocks if block.kind == "list" for item in block.items]
            matches = [LABELED_ITEM_RE.match(item.strip()) for item in items]
            if items and all(matches):
                return strip_markdown(section.heading), [strip_markdown(match.group(1)) for match in matches]
    return "", []


def og_summary(profile: Profile, description: str) -> str:
    """The preview's sentence: the first paragraph after the role line, up to its first colon if it is long."""
    paragraphs = [strip_markdown(paragraph).strip() for paragraph in profile.intro[1 if role_parts(profile) else 0:]]
    text = next((paragraph for paragraph in paragraphs if paragraph), "")
    if len(text) > 60 and ": " in text:
        text = text.split(": ", 1)[0]
    return text.rstrip(".") + "." if text else description


def render_og_image(profile: Profile, description: str, metrics: list[MetricCard]) -> str:
    """The link preview: who this is on the left, the research areas on the dark panel.

    Chats show it about 360 pixels wide, so it holds little and sets it large.
    """

    def line(text: str, y: int, css_class: str, size: int) -> str:
        fitted = min(size, int(OG_TEXT_WIDTH / (OG_CHAR_WIDTH * max(len(text), 1))))
        return f'  <text class="{css_class}" x="84" y="{y}" font-size="{fitted}">{html.escape(text)}</text>'

    title_lines = wrap_svg_lines(profile.title, width=12, max_lines=2)
    # A name on two lines starts higher, so the summary still ends inside the card.
    y = 172 if len(title_lines) == 1 else 144
    left = [f'  {render_svg_text_block(title_lines, 80, y, 88, "title")}']
    y += 88 * (len(title_lines) - 1)
    for index, part in enumerate(role_parts(profile)[:2]):
        y += 50 if index else 80
        left.append(line(part, y, "place" if index else "role", 34 if index else 38))
    y += 70
    left.append(
        f'  <path d="M84 {y}h156c22 0 30-32 50-32s28 58 50 58 26-42 44-42 26 24 44 24 24-8 42-8h256" '
        'fill="none" stroke="#ca5a3f" stroke-width="3" />'
    )
    summary = wrap_svg_lines(og_summary(profile, description), width=30, max_lines=3 if len(title_lines) == 1 else 2)
    left.append(f'  {render_svg_text_block(summary, 84, y + 88, 46, "body")}')

    heading, areas = research_areas(profile)
    rows: list[str] = []
    top = 152

    def rule(at: int) -> str:
        return f'  <rect x="834" y="{at}" width="282" height="1" fill="#f8f2ea" fill-opacity="0.16" />'

    if areas:
        for size, width, leading in OG_AREA_SIZES:
            wrapped = [wrap_svg_lines(area, width=width, max_lines=2) for area in areas[:4]]
            if sum(leading * len(lines) + 38 for lines in wrapped) <= OG_AREA_SPACE:
                break
        for lines in wrapped:
            rows += [rule(top), f'  <g font-size="{size}">{render_svg_text_block(lines, 834, top + leading + 11, leading, "area")}</g>']
            top += leading * len(lines) + 38
    else:
        # A profile without research areas shows its counts, as the page's own panel does.
        heading = OG_PANEL_TITLE if any(metric.href for metric in metrics) else "On this page"
        for metric in metrics[:OUTPUT_METRIC_LIMIT]:
            note = metric.note or f"{metric.value} listed"
            rows += [
                rule(top),
                f'  <text class="row-name" x="834" y="{top + 40}">{html.escape(truncate(metric.label, 22))}</text>',
                f'  <text class="row-meta" x="834" y="{top + 68}">{html.escape(truncate(note, 30))}</text>',
            ]
            top += 92

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{OG_IMAGE_WIDTH}" height="{OG_IMAGE_HEIGHT}" viewBox="0 0 {OG_IMAGE_WIDTH} {OG_IMAGE_HEIGHT}" role="img" aria-labelledby="title desc">',
        f'  <title id="title">{html.escape(profile.title)} profile preview</title>',
        f'  <desc id="desc">{html.escape(description)}</desc>',
        '  <defs>',
        '    <style>',
        '      text { font-family: Manrope, Arial, sans-serif; }',
        '      .title { fill: #102522; font: 700 100px Fraunces, Georgia, serif; letter-spacing: -0.04em; }',
        '      .role { fill: #102522; font-weight: 700; }',
        '      .place { fill: #556762; font-weight: 600; }',
        '      .body { fill: #102522; font-weight: 500; font-size: 34px; }',
        '      .panel-title { fill: #f8f2ea; font: 700 38px Fraunces, Georgia, serif; letter-spacing: -0.03em; }',
        '      .area, .row-name { fill: #f8f2ea; font-weight: 700; }',
        '      .row-name { font-size: 24px; }',
        '      .row-meta { fill: #f8f2ea; fill-opacity: 0.72; font-weight: 500; font-size: 20px; }',
        '    </style>',
        '  </defs>',
        f'  <rect width="{OG_IMAGE_WIDTH}" height="{OG_IMAGE_HEIGHT}" fill="{THEME_COLOR_LIGHT}" />',
        '  <rect x="40.5" y="40.5" width="729" height="549" rx="24" fill="#fefaf3" stroke="#102522" stroke-opacity="0.12" />',
        '  <rect x="790" y="40" width="370" height="550" rx="24" fill="#12211f" />',
        *left,
        f'  <text class="panel-title" x="834" y="114">{html.escape(truncate(heading, 16))}</text>',
        *rows,
        '</svg>',
        '',
    ]
    return "\n".join(lines)


def build_og_image_alt(profile: Profile) -> str:
    """What the preview image says, for people who hear it."""
    who = ", ".join([profile.title, *role_parts(profile)[:2]])
    heading, areas = research_areas(profile)
    return truncate(f"{who}. {heading}: {', '.join(areas[:4])}." if areas else f"{who}, profile preview.", 200)


DEGREE_LEVELS: dict[str, str] = {
    "ph.d.": "Doctorate",
    "phd": "Doctorate",
    "doctorate": "Doctorate",
    "m.s.": "Masters",
    "ms": "Masters",
    "master": "Masters",
    "masters": "Masters",
    "b.s.": "Bachelors",
    "bs": "Bachelors",
    "bachelor": "Bachelors",
    "bachelors": "Bachelors",
}
# A degree cell may carry the field too: "**Ph.D.**, Artificial Intelligence".
DEGREE_CELL_RE = re.compile(r"^\*\*(?P<degree>[^*]+)\*\*\s*(?:,|:|\bin\b)?\s*(?P<field>.*)$")


# "**Ph.D. Candidate in AI | Seoul National University**": the role before the bar.
JOB_LINE_RE = re.compile(r"^\*\*(?P<role>[^*|]+?)\s*\|\s*[^*]+\*\*$")
# "SNU AI Fellowship (2025, 2026)": an award is a name followed by its years.
AWARD_RE = re.compile(r"^(?P<name>[^()]+?)\s*\((?P<years>\d{4}(?:\s*,\s*\d{4})*)\)$")
AWARD_HEADING_TOKENS = ("background", "award", "honor", "honour", "recognition")


def extract_job_title(profile: Profile) -> str | None:
    for paragraph in profile.intro:
        match = JOB_LINE_RE.match(paragraph.strip())
        if match:
            return match.group("role").strip()
    return None


def extract_awards(profile: Profile) -> list[str]:
    """Award bullets such as "**SNU AI Fellowship** (2025, 2026) · Outstanding TA Award (2022)"."""
    awards: list[str] = []
    for section in profile.sections:
        if not heading_has(section.heading.lower(), AWARD_HEADING_TOKENS):
            continue
        for block in section.blocks:
            if block.kind != "list":
                continue
            for item in block.items:
                parts = [strip_markdown(part).strip() for part in re.split(r"\s+\u00b7\s+", item)]
                if parts and all(AWARD_RE.match(part) for part in parts):
                    awards.extend(part for part in parts if part not in awards)
    return awards


IN_PROGRESS_RE = re.compile(r"\b(?:expected|present|current|ongoing)\b", re.IGNORECASE)
# Marks a degree still being studied for; build_structured_data removes it.
IN_PROGRESS_KEY = "inProgress"


def extract_credentials(profile: Profile) -> list[dict[str, object]]:
    credentials: list[dict[str, object]] = []
    for section in profile.sections:
        heading = section.heading.lower()
        if not heading_has(heading, ("background", "education", "training")):
            continue
        for block in section.blocks:
            if not block.table_data or len(block.table_data) < 2:
                continue
            headers = [h.lower() for h in block.table_data[0]]
            degree_idx = next((i for i, h in enumerate(headers) if "degree" in h), None)
            field_idx = next((i for i, h in enumerate(headers) if "field" in h or "subject" in h), None)
            inst_idx = next((i for i, h in enumerate(headers) if "institution" in h or "school" in h or "university" in h), None)
            if inst_idx is None:
                continue
            for row in block.table_data[1:]:
                if len(row) <= inst_idx:
                    continue
                institution = strip_markdown(row[inst_idx]).strip()
                if not institution:
                    continue
                degree_cell = row[degree_idx].strip() if degree_idx is not None and degree_idx < len(row) else ""
                field = strip_markdown(row[field_idx]).strip() if field_idx is not None and field_idx < len(row) else ""
                combined = DEGREE_CELL_RE.match(degree_cell) if field_idx is None else None
                if combined:
                    degree = strip_markdown(combined.group("degree")).strip()
                    field = strip_markdown(combined.group("field")).strip()
                else:
                    degree = strip_markdown(degree_cell).strip()

                normalized = degree.lower().strip()
                level = DEGREE_LEVELS.get(normalized) or DEGREE_LEVELS.get(normalized.replace(".", ""))
                is_high_school = "high school" in normalized

                if degree and field:
                    name = f"{degree} in {field}" if level else f"{degree}, {field}"
                elif degree:
                    name = degree
                elif field:
                    name = field
                else:
                    name = "Studies"

                if is_high_school:
                    category = "diploma"
                elif degree:
                    category = "degree"
                else:
                    category = "training"

                cred: dict[str, object] = {
                    "@type": "EducationalOccupationalCredential",
                    "credentialCategory": category,
                    "name": name,
                    "recognizedBy": {
                        "@type": "HighSchool" if is_high_school else "CollegeOrUniversity",
                        "name": institution,
                    },
                }
                if level:
                    cred["educationalLevel"] = level
                elif is_high_school:
                    cred["educationalLevel"] = "High School"
                if any(IN_PROGRESS_RE.search(cell) for cell in row[1:]):
                    cred[IN_PROGRESS_KEY] = True
                credentials.append(cred)
    return credentials


PUBLICATION_RE = re.compile(
    r'^(?P<authors>[^"]+?)\.\s*'
    r'"(?P<title>[^"]+?)\.?"\s*\.?\s*'
    r'\*(?P<venue>[^*]+?)\*'
    r'(?P<rest>.*)$'
)
DOI_LINK_RE = re.compile(rf"\[\[DOI\]\((?P<url>{LINK_TARGET})\)\]")
# Any "[[label](url)]" an item ends with: DOI, PDF, Google Patents.
ITEM_LINK_RE = re.compile(rf"\[\[(?P<label>[^\]]+)\]\((?P<url>{LINK_TARGET})\)\]")
# "44(4)", "44(4), 121", "122(5), 97-106" or "44": volume, issue, and pages or article number.
VOLUME_ISSUE_RE = re.compile(r"^(?P<volume>\d+)\s*(?:\(\s*(?P<issue>[\d-]+)\s*\))?(?:\s*,\s*(?P<pages>\w+(?:-\w+)?))?$")
# A conference paper has no volume: only its pages, "1-5", or article number, "121".
PAGES_RE = re.compile(r"^(?P<pages>\d+(?:-\d+)?)$")
# DOIs also appear inside publisher URLs such as https://ascelibrary.org/doi/10.1061/...
DOI_VALUE_RE = re.compile(r"\b(10\.\d{4,9}/[^\s?#]+)")
CONFERENCE_TOKENS = ("conference", "congress", "proceedings", "symposium", "workshop")


# Co-authors whose name is written differently by venue, mapped to one form so
# the structured data shows one person. The advisor publishes as "Thomas Kang"
# in conference proceedings and "Thomas H.-K. Kang" in journals.
AUTHOR_ALIASES: dict[str, str] = {"T. Kang": "T. H.-K. Kang"}


def parse_authors(authors_str: str, person_id: str) -> list[dict[str, object]]:
    parsed: list[dict[str, object]] = []
    for raw in re.split(r",\s*(?:and\s+|&\s*)?|\s+(?:and|&)\s+", authors_str):
        is_self = "**" in raw
        name = strip_markdown(raw).strip(" .")
        if not name:
            continue
        if is_self:
            parsed.append({"@id": person_id})
        else:
            parsed.append({"@type": "Person", "name": name})
    return parsed


def extract_publications(profile: Profile, person_id: str) -> list[dict[str, object]]:
    publications: list[dict[str, object]] = []
    for section in profile.sections:
        heading = section.heading.lower()
        if not heading_has(heading, ("publication", "paper")):
            continue
        current_subheading = ""
        for block in section.blocks:
            if block.kind == "subheading" and block.items:
                current_subheading = block.items[0].lower()
                continue
            if not block.table_data or len(block.table_data) < 2:
                continue
            headers = [h.lower() for h in block.table_data[0]]
            year_idx = next((i for i, h in enumerate(headers) if "year" in h or "date" in h), None)
            pub_idx = next((i for i, h in enumerate(headers) if "publication" in h or "title" in h or "citation" in h), None)
            if pub_idx is None:
                pub_idx = 1 if len(headers) > 1 else 0
            is_conference = any(token in current_subheading for token in CONFERENCE_TOKENS)
            for row in block.table_data[1:]:
                if len(row) <= pub_idx:
                    continue
                year = ""
                if year_idx is not None and year_idx < len(row):
                    year = strip_markdown(row[year_idx]).strip()
                pub_text = row[pub_idx].strip()

                doi_match = DOI_LINK_RE.search(pub_text)
                doi_url = doi_match["url"] if doi_match else ""
                pub_text_clean = ITEM_LINK_RE.sub("", pub_text).strip(" .")

                match = PUBLICATION_RE.match(pub_text_clean)
                if not match:
                    continue
                authors = parse_authors(match.group("authors"), person_id)
                title = strip_markdown(match.group("title")).strip(" .")
                venue = strip_markdown(match.group("venue")).strip()
                volume = strip_markdown(match.group("rest")).strip(" .,")
                if not title or not venue:
                    continue

                pages = ""
                publication_event: dict[str, object] | None = None
                is_part_of: dict[str, object] | None = None
                if is_conference:
                    # isPartOf expects a CreativeWork; an event belongs under "publication".
                    publication_event = {
                        "@type": "PublicationEvent",
                        "name": venue,
                    }
                    pages_match = PAGES_RE.match(volume)
                    pages = pages_match["pages"] if pages_match else ""
                else:
                    periodical: dict[str, object] = {
                        "@type": "Periodical",
                        "name": venue,
                    }
                    is_part_of = periodical
                    vi_match = VOLUME_ISSUE_RE.match(volume)
                    if vi_match:
                        is_part_of = {
                            "@type": "PublicationVolume",
                            "volumeNumber": vi_match["volume"],
                            "isPartOf": is_part_of,
                        }
                        if vi_match["issue"]:
                            is_part_of = {
                                "@type": "PublicationIssue",
                                "issueNumber": vi_match["issue"],
                                "isPartOf": is_part_of,
                            }
                        pages = vi_match["pages"] or ""

                article: dict[str, object] = {
                    "@type": "ScholarlyArticle",
                    "headline": title,
                    "name": title,
                    "author": authors,
                }
                if is_part_of is not None:
                    article["isPartOf"] = is_part_of
                if publication_event is not None:
                    article["publication"] = publication_event
                if pages:
                    article["pagination"] = pages
                if year:
                    article["datePublished"] = year
                if doi_url:
                    article["sameAs"] = doi_url
                    doi_match = DOI_VALUE_RE.search(doi_url)
                    if doi_match:
                        article["identifier"] = {
                            "@type": "PropertyValue",
                            "propertyID": "DOI",
                            "value": doi_match.group(1),
                        }
                publications.append(article)
    return publications


# schema.org defines no Patent type, so patents are CreativeWork nodes that point
# at the Wikidata item for "patent" through additionalType.
PATENT_ADDITIONAL_TYPE = "https://www.wikidata.org/wiki/Q253623"
PATENT_NUMBER_RE = re.compile(r"/patent/([A-Z0-9]+)(?:/|$)")
PATENT_BADGE_YEAR_RE = re.compile(r"Granted[_\s]*(\d{4})")
PATENT_NAME_RE = re.compile(r"\*\*([^*]+)\*\*")
# "**Name** (with T. H.-K. Kang)": the co-inventors.
PATENT_WITH_RE = re.compile(r"\*\*\s*\(with ([^)]+)\)")
PROJECT_RE = re.compile(
    r"^\*\*(?P<name>[^*]+)\*\*\s*\((?P<period>[^)]+)\)\s*:\s*(?P<funder>.+?)\s*$"
)


def extract_research_projects(profile: Profile, person_id: str) -> list[dict[str, object]]:
    projects: list[dict[str, object]] = []
    for section in profile.sections:
        heading = section.heading.lower()
        if not heading_has(heading, ("project", "funding", "grant")):
            continue
        for block in section.blocks:
            if block.kind not in {"list", "ordered_list"}:
                continue
            for item in block.items:
                match = PROJECT_RE.match(item.strip())
                if not match:
                    continue
                name = strip_markdown(match.group("name")).strip()
                period = match.group("period").strip()
                funder = strip_markdown(match.group("funder")).strip()
                if not name:
                    continue
                project: dict[str, object] = {
                    "@type": "ResearchProject",
                    "name": name,
                    "member": {"@id": person_id},
                }
                # Parse period like "2021-2027" or "2024"
                period_parts = period.split("-")
                if len(period_parts) == 2 and period_parts[0].strip().isdigit() and period_parts[1].strip().isdigit():
                    project["foundingDate"] = period_parts[0].strip()
                    project["dissolutionDate"] = period_parts[1].strip()
                elif period_parts[0].strip().isdigit():
                    project["foundingDate"] = period_parts[0].strip()
                if funder:
                    project["funder"] = {
                        "@type": "Organization",
                        "name": funder,
                    }
                projects.append(project)
    return projects


def extract_patents(profile: Profile, person_id: str) -> list[dict[str, object]]:
    patents: list[dict[str, object]] = []
    for section in profile.sections:
        heading = section.heading.lower()
        if "patent" not in heading:
            continue
        for block in section.blocks:
            if block.kind != "paragraph" or not block.items:
                continue
            text = block.items[0]
            name_m = PATENT_NAME_RE.search(text)
            link_m = ITEM_LINK_RE.search(text)
            if not name_m:
                continue
            name = name_m.group(1).strip()
            patent: dict[str, object] = {
                "@type": "CreativeWork",
                "additionalType": PATENT_ADDITIONAL_TYPE,
                "name": name,
                "creator": {"@id": person_id},
            }
            if link_m:
                url = link_m["url"]
                patent["url"] = url
                num_m = PATENT_NUMBER_RE.search(url)
                if num_m:
                    patent["identifier"] = {
                        "@type": "PropertyValue",
                        "propertyID": "patent number",
                        "value": num_m.group(1),
                    }
            with_m = PATENT_WITH_RE.search(text)
            if with_m:
                patent["creator"] = [{"@id": person_id}, *parse_authors(with_m.group(1), person_id)]
            year_m = PATENT_BADGE_YEAR_RE.search(text)
            if year_m:
                patent["datePublished"] = year_m.group(1)
            patents.append(patent)
    return patents


def build_structured_data(
    profile: Profile,
    page_title: str,
    description: str,
    canonical_url: str,
    og_image_url: str,
    links: list[Link],
    tags: list[str],
    generated_at: datetime | None,
    homepage_url: str | None = None,
) -> str:
    # The page is canonical for itself; the person is identified by their homepage,
    # which the main site also uses, so search engines can merge the two.
    homepage_url = homepage_url or canonical_url
    page_id = f"{canonical_url}#webpage"
    person_id = f"{homepage_url}#person"
    image_id = f"{canonical_url}#primaryimage"
    website_id = f"{SITE_URL.rstrip('/')}/#website"
    same_as = [
        link.href
        for link in links
        # Other profiles of the person; a page or file on their own site, such as a CV, is not one.
        if link.href.startswith("http") and not f"{link.href.rstrip('/')}/".startswith(f"{homepage_url.rstrip('/')}/")
    ]
    if GITHUB_PROFILE_URL not in same_as:
        same_as.append(GITHUB_PROFILE_URL)
    email = next((link.href.removeprefix("mailto:") for link in links if link.href.startswith("mailto:")), None)
    knows_about = collect_knows_about(profile, tags)

    graph: list[dict[str, object]] = [
        {
            "@type": "WebSite",
            "@id": website_id,
            "url": SITE_URL,
            "name": profile.title,
            "description": description,
            "inLanguage": "en",
            "publisher": {"@id": person_id},
        },
        {
            "@type": "ProfilePage",
            "@id": page_id,
            "url": canonical_url,
            "name": page_title,
            "description": description,
            "inLanguage": "en",
            "isPartOf": {"@id": website_id},
            "about": {"@id": person_id},
            "mainEntity": {"@id": person_id},
            "primaryImageOfPage": {"@id": image_id},
        },
        {
            "@type": "ImageObject",
            "@id": image_id,
            "url": og_image_url,
            "contentUrl": og_image_url,
            "width": OG_IMAGE_WIDTH,
            "height": OG_IMAGE_HEIGHT,
            "caption": build_og_image_alt(profile),
        },
        {
            "@type": "Person",
            "@id": person_id,
            "name": profile.title,
            "url": homepage_url,
            "description": description,
        },
    ]

    person = graph[-1]
    if profile.alternate_name:
        person["alternateName"] = [profile.alternate_name]
    name_parts = profile.title.split()
    if len(name_parts) >= 2:
        person["familyName"] = name_parts[-1]
        person["givenName"] = " ".join(name_parts[:-1])
    if same_as:
        person["sameAs"] = same_as
    if email:
        person["email"] = email
    if knows_about:
        person["knowsAbout"] = knows_about
    job_title = extract_job_title(profile)
    if job_title:
        person["jobTitle"] = job_title
    awards = extract_awards(profile)
    if awards:
        person["award"] = awards

    credentials = extract_credentials(profile)
    if credentials:
        # A degree in progress gives the affiliation below, but it is not yet a
        # credential and its student is not yet an alumnus.
        earned = [cred for cred in credentials if not cred.pop(IN_PROGRESS_KEY, False)]
        if earned:
            person["hasCredential"] = earned
        seen_institutions: set[str] = set()
        alumni_of: list[dict[str, str]] = []
        for cred in earned:
            institution_name = cred["recognizedBy"]["name"]  # type: ignore[index]
            if institution_name in seen_institutions:
                continue
            seen_institutions.add(institution_name)
            alumni_of.append({
                "@type": cred["recognizedBy"]["@type"],  # type: ignore[index]
                "name": institution_name,
            })
        if alumni_of:
            person["alumniOf"] = alumni_of
        # The first credential is treated as the current affiliation (the README convention
        # is most-recent-first, so the first listed degree is the one in progress).
        first_institution = credentials[0]["recognizedBy"]["name"]  # type: ignore[index]
        person["affiliation"] = {
            "@type": "CollegeOrUniversity",
            "name": first_institution,
        }

    patents = extract_patents(profile, person_id)
    publications = extract_publications(profile, person_id)

    # One node per co-author, shared by papers and patents.
    base = person_id.rsplit("#", 1)[0]
    co_authors: dict[str, dict[str, object]] = {}

    def linked(people: list[dict[str, object]]) -> list[dict[str, object]]:
        references: list[dict[str, object]] = []
        for person in people:
            if "name" in person:
                written = str(person["name"])
                name = AUTHOR_ALIASES.get(written, written)
                if name not in co_authors:
                    # slugify falls back to "section" for a name without Latin letters.
                    slug = slugify(name)
                    if slug == "section":
                        slug = f"co-author-{len(co_authors) + 1}"
                    co_authors[name] = {"@type": "Person", "@id": f"{base}#person-{slug}", "name": name}
                    aliases = sorted(alias for alias, target in AUTHOR_ALIASES.items() if target == name)
                    if aliases:
                        co_authors[name]["alternateName"] = aliases
                person = {"@id": co_authors[name]["@id"]}
            references.append(person)
        return references

    for patent in patents:
        if isinstance(patent["creator"], list):
            patent["creator"] = linked(patent["creator"])
    for article in publications:
        article["author"] = linked(article["author"])  # type: ignore[arg-type]
    graph.extend(patents)
    graph.extend(extract_research_projects(profile, person_id))
    graph.extend(co_authors.values())
    graph.extend(publications)

    if generated_at is not None:
        graph[1]["dateModified"] = generated_at.replace(microsecond=0).isoformat()

    payload = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False)
    # The JSON sits inside a <script> element, where "</script>" or "<!--" in any
    # README-derived string would end or corrupt the block. Escaping "<" prevents that.
    return payload.replace("<", "\\u003c")


def render_site_artifacts(
    markdown: str,
    generated_at: datetime | None = None,
    asset_base_url: str = PAGES_URL,
) -> SiteArtifacts:
    built_at = generated_at.astimezone(UTC) if generated_at is not None else None
    profile = parse_profile(markdown)
    links = sorted(extract_links(profile), key=lambda link: build_cta_priority(link.label))
    tags = extract_tags(profile)
    description = summarize_description(profile, tags)
    page_title = f"{profile.title} | Research Profile"
    # Lighthouse and search engines reject a canonical that points at a different page,
    # so the page is canonical for itself; the README's Profile Site link is the homepage.
    homepage_url = pick_primary_url(links)
    canonical_url = asset_base_url
    og_image_alt = build_og_image_alt(profile)
    keywords = build_keywords(profile, tags)
    if built_at is not None:
        generated_label = built_at.strftime("%Y-%m-%d %H:%M UTC")
        build_stamp_html = (
            f' Updated <time datetime="{built_at.strftime("%Y-%m-%dT%H:%MZ")}" title="{generated_label}">'
            f'{built_at.strftime("%Y-%m-%d")}</time>'
        )
    else:
        build_stamp_html = ""
    output_metrics = build_output_metrics(profile)
    metrics = output_metrics or build_metric_cards(profile, links, tags)
    og_image = render_og_image(profile, description, metrics)
    # Chats and social sites keep a preview image for as long as its address stays the same.
    og_version = hashlib.sha256(og_image.encode("utf-8")).hexdigest()[:8]
    og_image_url = f"{urljoin(asset_base_url, OG_RASTER_FILENAME)}?v={og_version}"

    # Every badge link in the header becomes a button. Without badges, the first links fill in.
    header_hrefs = {
        normalize_href(match[2])
        for block in profile.intro_blocks
        for item in block.items
        for match in LINKED_IMAGE_RE.findall(item)
    }
    cta_links = [link for link in links if link.href in header_hrefs] or links[:5]
    cta_hrefs = {link.href for link in cta_links}

    def duplicates_cta(block: Block) -> bool:
        if block.kind != "paragraph" or not is_media_only_text(block.items[0]):
            return False
        hrefs = {normalize_href(match[2]) for match in LINKED_IMAGE_RE.findall(block.items[0])}
        return bool(hrefs) and hrefs <= cta_hrefs

    intro_blocks = [block for block in profile.intro_blocks if not duplicates_cta(block)]
    # "**Role | Institution**" as the first line of text is the role line under the name.
    role_html = ""
    for position, block in enumerate(intro_blocks):
        if block.kind != "paragraph" or is_media_only_text(block.items[0]):
            continue
        role = ROLE_LINE_RE.match(block.items[0].strip())
        if role:
            parts = [part.strip() for part in role.group(1).split(" | ") if part.strip()]
            role_html = (
                '\n            <p class="hero-role">'
                + " ".join(f"<span>{render_inline(part)}</span>" for part in parts)
                + "</p>"
            )
            del intro_blocks[position]
        break
    intro_html = without_work_ids(render_blocks(intro_blocks))
    if not intro_html and not role_html:
        intro_html = "<p>Profile content is maintained in README.md.</p>"
    if intro_html:
        intro_html = f'\n            <div class="hero-intro">{intro_html}</div>'

    footer_contact_html = ""
    if profile.footer_blocks:
        footer_contact_html = f'\n        <div class="footer-contact">{without_work_ids(render_blocks(profile.footer_blocks))}</div>'

    cta_html = ""
    for index, link in enumerate(cta_links):
        safe_href = html.escape(link.href, quote=True)
        target = ' target="_blank" rel="noreferrer"' if link.href.startswith("http") else ""
        button_class = "button button-primary" if index == 0 else "button button-secondary"
        # The README's "Profile Site" badge leads away from this page, which is a profile site itself.
        label = "Homepage" if is_profile_site(link) else link.label
        cta_html += f'<a class="{button_class}" href="{safe_href}"{target}>{html.escape(label)}</a>'
    if not cta_html:
        cta_html = f'<a class="button button-primary" href="{html.escape(REPO_URL, quote=True)}" target="_blank" rel="noreferrer">Repository</a>'

    nav_html = "".join(
        f'<a href="#{section.anchor}">{html.escape(section.heading)}</a>'
        for section in profile.sections
    )
    metric_html = render_output_rows(metrics)
    for section in profile.sections:
        if section_variant(section) == "focus":
            section.themes = build_themes(profile, section)
    section_html = textwrap.indent(
        "\n".join(
            render_section(section, span_class)
            for section, span_class in zip(profile.sections, layout_section_spans(profile.sections))
        ),
        "        ",
    )

    # Keep an item's id only where a research area links to it, and only on its first row.
    linked_work = set(re.findall(r'href="#(work_[^"]*)"', section_html))

    def linked_once(match: re.Match[str]) -> str:
        if match.group(1) not in linked_work:
            return ""
        linked_work.remove(match.group(1))
        return match.group(0)

    section_html = re.sub(r' id="(work_[^"]*)"', linked_once, section_html)

    nav_section_html = ""
    content_section_html = ""
    if profile.sections:
        nav_section_html = f'<div class="nav-wrap"><nav class="nav" aria-label="Section navigation">{nav_html}</nav></div>'
        content_section_html = textwrap.dedent(
            f"""
            <section class="content-grid" id="profile_sections" tabindex="-1">
{section_html}
            </section>
            """
        ).strip()

    latest = latest_news_item(profile)
    latest_html = ""
    if latest:
        latest_html = f'\n          <p class="hero-latest"><span class="hero-latest-label">Latest</span> {render_inline(latest)}</p>'

    if output_metrics:
        hero_side_heading = OG_PANEL_TITLE
    elif tags:
        # A no-break space keeps each separator on the line of the theme before it.
        hero_side_heading = "\u00a0· ".join(tags[:4])
    else:
        hero_side_heading = page_title

    alt_name_html = ""
    if profile.alternate_name:
        lang = ' lang="ko"' if HANGUL_RE.search(profile.alternate_name) else ""
        alt_name_html = f' <span class="hero-alt-name"{lang}>{html.escape(profile.alternate_name)}</span>'

    name_parts = profile.title.split()
    if len(name_parts) >= 2:
        profile_last_name = name_parts[-1]
        profile_first_name = " ".join(name_parts[:-1])
    else:
        profile_last_name = ""
        profile_first_name = profile.title

    structured_data = build_structured_data(
        profile=profile,
        page_title=page_title,
        description=description,
        canonical_url=canonical_url,
        og_image_url=og_image_url,
        links=links,
        tags=tags,
        generated_at=built_at,
        homepage_url=homepage_url,
    )

    replacements = {
        "__PAGE_TITLE__": html.escape(page_title),
        "__TITLE__": html.escape(profile.title),
        "__ALT_NAME_HTML__": alt_name_html,
        "__DESCRIPTION__": html.escape(description, quote=True),
        "__KEYWORDS__": html.escape(keywords, quote=True),
        "__THEME_COLOR_LIGHT__": THEME_COLOR_LIGHT,
        "__THEME_COLOR_DARK__": THEME_COLOR_DARK,
        "__CANONICAL_URL__": html.escape(canonical_url, quote=True),
        "__SITE_LOCALE__": SITE_LOCALE,
        "__OG_IMAGE_URL__": html.escape(og_image_url, quote=True),
        "__OG_IMAGE_ALT__": html.escape(og_image_alt, quote=True),
        "__MODIFIED_META__": (
            f'    <meta property="article:modified_time" content="{built_at.replace(microsecond=0).isoformat().replace("+00:00", "Z")}" />'
            if built_at is not None
            else ""
        ),
        "__PAGE_SCRIPT__": PAGE_SCRIPT,
        "__STRUCTURED_DATA__": structured_data,
        "__ROLE_HTML__": role_html,
        "__INTRO_HTML__": intro_html,
        "__CTA_HTML__": cta_html,
        "__METRIC_HTML__": metric_html,
        "__LATEST_HTML__": latest_html,
        "__NAV_SECTION__": nav_section_html,
        "__CONTENT_SECTION__": content_section_html,
        "__BUILD_STAMP_HTML__": build_stamp_html,
        "__FOOTER_CONTACT_HTML__": footer_contact_html,
        "__HERO_SIDE_HEADING__": html.escape(hero_side_heading),
        "__PROFILE_FIRST_NAME__": html.escape(profile_first_name, quote=True),
        "__PROFILE_LAST_NAME__": html.escape(profile_last_name, quote=True),
        "__REPO_URL__": html.escape(REPO_URL, quote=True),
    }

    # The policy is built from the template's own scripts, so one that README text brings in is not allowed.
    own_scripts = HTML_TEMPLATE
    for token in ("__PAGE_SCRIPT__", "__THEME_COLOR_LIGHT__", "__THEME_COLOR_DARK__"):
        own_scripts = own_scripts.replace(token, replacements[token])
    output = HTML_TEMPLATE
    for token, value in replacements.items():
        output = output.replace(token, value)
    output = output.replace("__CSP_META__", f'    <meta http-equiv="Content-Security-Policy" content="{build_csp(own_scripts)}" />')

    favicon_letter = profile.title[0].upper() if profile.title else "?"
    favicon = render_favicon(favicon_letter)

    return SiteArtifacts(
        html=output,
        og_image=og_image,
        favicon=favicon,
        nojekyll="",
        canonical_url=canonical_url,
        og_image_url=og_image_url,
    )


INLINE_SCRIPT_RE = re.compile(r"<script>(.*?)</script>", re.DOTALL)


def build_csp(page: str) -> str:
    """A Content Security Policy that allows only this page's own inline scripts.

    Executable inline scripts are allowed by their SHA-256 hash, so any script
    that README text might smuggle into the page would not run. The JSON-LD
    block is data, not code, and needs no hash. Styles stay inline, fonts and
    the favicon are first-party, images may come from any https origin
    because README images are external, and fetches stay on this origin.
    """
    hashes = " ".join(
        "'sha256-" + base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii") + "'"
        for script in INLINE_SCRIPT_RE.findall(page)
    )
    directives = [
        "default-src 'self'",
        f"script-src {hashes}" if hashes else "script-src 'none'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' https: data:",
        "font-src 'self'",
        # Same-origin fetches only. Lighthouse and other audit tools fetch /robots.txt
        # from inside the page, and 'none' made them report it as missing.
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'none'",
    ]
    return "; ".join(directives)


def render_favicon(letter: str) -> str:
    safe_letter = html.escape(letter[:1])
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">',
        '  <rect width="32" height="32" rx="6" fill="#ca5a3f"/>',
        f'  <text x="16" y="22" font-family="Georgia, \'Times New Roman\', serif" font-size="20" font-weight="700" fill="#f8f2ea" text-anchor="middle">{safe_letter}</text>',
        '</svg>',
        '',
    ]
    return "\n".join(lines)


def render_site(markdown: str, generated_at: datetime | None = None) -> str:
    return render_site_artifacts(markdown, generated_at=generated_at).html


def build(
    readme_path: Path = README_PATH,
    output_path: Path = OUTPUT_PATH,
    generated_at: datetime | None = None,
) -> str:
    markdown = readme_path.read_text(encoding="utf-8")
    artifacts = render_site_artifacts(markdown, generated_at=generated_at)
    output_dir = output_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path.write_text(artifacts.html, encoding="utf-8")
    (output_dir / OG_IMAGE_FILENAME).write_text(artifacts.og_image, encoding="utf-8")
    (output_dir / FAVICON_FILENAME).write_text(artifacts.favicon, encoding="utf-8")
    (output_dir / NOJEKYLL_FILENAME).write_text(artifacts.nojekyll, encoding="utf-8")
    copy_fonts(output_dir)

    return artifacts.html


def copy_fonts(output_dir: Path, fonts_dir: Path = FONTS_DIR) -> None:
    """Copy the self-hosted font files and their licenses next to the page."""
    if not fonts_dir.is_dir():
        return
    target = output_dir / FONTS_OUTPUT_DIRNAME
    target.mkdir(parents=True, exist_ok=True)
    for source in sorted(fonts_dir.iterdir()):
        if source.suffix in {".woff2", ".txt"}:
            shutil.copyfile(source, target / source.name)


def _readme_git_mtime() -> datetime | None:
    try:
        import subprocess
        result = subprocess.run(
            ["git", "log", "-1", "--format=%cI", "--", str(README_PATH)],
            capture_output=True,
            text=True,
            check=False,
            cwd=str(README_PATH.parent),
        )
        stamp = result.stdout.strip()
        if not stamp:
            return None
        return datetime.fromisoformat(stamp).astimezone(UTC)
    except (OSError, ValueError):
        return None


if __name__ == "__main__":
    build(generated_at=_readme_git_mtime())
