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
THEME_COLOR = "#102522"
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
class MetricCard:
    value: str
    label: str
    detail: str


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
    <meta name="theme-color" content="__THEME_COLOR__" />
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
        size-adjust: 109%;
        ascent-override: 97.8%;
        descent-override: 27.5%;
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

      :root {
        color-scheme: light dark;
        --bg: #f6efe3;
        --bg-alt: #fcf8f2;
        --surface: rgba(255, 251, 245, 0.88);
        --surface-strong: rgba(255, 255, 255, 0.96);
        --surface-dark: #132522;
        --ink: #102522;
        --muted: #556762;
        --line: rgba(16, 37, 34, 0.12);
        --accent: #ca5a3f;
        --accent-text: #a8452d;
        --accent-soft: rgba(202, 90, 63, 0.14);
        --teal: #0f766e;
        --teal-soft: rgba(15, 118, 110, 0.14);
        --gold: #d1a654;
        --shadow-lg: 0 24px 72px rgba(16, 37, 34, 0.12);
        --shadow-md: 0 16px 42px rgba(16, 37, 34, 0.08);
        --ink-003: rgba(16, 37, 34, 0.03);
        --ink-004: rgba(16, 37, 34, 0.04);
        --ink-005: rgba(16, 37, 34, 0.05);
        --ink-008: rgba(16, 37, 34, 0.08);
        --ink-010: rgba(16, 37, 34, 0.10);
        --ink-016: rgba(16, 37, 34, 0.16);
        --ink-018: rgba(16, 37, 34, 0.18);
        --ink-028: rgba(16, 37, 34, 0.28);
        --white-008: rgba(255, 255, 255, 0.08);
        --white-076: rgba(255, 255, 255, 0.76);
        --white-078: rgba(255, 255, 255, 0.78);
        --white-084: rgba(255, 255, 255, 0.84);
        --white-088: rgba(255, 255, 255, 0.88);
        --white-090: rgba(255, 255, 255, 0.90);
        --white-092: rgba(255, 255, 255, 0.92);
        --hero-main-bg: linear-gradient(180deg, rgba(255, 255, 255, 0.9), rgba(255, 252, 247, 0.72));
        --body-bg:
          radial-gradient(circle at top left, rgba(202, 90, 63, 0.12), transparent 28%),
          radial-gradient(circle at 88% 8%, rgba(15, 118, 110, 0.10), transparent 26%),
          linear-gradient(180deg, #f6efe3 0%, #fcf8f2 54%, #f6efe3 100%);
        --grid-line: rgba(16, 37, 34, 0.05);
        --hero-after-bg: rgba(15, 118, 110, 0.06);
      }

      @media (prefers-color-scheme: dark) {
        :root:not([data-theme="light"]) {
          --bg: #0f1c1a;
          --bg-alt: #132522;
          --surface: rgba(26, 51, 48, 0.88);
          --surface-strong: rgba(30, 58, 54, 0.96);
          --surface-dark: #0a1412;
          --ink: #f8f2ea;
          --muted: #8fa69e;
          --line: rgba(248, 242, 234, 0.12);
          --accent: #e07050;
          --accent-text: #f29a7f;
          --accent-soft: rgba(224, 112, 80, 0.16);
          --teal: #2dd4bf;
          --teal-soft: rgba(45, 212, 191, 0.14);
          --gold: #d1a654;
          --shadow-lg: 0 24px 72px rgba(0, 0, 0, 0.32);
          --shadow-md: 0 16px 42px rgba(0, 0, 0, 0.22);
          --ink-003: rgba(248, 242, 234, 0.03);
          --ink-004: rgba(248, 242, 234, 0.04);
          --ink-005: rgba(248, 242, 234, 0.05);
          --ink-008: rgba(248, 242, 234, 0.08);
          --ink-010: rgba(248, 242, 234, 0.10);
          --ink-016: rgba(248, 242, 234, 0.16);
          --ink-018: rgba(248, 242, 234, 0.18);
          --ink-028: rgba(248, 242, 234, 0.28);
          --white-008: rgba(26, 51, 48, 0.08);
          --white-076: rgba(26, 51, 48, 0.76);
          --white-078: rgba(26, 51, 48, 0.78);
          --white-084: rgba(26, 51, 48, 0.84);
          --white-088: rgba(26, 51, 48, 0.88);
          --white-090: rgba(26, 51, 48, 0.90);
          --white-092: rgba(26, 51, 48, 0.92);
          --hero-main-bg: linear-gradient(180deg, rgba(26, 51, 48, 0.9), rgba(20, 42, 38, 0.72));
          --body-bg:
            radial-gradient(circle at top left, rgba(224, 112, 80, 0.12), transparent 28%),
            radial-gradient(circle at 88% 8%, rgba(45, 212, 191, 0.10), transparent 26%),
            linear-gradient(180deg, #0a1412 0%, #0f1c1a 54%, #0a1412 100%);
          --grid-line: rgba(248, 242, 234, 0.05);
          --hero-after-bg: rgba(45, 212, 191, 0.06);
          --section-links-bg: linear-gradient(180deg, rgba(22, 46, 42, 0.94), rgba(18, 38, 34, 0.76));
          --section-focus-bg:
            radial-gradient(circle at top right, rgba(45, 212, 191, 0.08), transparent 38%),
            linear-gradient(180deg, rgba(22, 46, 42, 0.94), rgba(18, 38, 34, 0.78));
          --section-collab-bg:
            radial-gradient(circle at top left, rgba(224, 112, 80, 0.10), transparent 34%),
            linear-gradient(180deg, rgba(22, 46, 42, 0.94), rgba(18, 38, 34, 0.74));
        }
      }

      :root[data-theme="light"] { color-scheme: light; }

      :root[data-theme="dark"] {
        color-scheme: dark;
        --bg: #0f1c1a;
        --bg-alt: #132522;
        --surface: rgba(26, 51, 48, 0.88);
        --surface-strong: rgba(30, 58, 54, 0.96);
        --surface-dark: #0a1412;
        --ink: #f8f2ea;
        --muted: #8fa69e;
        --line: rgba(248, 242, 234, 0.12);
        --accent: #e07050;
        --accent-text: #f29a7f;
        --accent-soft: rgba(224, 112, 80, 0.16);
        --teal: #2dd4bf;
        --teal-soft: rgba(45, 212, 191, 0.14);
        --gold: #d1a654;
        --shadow-lg: 0 24px 72px rgba(0, 0, 0, 0.32);
        --shadow-md: 0 16px 42px rgba(0, 0, 0, 0.22);
        --ink-003: rgba(248, 242, 234, 0.03);
        --ink-004: rgba(248, 242, 234, 0.04);
        --ink-005: rgba(248, 242, 234, 0.05);
        --ink-008: rgba(248, 242, 234, 0.08);
        --ink-010: rgba(248, 242, 234, 0.10);
        --ink-016: rgba(248, 242, 234, 0.16);
        --ink-018: rgba(248, 242, 234, 0.18);
        --ink-028: rgba(248, 242, 234, 0.28);
        --white-008: rgba(26, 51, 48, 0.08);
        --white-076: rgba(26, 51, 48, 0.76);
        --white-078: rgba(26, 51, 48, 0.78);
        --white-084: rgba(26, 51, 48, 0.84);
        --white-088: rgba(26, 51, 48, 0.88);
        --white-090: rgba(26, 51, 48, 0.90);
        --white-092: rgba(26, 51, 48, 0.92);
        --hero-main-bg: linear-gradient(180deg, rgba(26, 51, 48, 0.9), rgba(20, 42, 38, 0.72));
        --body-bg:
          radial-gradient(circle at top left, rgba(224, 112, 80, 0.12), transparent 28%),
          radial-gradient(circle at 88% 8%, rgba(45, 212, 191, 0.10), transparent 26%),
          linear-gradient(180deg, #0a1412 0%, #0f1c1a 54%, #0a1412 100%);
        --grid-line: rgba(248, 242, 234, 0.05);
        --hero-after-bg: rgba(45, 212, 191, 0.06);
        --section-links-bg: linear-gradient(180deg, rgba(22, 46, 42, 0.94), rgba(18, 38, 34, 0.76));
        --section-focus-bg:
          radial-gradient(circle at top right, rgba(45, 212, 191, 0.08), transparent 38%),
          linear-gradient(180deg, rgba(22, 46, 42, 0.94), rgba(18, 38, 34, 0.78));
        --section-collab-bg:
          radial-gradient(circle at top left, rgba(224, 112, 80, 0.10), transparent 34%),
          linear-gradient(180deg, rgba(22, 46, 42, 0.94), rgba(18, 38, 34, 0.74));
      }

      * {
        box-sizing: border-box;
      }

      html {
        scroll-behavior: smooth;
      }

      body {
        margin: 0;
        min-height: 100vh;
        font-family: "Manrope", "Manrope Fallback", sans-serif;
        color: var(--ink);
        background: var(--body-bg);
      }

      body::before {
        content: "";
        position: fixed;
        inset: 0;
        pointer-events: none;
        opacity: 0.34;
        background-image:
          linear-gradient(var(--grid-line) 1px, transparent 1px),
          linear-gradient(90deg, var(--grid-line) 1px, transparent 1px);
        background-size: 28px 28px;
        mask-image: linear-gradient(180deg, rgba(0, 0, 0, 1), transparent 92%);
      }

      a {
        color: inherit;
      }

      code {
        padding: 0.12rem 0.36rem;
        border-radius: 0.5rem;
        background: var(--ink-008);
        font-family: "SFMono-Regular", "SF Mono", Menlo, Consolas, monospace;
        font-size: 0.92em;
      }

      img {
        max-width: 100%;
        height: auto;
      }

      .page {
        position: relative;
        width: min(1160px, calc(100vw - 32px));
        margin: 0 auto;
        padding: 28px 0 56px;
      }

      .hero {
        display: grid;
        grid-template-columns: minmax(0, 1.55fr) minmax(320px, 0.95fr);
        gap: 22px;
        align-items: stretch;
      }

      .hero-main,
      .hero-side,
      .section-card {
        animation: rise-in 720ms cubic-bezier(0.16, 1, 0.3, 1) both;
      }

      .hero-main,
      .hero-side,
      .section-card {
        border: 1px solid var(--line);
        border-radius: 32px;
        box-shadow: var(--shadow-lg);
      }

      .hero-main {
        position: relative;
        overflow: hidden;
        padding: 36px;
        background:
          radial-gradient(circle at 8% 0%, var(--accent-soft), transparent 26%),
          var(--hero-main-bg);
        backdrop-filter: blur(18px);
      }

      .hero-main::after {
        content: "";
        position: absolute;
        inset: auto -60px -60px auto;
        width: 220px;
        height: 220px;
        border-radius: 999px;
        background: var(--hero-after-bg);
      }

      .hero-side {
        padding: 26px;
        background:
          linear-gradient(180deg, #152926 0%, #0d1a18 100%);
        color: #f8f2ea;
        overflow: hidden;
      }

      .eyebrow,
      .section-label,
      .footer-note {
        margin: 0;
        font-size: 0.76rem;
        font-weight: 800;
        letter-spacing: 0.16em;
        text-transform: uppercase;
      }

      .eyebrow {
        display: inline-flex;
        align-items: center;
        gap: 10px;
        color: var(--muted);
      }

      .eyebrow::before {
        content: "";
        width: 34px;
        height: 1px;
        background: var(--ink-028);
      }

      .hero-title {
        margin: 18px 0 0;
        font-family: "Fraunces", "Fraunces Fallback", serif;
        font-size: clamp(3.1rem, 7vw, 5.8rem);
        line-height: 0.92;
        letter-spacing: -0.06em;
      }

      .hero-alt-name {
        display: block;
        margin-top: 12px;
        font-family: "Manrope", "Manrope Fallback", "Apple SD Gothic Neo", "Noto Sans KR", "Malgun Gothic", sans-serif;
        font-size: clamp(1.15rem, 2.2vw, 1.5rem);
        font-weight: 700;
        line-height: 1.2;
        letter-spacing: 0.04em;
        color: var(--muted);
      }

      .hero-copy {
        position: relative;
        z-index: 1;
      }

      /* Keeps the label's line clear of the theme toggle in the corner. */
      .hero-copy > .eyebrow {
        padding-right: 56px;
      }

      .hero-intro {
        max-width: 54rem;
        margin-top: 18px;
      }

      .hero-intro p {
        margin: 0 0 14px;
        color: var(--muted);
        font-size: 1.03rem;
        line-height: 1.85;
      }

      .media-group {
        display: flex;
        flex-wrap: wrap;
        gap: 12px;
        align-items: center;
        margin: 0 0 16px;
      }

      .media-group-badges {
        gap: 10px;
      }

      .media-group-stats {
        align-items: stretch;
      }

      .media-group-banner,
      .media-group-snake {
        display: grid;
      }

      .image-link,
      .image-link:hover,
      .image-link:focus-visible {
        display: inline-flex;
        text-decoration: none;
        transform: none;
      }

      .markdown-image {
        display: block;
        border-radius: 18px;
        border: 1px solid var(--ink-008);
        background: var(--white-090);
      }

      .markdown-image-badge {
        border: none;
        border-radius: 999px;
        background: transparent;
      }

      .section-body p .markdown-image-badge {
        display: inline-block;
        margin-right: 8px;
        vertical-align: -4px;
      }

      .badge-chip {
        display: inline-flex;
        flex-wrap: wrap;
        max-width: 100%;
        margin-right: 8px;
        border-radius: 11px;
        overflow: hidden;
        font-size: 0.72rem;
        font-weight: 700;
        line-height: 1.6;
        letter-spacing: 0.01em;
        vertical-align: 1px;
        overflow-wrap: anywhere;
      }

      .nowrap {
        white-space: nowrap;
      }

      .badge-chip > span {
        padding: 0 7px;
        color: #ffffff;
      }

      .badge-chip-label {
        background-color: #4a4a4a;
      }

      .markdown-image-stats {
        width: min(100%, 420px);
        box-shadow: var(--shadow-md);
      }

      .markdown-image-banner,
      .markdown-image-snake {
        width: 100%;
        box-shadow: var(--shadow-md);
      }

      .tag-list,
      .cta-row,
      .nav {
        display: flex;
        flex-wrap: wrap;
        gap: 10px;
      }

      .tag-list {
        margin-top: 24px;
      }

      .tag {
        display: inline-flex;
        align-items: center;
        min-height: 38px;
        padding: 0 14px;
        border-radius: 999px;
        border: 1px solid var(--ink-008);
        background: var(--white-084);
        font-size: 0.92rem;
        font-weight: 700;
      }

      .cta-row {
        margin-top: 24px;
      }

      .button {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        min-height: 48px;
        padding: 0 18px;
        border-radius: 999px;
        border: 1px solid transparent;
        text-decoration: none;
        font-weight: 800;
        transition: transform 160ms ease, box-shadow 160ms ease, background-color 160ms ease;
      }

      .button:hover,
      .button:focus-visible,
      .nav a:hover,
      .nav a:focus-visible,
      .link-card:hover,
      .link-card:focus-visible {
        transform: translateY(-2px);
      }

      .button-primary {
        background: var(--ink);
        color: var(--bg);
        box-shadow: 0 16px 30px var(--ink-016);
      }

      .button-secondary {
        background: var(--white-078);
        border-color: var(--ink-010);
      }

      .hero-side > * {
        position: relative;
        z-index: 1;
      }

      .hero-side::after {
        content: "";
        position: absolute;
        inset: auto -50px -40px auto;
        width: 160px;
        height: 160px;
        border-radius: 999px;
        background: var(--white-008);
      }

      .hero-side .eyebrow {
        color: rgba(248, 242, 234, 0.72);
      }

      .hero-side .eyebrow::before {
        background: rgba(248, 242, 234, 0.32);
      }

      .hero-side h2 {
        margin: 16px 0 0;
        font-family: "Fraunces", "Fraunces Fallback", serif;
        font-size: 2.05rem;
        line-height: 1.02;
        letter-spacing: -0.04em;
      }

      .metric-grid {
        display: grid;
        gap: 12px;
        margin-top: 22px;
      }

      .metric-card {
        padding: 16px 18px;
        border-radius: 22px;
        background: rgba(255, 255, 255, 0.08);
      }

      .metric-card strong,
      .metric-card span,
      .metric-card small {
        display: block;
      }

      .metric-card strong {
        font-family: "Fraunces", "Fraunces Fallback", serif;
        font-size: 2rem;
        line-height: 1;
        letter-spacing: -0.04em;
      }

      .metric-card span {
        margin-top: 6px;
        font-size: 0.85rem;
        font-weight: 800;
        letter-spacing: 0.12em;
        text-transform: uppercase;
      }

      .metric-card small {
        margin-top: 8px;
        color: rgba(248, 242, 234, 0.72);
        line-height: 1.55;
      }

      .section-card:nth-child(2) {
        animation-delay: 90ms;
      }

      .section-card:nth-child(3) {
        animation-delay: 140ms;
      }

      .hero-latest {
        margin: 18px 0 0;
        color: rgba(248, 242, 234, 0.82);
        font-size: 0.92rem;
        line-height: 1.6;
      }

      .hero-latest a {
        color: #f8f2ea;
      }

      .hero-latest-label {
        margin-right: 6px;
        color: #f3cab7;
        font-size: 0.72rem;
        font-weight: 800;
        letter-spacing: 0.16em;
        text-transform: uppercase;
      }

      .nav-wrap {
        margin-top: 22px;
      }

      .nav {
        padding: 0;
      }

      .nav a {
        display: inline-flex;
        align-items: center;
        min-height: 42px;
        padding: 0 16px;
        border-radius: 999px;
        border: 1px solid var(--ink-010);
        background: var(--white-076);
        text-decoration: none;
        font-weight: 700;
        backdrop-filter: blur(10px);
      }

      .content-grid {
        display: grid;
        grid-template-columns: repeat(12, minmax(0, 1fr));
        gap: 20px;
        margin-top: 24px;
      }

      .section-card {
        grid-column: span 6;
        scroll-margin-top: 36px;
        padding: 26px;
        background: var(--surface);
        backdrop-filter: blur(12px);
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

      .section-card.section-links {
        background: var(--section-links-bg, linear-gradient(180deg, rgba(255, 250, 244, 0.94), rgba(255, 252, 248, 0.76)));
      }

      .section-card.section-focus {
        background: var(--section-focus-bg,
          radial-gradient(circle at top right, rgba(15, 118, 110, 0.1), transparent 38%),
          linear-gradient(180deg, rgba(255, 253, 249, 0.94), rgba(255, 250, 245, 0.78)));
      }

      .section-card.section-collaboration {
        background: var(--section-collab-bg,
          radial-gradient(circle at top left, rgba(202, 90, 63, 0.12), transparent 34%),
          linear-gradient(180deg, rgba(255, 252, 247, 0.94), rgba(255, 249, 243, 0.74)));
      }

      .section-label {
        color: var(--accent-text);
      }

      .section-title {
        margin: 10px 0 0;
        font-family: "Fraunces", "Fraunces Fallback", serif;
        font-size: 2rem;
        line-height: 1.05;
        letter-spacing: -0.04em;
      }

      .section-body {
        margin-top: 18px;
      }

      .section-body p,
      .section-body li,
      .section-body blockquote {
        color: var(--muted);
        line-height: 1.8;
      }

      .section-body p {
        margin: 0 0 12px;
      }

      .section-body .media-group:last-child,
      .hero-intro .media-group:last-child {
        margin-bottom: 0;
      }

      .subheading {
        margin: 20px 0 10px;
        color: var(--muted);
        font-family: inherit;
        font-size: 1rem;
        font-weight: 800;
        line-height: 1.8;
        letter-spacing: -0.02em;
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

      .signal-grid {
        display: flex;
        flex-wrap: wrap;
        gap: 12px;
      }

      .signal-grid li {
        flex: 1 1 170px;
        padding: 16px;
        overflow-wrap: break-word;
        border-radius: 22px;
        border: 1px solid var(--ink-008);
        background: var(--white-092);
      }

      .signal-grid strong {
        display: block;
        margin-bottom: 10px;
        color: var(--teal);
        font-size: 0.78rem;
        font-weight: 800;
        letter-spacing: 0.14em;
        text-transform: uppercase;
      }

      .stack-grid {
        display: flex;
        flex-wrap: wrap;
        gap: 14px;
      }

      .stack-grid li {
        flex: 1 1 220px;
        padding: 18px;
        overflow-wrap: break-word;
        border-radius: 22px;
        border: 1px solid var(--ink-008);
        background: var(--white-090);
        color: var(--ink);
        font-weight: 500;
      }

      /* Card text is regular weight so the README's own bold still stands out. */
      .stack-grid li strong {
        font-weight: 800;
      }

      .detail-list {
        display: grid;
        gap: 10px;
      }

      .detail-list li {
        position: relative;
        padding-left: 18px;
      }

      .detail-list + p {
        margin-top: 14px;
      }

      .detail-list li::before {
        content: "";
        position: absolute;
        top: calc(0.9em - 4px);
        left: 0;
        width: 8px;
        height: 8px;
        border-radius: 999px;
        background: var(--accent);
      }

      .timeline-list {
        display: grid;
        gap: 14px;
      }

      .timeline-item {
        display: grid;
        grid-template-columns: 54px minmax(0, 1fr);
        gap: 14px;
        align-items: start;
        padding: 16px;
        border-radius: 24px;
        background: var(--white-088);
        border: 1px solid var(--ink-008);
      }

      .timeline-item strong {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        min-height: 42px;
        border-radius: 999px;
        background: var(--accent-soft);
        color: var(--accent);
        font-size: 0.82rem;
        font-weight: 800;
        letter-spacing: 0.14em;
        text-transform: uppercase;
      }

      .timeline-item span {
        color: var(--muted);
        line-height: 1.7;
      }

      .quote-block {
        margin: 18px 0;
        padding: 20px 22px;
        border-left: 4px solid var(--accent);
        border-radius: 0 20px 20px 0;
        background: var(--accent-soft);
      }

      .quote-block p {
        margin: 0;
        color: var(--ink);
        font-size: 1.02rem;
      }

      .link-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
        gap: 14px;
      }

      .link-card {
        display: grid;
        gap: 12px;
        min-height: 100%;
        padding: 20px;
        border-radius: 24px;
        background: linear-gradient(180deg, #172b27 0%, #101b18 100%);
        color: #f8f4ee;
        text-decoration: none;
        box-shadow: 0 22px 46px var(--ink-018);
      }

      .link-card strong {
        font-size: 1.12rem;
      }

      .link-card span {
        color: rgba(248, 244, 238, 0.72);
        line-height: 1.6;
      }

      .link-card small {
        color: #f3c8bc;
        font-size: 0.78rem;
        font-weight: 800;
        letter-spacing: 0.12em;
        text-transform: uppercase;
      }

      .footer {
        display: flex;
        flex-wrap: wrap;
        gap: 14px 22px;
        justify-content: space-between;
        align-items: center;
        margin-top: 24px;
        padding: 18px 6px 0;
        margin-bottom: 64px;
        color: var(--muted);
        font-size: 0.92rem;
      }

      .footer a {
        color: var(--ink);
        font-weight: 700;
        text-decoration: none;
      }

      .footer-contact {
        flex-basis: 100%;
        text-align: center;
      }

      /* The padding keeps the links at least 24px tall when they stack on phones. */
      .footer-contact a {
        display: inline-block;
        padding: 4px 0;
      }

      .footer-contact p {
        margin: 0;
      }

      .footer-note {
        color: var(--accent-text);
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
        font-weight: 800;
        border-radius: 8px;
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
        top: 24px;
        right: 24px;
        z-index: 2;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 48px;
        height: 48px;
        border: 1px solid var(--line);
        border-radius: 999px;
        background: var(--surface-strong);
        color: var(--ink);
        cursor: pointer;
        box-shadow: var(--shadow-md);
        backdrop-filter: blur(12px);
        transition: transform 160ms ease, box-shadow 160ms ease;
      }

      .theme-toggle:hover,
      .theme-toggle:focus-visible {
        transform: translateY(-2px);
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

      .table-wrap {
        overflow-x: auto;
        -webkit-overflow-scrolling: touch;
        margin: 18px 0;
        border-radius: 22px;
        border: 1px solid var(--line);
        background: var(--white-088);
      }

      .md-table {
        width: 100%;
        border-collapse: collapse;
        font-size: 0.94rem;
        line-height: 1.7;
      }

      .md-table th,
      .md-table td {
        padding: 12px 18px;
        text-align: left;
        border-bottom: 1px solid var(--line);
      }

      .md-table thead th {
        font-size: 0.76rem;
        font-weight: 800;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: var(--accent-text);
        background: var(--ink-004);
        white-space: nowrap;
      }

      .md-table tbody tr:last-child td,
      .md-table tbody tr:last-child th {
        border-bottom: none;
      }

      .md-table tbody tr:hover {
        background: var(--ink-003);
      }

      .md-table tbody th {
        font-weight: 700;
        white-space: nowrap;
      }

      .md-table-stack tbody th {
        white-space: normal;
      }

      /* Movement only: starting from opacity 0 hid the hero from Largest Contentful Paint. */
      @keyframes rise-in {
        from {
          transform: translateY(22px);
        }
        to {
          transform: translateY(0);
        }
      }

      @media (max-width: 1024px) {
        .hero {
          grid-template-columns: 1fr;
        }
      }

      @media (min-width: 681px) and (max-width: 1024px) {
        .metric-grid {
          grid-template-columns: repeat(auto-fit, minmax(min(100%, 11.25rem), 1fr));
        }
      }

      /* Side-by-side list cards share a height, so their tiles fill it. */
      @media (min-width: 941px) {
        .section-card.section-stack {
          display: flex;
          flex-direction: column;
        }

        .section-stack .section-body {
          flex: 1;
          display: flex;
          flex-direction: column;
        }

        .section-stack .stack-grid {
          flex: 1;
        }

        /* Exactly three items: one per row reads better than two short tiles above a wide one. */
        .section-stack .stack-grid li:first-child:nth-last-child(3),
        .section-stack .stack-grid li:first-child:nth-last-child(3) ~ li {
          flex-basis: 100%;
        }
      }

      @media (max-width: 940px) {
        .section-card,
        .section-card.section-span-12,
        .section-card.section-span-7,
        .section-card.section-span-5 {
          grid-column: span 12;
        }
      }

      @media (max-width: 680px) {
        .page {
          width: min(100vw - 18px, 1160px);
          padding: 14px 0 34px;
        }

        .theme-toggle {
          top: 14px;
          right: 14px;
          width: 44px;
          height: 44px;
        }

        .hero-main,
        .hero-side,
        .section-card {
          padding: 20px;
          border-radius: 24px;
        }

        .hero-title {
          font-size: clamp(2.7rem, 16vw, 4.4rem);
        }

        .section-title {
          font-size: 1.72rem;
        }

        .timeline-item {
          grid-template-columns: 1fr;
        }

        .md-table th,
        .md-table td {
          padding: 10px;
          font-size: 0.88rem;
        }

        .md-table thead th {
          white-space: normal;
          letter-spacing: 0.06em;
        }

        .md-table-stack thead {
          position: absolute;
          width: 1px;
          height: 1px;
          overflow: hidden;
          clip: rect(0 0 0 0);
          white-space: nowrap;
        }

        .md-table-stack,
        .md-table-stack tbody,
        .md-table-stack tr,
        .md-table-stack tbody th,
        .md-table-stack td {
          display: block;
          width: 100%;
        }

        .md-table-stack tr {
          padding: 10px 0;
          border-bottom: 1px solid var(--line);
        }

        .md-table-stack tbody tr:last-child {
          border-bottom: none;
        }

        .md-table-stack tbody th,
        .md-table-stack td {
          padding: 3px 14px;
          border-bottom: none;
          text-align: left !important;
          white-space: normal;
        }

        .md-table-stack tbody th[data-label]::before,
        .md-table-stack td[data-label]::before {
          content: attr(data-label);
          display: block;
          color: var(--accent-text);
          font-size: 0.72rem;
          font-weight: 800;
          letter-spacing: 0.12em;
          text-transform: uppercase;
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

      @media print {
        /* Paper is always light, whichever theme is on screen. */
        :root, :root[data-theme="dark"], :root:not([data-theme="light"]) {
          color-scheme: light;
          --ink: #102522;
          --muted: #45544f;
          --line: #ccc;
          --accent: #ca5a3f;
          --accent-text: #a8452d;
          --accent-soft: rgba(202, 90, 63, 0.14);
          --teal: #0f766e;
          --ink-003: transparent;
          --ink-004: transparent;
          --ink-008: #ccc;
          --ink-010: #ccc;
          --ink-028: #999;
          --white-088: #fff;
          --white-090: #fff;
          --white-092: #fff;
        }

        .section-card.section-links,
        .section-card.section-focus,
        .section-card.section-collaboration { background: #fff; }

        *, *::before, *::after {
          animation: none !important;
          transition: none !important;
        }

        body {
          background: #fff;
          color: #000;
          font-size: 11pt;
          line-height: 1.5;
        }

        body::before { display: none; }

        .page { width: 100%; padding: 0; }

        .hero { grid-template-columns: 1fr; }

        .hero-main, .hero-side, .section-card {
          backdrop-filter: none;
          box-shadow: none;
          background: #fff;
          border: 1px solid #ccc;
        }

        .hero-main::after, .hero-side::after { display: none; }

        .hero-title { font-size: 28pt; }
        .section-title { font-size: 16pt; }

        .hero-side {
          background: #f5f5f5;
          color: #000;
        }
        .hero-side .eyebrow { color: #666; }
        .hero-side .eyebrow::before { background: #999; }
        .hero-side h2 { color: #000; }
        .hero-latest, .hero-latest a { color: #000; }
        .hero-latest-label { color: #555; }
        .metric-card { background: #eee; color: #000; }
        .metric-card small { color: #555; }

        .content-grid { display: block; }
        .section-card,
        .section-card.section-span-12,
        .section-card.section-span-7,
        .section-card.section-span-5 {
          margin-bottom: 16pt;
        }

        .link-card {
          background: #f5f5f5;
          color: #000;
          box-shadow: none;
        }
        .link-card span { color: #333; }
        .link-card small { color: #666; }

        a[href^="http"]::after {
          content: " (" attr(href) ")";
          font-size: 0.8em;
          font-weight: 400;
          color: #666;
          word-break: break-all;
        }
        a.image-link::after, .nav a::after, a.button::after,
        a.link-card::after { content: none; }

        .nav-wrap, .cta-row, .tag-list, .theme-toggle {
          display: none;
        }

        .section-card, img, h1, h2, h3 {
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
    <script>(function(){try{var t=localStorage.getItem('theme');if(t)document.documentElement.setAttribute('data-theme',t);}catch(e){}})()</script>
    <script type="application/ld+json">__STRUCTURED_DATA__</script>
  </head>
  <body>
    <a class="skip-link" href="#profile-sections">Skip to profile sections</a>
    <div class="page">
    <main id="main-content">
      <section class="hero">
        <div class="hero-main">
          <button class="theme-toggle" id="theme-toggle" type="button" aria-label="Dark mode" aria-pressed="false">
            <svg class="theme-toggle-sun" aria-hidden="true" focusable="false" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>
            <svg class="theme-toggle-moon" aria-hidden="true" focusable="false" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>
          </button>
          <div class="hero-copy">
            <p class="eyebrow">Academic Researcher</p>
            <h1 class="hero-title">__TITLE____ALT_NAME_HTML__</h1>
            <div class="hero-intro">__INTRO_HTML__</div>
            <div class="tag-list">__TAG_HTML__</div>
            <div class="cta-row">__CTA_HTML__</div>
          </div>
        </div>
        <section class="hero-side" aria-labelledby="at-a-glance">
          <p class="eyebrow" id="at-a-glance">At a glance</p>
          <h2>__HERO_SIDE_HEADING__</h2>
          <div class="metric-grid">__METRIC_HTML__</div>__LATEST_HTML__
        </section>
      </section>

__NAV_SECTION__

__CONTENT_SECTION__
    </main>

      <footer class="footer">__FOOTER_CONTACT_HTML__
        <span>Maintained in <a href="__REPO_URL__" target="_blank" rel="noreferrer">the profile repository</a> and published as static output.</span>__BUILD_STAMP_HTML__
      </footer>
    </div>
    <script>(function(){var b=document.getElementById('theme-toggle');if(!b)return;var r=document.documentElement;function dark(){var c=r.getAttribute('data-theme');return c==='dark'||(c!=='light'&&window.matchMedia('(prefers-color-scheme:dark)').matches);}function sync(){b.setAttribute('aria-pressed',dark()?'true':'false');}sync();var m=window.matchMedia('(prefers-color-scheme:dark)');if(m.addEventListener)m.addEventListener('change',sync);b.addEventListener('click',function(){var n=dark()?'light':'dark';r.setAttribute('data-theme',n);try{localStorage.setItem('theme',n);}catch(e){}sync();});})()</script>
  </body>
</html>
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

            def align_attr(col_idx: int) -> str:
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
                "<tr>"
                + "".join(
                    (f'<th scope="row"{align_attr(i)}{label_attr(i)}>{render_inline(c)}</th>'
                     if i == 0 else
                     f"<td{align_attr(i)}{label_attr(i)}>{add_link_context(render_inline(c), c)}</td>")
                    for i, c in enumerate(r)
                )
                + "</tr>"
                for r in data
            )
            blocks.append(Block(
                kind="html",
                items=[
                    f'<div class="table-wrap"><table class="md-table{" md-table-stack" if stack else ""}"><thead><tr>{head_html}</tr></thead>'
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

    intro_blocks = parse_blocks(intro_lines)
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


def pick_primary_url(links: list[Link]) -> str:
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
    if variant in {"links", "timeline"}:
        return "section-span-12"
    if variant == "focus":
        return "section-span-5"
    if variant == "collaboration":
        return "section-span-7"
    if variant == "story":
        return "section-span-7"
    return "section-span-6"


def section_label(index: int, section: Section) -> str:
    heading = section.heading.lower()
    if "github" in heading:
        return "GitHub Profile"
    if heading_has(heading, ("contribution", "activity")):
        return "Activity"
    if heading_has(heading, ("research agenda", "research interests", "current directions", "focus", "theme")):
        return "Research Agenda"
    if heading_has(heading, NEWS_HEADING_TOKENS):
        return "Recent Signals"
    if heading_has(heading, ("publication", "paper", "output")):
        return "Research Outputs"
    if heading_has(heading, ("project", "funding", "grant")):
        return "Projects & Funding"
    if heading_has(heading, ("education", "training")):
        return "Training"
    if heading_has(heading, ("recognition", "award", "service", "membership")):
        return "Recognition"
    if heading_has(heading, ("patent", "intellectual property", "ip")):
        return "Intellectual Property"
    if heading_has(heading, ("code", "repository", "software", "tool", "open source")):
        return "Open Source"
    if heading_has(heading, ("background",)):
        return "Education & Recognition"
    if heading_has(heading, ("bio", "biography", "about", "profile")):
        return "Background"

    labels = {
        "links": "Connect",
        "timeline": "Selected Track",
        "focus": "Research Agenda",
        "collaboration": "Working Style",
        "stack": f"Section {index:02d}",
        "story": f"Section {index:02d}",
    }
    return labels[section_variant(section)]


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
    paragraphs and read years from the Granted_YYYY badges.
    """
    cards: list[MetricCard] = []
    for section in profile.sections:
        heading = section.heading.lower()
        if heading_has(heading, PUBLICATION_HEADING_TOKENS):
            label = section.heading
            for block in section.blocks:
                if block.kind == "subheading":
                    label = block.items[0]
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
                cards.append(MetricCard(value=str(len(rows)), label=name, detail=detail))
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


def escape_text(text: str) -> str:
    """Escape visible text, keeping year ranges such as 2021-2027 on one line."""
    return YEAR_RANGE_RE.sub(r'<span class="nowrap">\1</span>', html.escape(text))


def autolink_plain_text(text: str) -> str:
    # In the display font a "|" between words reads as a capital I ("AI | Seoul"),
    # so show spaced pipes as the middle dot the page already uses as a separator.
    text = text.replace(" | ", " \u00b7 ")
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
    color = color.strip()
    if HEX_COLOR_RE.match(color):
        background = f"#{color.lower()}"
    else:
        background = SHIELDS_NAMED_COLORS.get(color.lower())
    if not background or not message.strip():
        return None
    name = html.escape((alt or f"{label} {message}").strip(), quote=True)
    label_html = f'<span class="badge-chip-label">{html.escape(label.strip())}</span>' if label.strip() else ""
    return (
        f'<span class="badge-chip" role="img" aria-label="{name}">{label_html}'
        f'<span class="badge-chip-message" style="background-color:{background}">{html.escape(message.strip())}</span></span>'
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


def render_labeled_item(item: str) -> str:
    """Render '**Label**: text' without the separator, since the label is shown as its own line."""
    match = LABELED_ITEM_RE.match(item.strip())
    if not match:
        return render_inline(item)
    return render_inline(match.group(1)) + render_inline(match.group(2))


def render_signal_grid(items: list[str]) -> str:
    rendered_items = "".join(
        textwrap.dedent(
            f"""
            <li>
              <strong>Focus {index:02d}</strong>
              <span>{render_labeled_item(item)}</span>
            </li>"""
        ).strip()
        for index, item in enumerate(items, start=1)
    )
    return f'<ul class="signal-grid">{rendered_items}</ul>'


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


def render_stack_grid(items: list[str]) -> str:
    rendered_items = "".join(f"<li>{soft_wrap_long_words(render_inline(item))}</li>" for item in items)
    return f'<ul class="stack-grid">{rendered_items}</ul>'


def render_detail_list(items: list[str]) -> str:
    rendered_items = "".join(f"<li>{render_inline(item)}</li>" for item in items)
    return f'<ul class="detail-list">{rendered_items}</ul>'


def render_timeline(items: list[str]) -> str:
    rendered_items = "".join(
        textwrap.dedent(
            f"""
            <li class="timeline-item">
              <strong>{index:02d}</strong>
              <span>{render_inline(item)}</span>
            </li>"""
        ).strip()
        for index, item in enumerate(items, start=1)
    )
    return f'<ol class="timeline-list">{rendered_items}</ol>'


TABLE_OPEN = '<div class="table-wrap"><table '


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
                parts.append(f"<p>{add_link_context(render_inline(block.items[0]), block.items[0])}</p>")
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
    """Pack section cards into 12-column rows and widen the last card of each row to fill it."""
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
    return [f"section-span-{width}" for width in widths]


def render_section(section: Section, index: int, span_class: str | None = None) -> str:
    variant = section_variant(section)
    classes = f"section-card {span_class or section_span(section)} section-{variant}"
    label = html.escape(section_label(index, section))
    title = html.escape(section.heading)
    title_id = f"{section.anchor}-title"

    if variant == "links":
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

    return textwrap.dedent(
        f"""
        <article class="{classes}" id="{section.anchor}">
          <p class="section-label">{label}</p>
          <h2 class="section-title" id="{title_id}">{title}</h2>
          <div class="section-body">{body_html}</div>
        </article>"""
    ).strip()


def render_metric_cards(metrics: list[MetricCard]) -> str:
    return "".join(
        textwrap.dedent(
            f"""
            <article class="metric-card">
              <strong>{html.escape(metric.value)}</strong>
              <span>{html.escape(metric.label)}</span>
              <small>{html.escape(metric.detail)}</small>
            </article>"""
        ).strip()
        for metric in metrics
    )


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


OG_BODY_WIDTH = 42
OG_BODY_LINES = 3


def og_summary(profile: Profile, description: str) -> str:
    """Text for the link preview body that fits without being cut mid-sentence.

    Uses the intro paragraphs, keeping only the opening clause of a long one
    (text before its first ": "), and falls back to the meta description.
    """
    parts: list[str] = []
    for paragraph in profile.intro:
        text = strip_markdown(paragraph).replace(" | ", " \u00b7 ").strip()
        if not text:
            continue
        if len(text) > 60 and ": " in text:
            text = text.split(": ", 1)[0]
        parts.append(text.rstrip(".") + ".")
    summary = " ".join(parts)
    if not summary or len(summary) > OG_BODY_WIDTH * OG_BODY_LINES - 6:
        return description
    return summary


def render_og_image(profile: Profile, description: str, tags: list[str], metrics: list[MetricCard], canonical_url: str) -> str:
    title_lines = wrap_svg_lines(profile.title, width=12, max_lines=2)
    description_lines = wrap_svg_lines(og_summary(profile, description), width=OG_BODY_WIDTH, max_lines=OG_BODY_LINES)
    chips = tags[:4] or ["academic profile"]

    # A one-line name leaves a gap, so the text below it moves up.
    lift = 46 * (2 - len(title_lines))
    chip_lines: list[str] = []
    x = 72
    y = 452 - lift
    row_limit = 760
    for chip in chips:
        label = truncate(strip_markdown(chip), 30)
        # About 9.5px per character of 18px bold Manrope, plus 18px padding on each side.
        width = max(120, min(360, 36 + round(len(label) * 9.5)))
        if x + width > row_limit:
            x = 72
            y += 56
        chip_lines.extend([
            f'  <g transform="translate({x} {y})">',
            f'    <rect width="{width}" height="42" rx="21" fill="rgba(255,255,255,0.16)" stroke="rgba(255,255,255,0.18)" />',
            f'    <text class="chip" x="{width / 2:g}" y="27" text-anchor="middle">{html.escape(label)}</text>',
            '  </g>',
        ])
        x += width + 14

    metric_lines: list[str] = []
    for index, metric in enumerate(metrics):
        metric_lines.extend([
            f'  <g transform="translate(840 {126 + index * 138})">',
            '    <rect width="288" height="112" rx="28" fill="rgba(255,255,255,0.08)" stroke="rgba(255,255,255,0.1)" />',
            f'    <text class="metric-value" x="28" y="48">{html.escape(metric.value)}</text>',
            f'    <text class="metric-label" x="28" y="74">{html.escape(metric.label.upper())}</text>',
            f'    <text class="metric-detail" x="28" y="94">{html.escape(metric.detail)}</text>',
            '  </g>',
        ])

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{OG_IMAGE_WIDTH}" height="{OG_IMAGE_HEIGHT}" viewBox="0 0 {OG_IMAGE_WIDTH} {OG_IMAGE_HEIGHT}" role="img" aria-labelledby="title desc">',
        f'  <title id="title">{html.escape(profile.title)} profile preview</title>',
        f'  <desc id="desc">{html.escape(description)}</desc>',
        '  <defs>',
        '    <linearGradient id="bg" x1="0%" x2="100%" y1="0%" y2="100%">',
        '      <stop offset="0%" stop-color="#132824" />',
        '      <stop offset="52%" stop-color="#0f1c1a" />',
        '      <stop offset="100%" stop-color="#102d28" />',
        '    </linearGradient>',
        '    <radialGradient id="coral" cx="18%" cy="8%" r="58%">',
        '      <stop offset="0%" stop-color="rgba(202,90,63,0.42)" />',
        '      <stop offset="100%" stop-color="rgba(202,90,63,0)" />',
        '    </radialGradient>',
        '    <radialGradient id="teal" cx="88%" cy="0%" r="54%">',
        '      <stop offset="0%" stop-color="rgba(15,118,110,0.42)" />',
        '      <stop offset="100%" stop-color="rgba(15,118,110,0)" />',
        '    </radialGradient>',
        '    <style>',
        '      .eyebrow { fill: rgba(248, 242, 234, 0.72); font: 800 14px Manrope, Arial, sans-serif; letter-spacing: 0.22em; }',
        '      .title { fill: #f8f2ea; font: 700 86px Fraunces, Georgia, serif; letter-spacing: -0.06em; }',
        '      .body { fill: rgba(248, 242, 234, 0.82); font: 500 28px Manrope, Arial, sans-serif; }',
        '      .chip { fill: #f8f2ea; font: 700 18px Manrope, Arial, sans-serif; }',
        '      .metric-value { fill: #f8f2ea; font: 700 42px Fraunces, Georgia, serif; letter-spacing: -0.04em; }',
        '      .metric-label { fill: #f3cab7; font: 800 12px Manrope, Arial, sans-serif; letter-spacing: 0.18em; }',
        '      .metric-detail { fill: rgba(248, 242, 234, 0.7); font: 500 14px Manrope, Arial, sans-serif; }',
        '      .url { fill: rgba(248, 242, 234, 0.64); font: 700 16px Manrope, Arial, sans-serif; letter-spacing: 0.08em; }',
        '    </style>',
        '  </defs>',
        f'  <rect width="{OG_IMAGE_WIDTH}" height="{OG_IMAGE_HEIGHT}" rx="0" fill="url(#bg)" />',
        f'  <rect width="{OG_IMAGE_WIDTH}" height="{OG_IMAGE_HEIGHT}" rx="0" fill="url(#coral)" />',
        f'  <rect width="{OG_IMAGE_WIDTH}" height="{OG_IMAGE_HEIGHT}" rx="0" fill="url(#teal)" />',
        '  <rect x="36" y="36" width="1128" height="558" rx="36" fill="rgba(255,255,255,0.05)" stroke="rgba(255,255,255,0.09)" />',
        '  <text class="eyebrow" x="72" y="88">ACADEMIC RESEARCH PROFILE</text>',
        f'  {render_svg_text_block(title_lines, 72, 182, 92, "title")}',
        f'  {render_svg_text_block(description_lines, 72, 322 - lift, 40, "body")}',
        *chip_lines,
        *metric_lines,
        f'  <text class="url" x="72" y="582">{html.escape(canonical_url)}</text>',
        '</svg>',
        '',
    ]
    return "\n".join(lines)


def build_og_image_alt(profile: Profile, tags: list[str]) -> str:
    if tags:
        return truncate(
            f"{profile.title} profile preview highlighting {', '.join(tags[:3])}.",
            120,
        )
    return truncate(f"{profile.title} profile preview.", 120)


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
DOI_LINK_RE = re.compile(rf"\[\[DOI\]\(({LINK_TARGET})\)\]")
VOLUME_ISSUE_RE = re.compile(r"^(\d+)\s*\(\s*(\d+)\s*\)$")
# DOIs also appear inside publisher URLs such as https://ascelibrary.org/doi/10.1061/...
DOI_VALUE_RE = re.compile(r"\b(10\.\d{4,9}/[^\s?#]+)")
CONFERENCE_TOKENS = ("conference", "congress", "proceedings", "symposium", "workshop")


# Co-authors whose name is written differently by venue, mapped to one form so
# the structured data shows one person. The advisor publishes as "Thomas Kang"
# in conference proceedings and "Thomas H.-K. Kang" in journals.
AUTHOR_ALIASES: dict[str, str] = {"T. Kang": "T. H.-K. Kang"}


def parse_authors(authors_str: str, person_id: str) -> list[dict[str, object]]:
    parsed: list[dict[str, object]] = []
    for raw in authors_str.split(","):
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
                doi_url = doi_match.group(1) if doi_match else ""
                pub_text_clean = DOI_LINK_RE.sub("", pub_text).strip(" .")

                match = PUBLICATION_RE.match(pub_text_clean)
                if not match:
                    continue
                authors = parse_authors(match.group("authors"), person_id)
                title = strip_markdown(match.group("title")).strip(" .")
                venue = strip_markdown(match.group("venue")).strip()
                volume = strip_markdown(match.group("rest")).strip(" .,")
                if not title or not venue:
                    continue

                publication_event: dict[str, object] | None = None
                is_part_of: dict[str, object] | None = None
                if is_conference:
                    # isPartOf expects a CreativeWork; an event belongs under "publication".
                    publication_event = {
                        "@type": "PublicationEvent",
                        "name": venue,
                    }
                else:
                    periodical: dict[str, object] = {
                        "@type": "Periodical",
                        "name": venue,
                    }
                    vi_match = VOLUME_ISSUE_RE.match(volume)
                    if vi_match:
                        vol_num, iss_num = vi_match.groups()
                        is_part_of = {
                            "@type": "PublicationIssue",
                            "issueNumber": iss_num,
                            "isPartOf": {
                                "@type": "PublicationVolume",
                                "volumeNumber": vol_num,
                                "isPartOf": periodical,
                            },
                        }
                    elif volume.isdigit():
                        is_part_of = {
                            "@type": "PublicationVolume",
                            "volumeNumber": volume,
                            "isPartOf": periodical,
                        }
                    else:
                        is_part_of = periodical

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
PATENT_LINK_RE = re.compile(rf"\[\[([^\]]+)\]\(({LINK_TARGET})\)\]")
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
            link_m = PATENT_LINK_RE.search(text)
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
                url = link_m.group(2)
                patent["url"] = url
                num_m = PATENT_NUMBER_RE.search(url)
                if num_m:
                    patent["identifier"] = {
                        "@type": "PropertyValue",
                        "propertyID": "patent number",
                        "value": num_m.group(1),
                    }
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
        if link.href.startswith("http") and link.href.rstrip("/") != homepage_url.rstrip("/")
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
            "caption": build_og_image_alt(profile, tags),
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
    if patents:
        graph.extend(patents)

    research_projects = extract_research_projects(profile, person_id)
    if research_projects:
        graph.extend(research_projects)

    publications = extract_publications(profile, person_id)
    if publications:
        base = person_id.rsplit("#", 1)[0]
        co_author_ids: dict[str, str] = {}
        co_author_entities: list[dict[str, object]] = []
        for article in publications:
            new_authors: list[dict[str, object]] = []
            for author in article.get("author", []):  # type: ignore[assignment]
                if isinstance(author, dict) and "@id" in author and "@type" not in author:
                    new_authors.append(author)
                    continue
                if isinstance(author, dict) and author.get("@type") == "Person" and "name" in author:
                    written = str(author["name"])
                    name = AUTHOR_ALIASES.get(written, written)
                    if name not in co_author_ids:
                        slug = slugify(name) or f"co-author-{len(co_author_ids) + 1}"
                        cid = f"{base}#person-{slug}"
                        co_author_ids[name] = cid
                        entity: dict[str, object] = {"@type": "Person", "@id": cid, "name": name}
                        aliases = sorted(alias for alias, target in AUTHOR_ALIASES.items() if target == name)
                        if aliases:
                            entity["alternateName"] = aliases
                        co_author_entities.append(entity)
                    new_authors.append({"@id": co_author_ids[name]})
                else:
                    new_authors.append(author)
            article["author"] = new_authors
        graph.extend(co_author_entities)
        graph.extend(publications)

    if generated_at is not None:
        graph[1]["dateModified"] = generated_at.date().isoformat()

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
    og_image_url = urljoin(asset_base_url, OG_RASTER_FILENAME)
    og_image_alt = build_og_image_alt(profile, tags)
    keywords = build_keywords(profile, tags)
    if built_at is not None:
        generated_label = built_at.strftime("%Y-%m-%d %H:%M UTC")
        build_stamp_html = f'\n        <span><span class="footer-note">Build stamp</span> {generated_label}</span>'
    else:
        generated_label = ""
        build_stamp_html = ""
    output_metrics = build_output_metrics(profile)
    metrics = output_metrics or build_metric_cards(profile, links, tags)

    cta_hrefs = {link.href for link in links[:5]}

    def duplicates_cta(block: Block) -> bool:
        if block.kind != "paragraph" or not is_media_only_text(block.items[0]):
            return False
        hrefs = {normalize_href(match[2]) for match in LINKED_IMAGE_RE.findall(block.items[0])}
        return bool(hrefs) and hrefs <= cta_hrefs

    intro_html = render_blocks([block for block in profile.intro_blocks if not duplicates_cta(block)])
    if not intro_html:
        intro_html = "<p>Profile content is maintained in README.md.</p>"

    footer_contact_html = ""
    if profile.footer_blocks:
        footer_contact_html = f'\n        <div class="footer-contact">{render_blocks(profile.footer_blocks)}</div>'

    tag_html = "".join(f'<span class="tag">{render_inline(tag)}</span>' for tag in tags)
    if not tag_html:
        tag_html = '<span class="tag">README-driven profile</span>'

    cta_links = links[:5]
    cta_html = ""
    for index, link in enumerate(cta_links):
        safe_href = html.escape(link.href, quote=True)
        target = ' target="_blank" rel="noreferrer"' if link.href.startswith("http") else ""
        button_class = "button button-primary" if index == 0 else "button button-secondary"
        cta_html += f'<a class="{button_class}" href="{safe_href}"{target}>{html.escape(link.label)}</a>'
    if not cta_html:
        cta_html = f'<a class="button button-primary" href="{html.escape(REPO_URL, quote=True)}" target="_blank" rel="noreferrer">Repository</a>'

    nav_html = "".join(
        f'<a href="#{section.anchor}">{html.escape(section.heading)}</a>'
        for section in profile.sections
    )
    metric_html = render_metric_cards(metrics)
    section_html = textwrap.indent(
        "\n".join(
            render_section(section, index, span_class)
            for index, (section, span_class) in enumerate(
                zip(profile.sections, layout_section_spans(profile.sections)), start=1
            )
        ),
        "        ",
    )

    nav_section_html = ""
    content_section_html = ""
    if profile.sections:
        nav_section_html = f'<div class="nav-wrap"><nav class="nav" aria-label="Section navigation">{nav_html}</nav></div>'
        content_section_html = textwrap.dedent(
            f"""
            <section class="content-grid" id="profile-sections" tabindex="-1">
{section_html}
            </section>
            """
        ).strip()

    latest = latest_news_item(profile)
    latest_html = ""
    if latest:
        latest_html = f'\n          <p class="hero-latest"><span class="hero-latest-label">Latest</span> {render_inline(latest)}</p>'

    if output_metrics:
        hero_side_heading = "Research outputs"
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

    og_image = render_og_image(profile, description, tags, metrics, homepage_url)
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
        "__THEME_COLOR__": THEME_COLOR,
        "__CANONICAL_URL__": html.escape(canonical_url, quote=True),
        "__SITE_LOCALE__": SITE_LOCALE,
        "__OG_IMAGE_URL__": html.escape(og_image_url, quote=True),
        "__OG_IMAGE_ALT__": html.escape(og_image_alt, quote=True),
        "__MODIFIED_META__": (
            f'    <meta property="article:modified_time" content="{built_at.replace(microsecond=0).isoformat().replace("+00:00", "Z")}" />'
            if built_at is not None
            else ""
        ),
        "__STRUCTURED_DATA__": structured_data,
        "__INTRO_HTML__": intro_html,
        "__TAG_HTML__": tag_html,
        "__CTA_HTML__": cta_html,
        "__METRIC_HTML__": metric_html,
        "__LATEST_HTML__": latest_html,
        "__NAV_SECTION__": nav_section_html,
        "__CONTENT_SECTION__": content_section_html,
        "__GENERATED_AT__": generated_label,
        "__BUILD_STAMP_HTML__": build_stamp_html,
        "__FOOTER_CONTACT_HTML__": footer_contact_html,
        "__HERO_SIDE_HEADING__": html.escape(hero_side_heading),
        "__PROFILE_FIRST_NAME__": html.escape(profile_first_name, quote=True),
        "__PROFILE_LAST_NAME__": html.escape(profile_last_name, quote=True),
        "__REPO_URL__": html.escape(REPO_URL, quote=True),
    }

    output = HTML_TEMPLATE
    for token, value in replacements.items():
        output = output.replace(token, value)
    output = output.replace("__CSP_META__", f'    <meta http-equiv="Content-Security-Policy" content="{build_csp(output)}" />')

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
