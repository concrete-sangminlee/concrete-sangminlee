# Maintaining this profile

`README.md` is the single source for two pages:

- the GitHub profile page at https://github.com/concrete-sangminlee
- the Pages site at https://concrete-sangminlee.github.io/concrete-sangminlee/

The main academic site at https://concrete-sangminlee.github.io/ is built from a different repository, `concrete-sangminlee.github.io`, and is not updated from here.

## Repository layout

| Path | What it is |
|------|------------|
| `README.md` | The profile itself: shown on GitHub and the only content source for the site |
| `scripts/build_readme_page.py` | Builds `docs/` (page, preview image, favicon, fonts) from the README |
| `scripts/lint_readme.py` | `make lint`: checks the README keeps the shapes the site relies on |
| `scripts/check_site.py` | `make site-check`: checks the built page |
| `scripts/check_behaviour.py` | `make behaviour-check`: uses the built page in Chrome |
| `scripts/check_dois.py` | `make check-dois`: looks up the README's DOIs at doi.org |
| `scripts/check_repo_links.py` | `make check-repos`: checks the README's links to GitHub repositories and to the main site |
| `scripts/render_og_png.py` | Rasterizes the link preview SVG to PNG with Chrome |
| `tests/` | Unit tests for every script (`make test`) |
| `assets/fonts/` | Self-hosted Fraunces and Manrope subsets with their licenses |
| `.github/workflows/` | Validate (pull requests and `main`), Deploy (`main`), README link check (weekly) |
| `.github/dependabot.yml` | Monthly grouped updates for the workflows' actions |
| `vercel.json` | Turns off Vercel's automatic deployments for this repository; the site is served by GitHub Pages only |

## Common edits

**Add a publication.** Add a row at the top of the matching table (Selected Journal Articles or Selected Conference Papers), newest first:

```
| 2026 | **S.M. Lee**, T. Kang. "Title." *Venue*. [[DOI](https://doi.org/10.xxxx/xxxx)] |
| 2025 | **S.M. Lee**, T. H.-K. Kang. "Title." *Journal of Something* 44(4), 97-106. [[DOI](https://doi.org/10.xxxx/xxxx)] |
```

- Keep this exact shape: authors, the title in straight double quotes ending with a period, the venue in `*italics*`, then volume(issue) for journals, with a comma and the pages or article number when it has them. A conference row has no volume, only its pages: `*Conference (ABC 2026)*, 1-5.` `make check` fails on a row in another shape, because the site would leave it out of its structured data.
- Write journal and conference names in full, as the publisher does. The site's "Copy citation" button copies the row as it stands, with the year and the DOI address added, so what is missing here is missing in the reader's reference list.
- Keep rows newest first; `make check` fails otherwise.
- Write titles as they were published, in sentence case.
- Write the advisor as `T. H.-K. Kang` in journal articles and `T. Kang` in conference proceedings, matching how he publishes in each. The site's structured data treats both forms as one person (`AUTHOR_ALIASES` in `scripts/build_readme_page.py`); add a line there if another co-author's name differs between papers.
- Link `https://doi.org/<doi>` when the DOI resolves there. If it does not resolve yet, link the publisher's own `/doi/` page instead. The DOI check reports when the DOI starts resolving, so you can switch the link.

**Update News.** Keep about three items, each starting with the year in bold, and link the paper when there is one. The site sets the years in a column of their own. The newest item is also shown as "Latest" in the panel at the top of the site on wide screens, so keep it first.

**Counts at the top of the site.** The "Research outputs" panel has one row for each publication table (named by its `###` subheading) and one for the patents. Each says what it counts and the span of years, such as "3 selected, 2022-2026" ("listed" when the subheading does not start with "Selected") or "2 granted, 2022-2023", and links to that table. They update by themselves when rows are added.

**Edit research areas.** Use `- **Area**: description`. The bold label is the area's name in the Research section, one of the page's keywords, and one of the areas in the link preview image. The first area is the one the site opens with.

The site shows the areas as a list to choose from. Each opens its text and the papers, patents, projects and repositories that belong to it, found by shared words: an item belongs to an area when it shares two telling words with the area's name and text, or one word of its name that no other area's name has. The words every area shares, such as "building" and "structural", never decide on their own (`FIELD_WORDS` in `scripts/build_readme_page.py`). For a patent, project or repository, use the area's words in its description; for a paper, keep the published title and put its words in the area's text. Check the lists after adding an item.

**The line under the name.** The first line of text, written as `**Role | Institution**`, is shown under the name with the role in bold and the institution beside it.

**Code.** Use `- [**repository**](link): what it does`. Leave out counts such as "15 journals": the repositories grow and nothing here updates the number.

**Background.** One row per degree: `| **Ph.D.**, Field | Institution | Period |`. Phones show the institution and period on one line under the degree. The site's structured data lists every bullet item written as `Name (year)` as an award, so write anything else as a paragraph.

**Patents.** `badge **Name** (with A. Kim, B. Lee) [[Google Patents](link)]`. Keep the brackets around the co-inventors: with a comma instead, the patent drops out of its research area.

**Links at the top.** Every linked badge above the first section becomes a button on the site. The one labelled "Profile Site" reads "Homepage" there. The line "Read this profile as a web page" shows on GitHub only.

**Keep the "Profile Site" badge.** Its link is the person's homepage in the site's structured data (Person `url` and `@id`, shared with the main site so search engines can merge them). `make lint` fails if it is renamed or removed.

**Name.** The title line is `# Sang Min Lee (이상민)`. The name in parentheses is shown under the English name on the site and listed as an alternate name in the structured data; page titles and the link preview use the English name.

**Style.** No em dashes or en dashes anywhere in the README. Type straight quotes; the site shows them curly, unless a link or emphasis sits between them. GitHub draws a line under every section heading, so the only `---` is the one before the closing contact line, and it has to stay: it marks that line as the footer.

## Checks

`make lint` fails, with the line number, when README.md drifts from the shapes the site relies on: a missing title or "Profile Site" link, an em or en dash, an image without alt text, News items without a bold year or out of order, Research items not written as `**Area**: description`, publication rows that do not parse, Background rows without a bold degree, an institution and a period, Projects items not written as `**Name** (period): funder`, or patents without a bold name, a granted-year badge and a link.

| Command | What it does | When CI runs it |
|---------|--------------|-----------------|
| `make check` | Lints `README.md` (`make lint`), builds the site into `docs/`, checks the built page (`make site-check`), and runs the unit tests. | Every pull request and every push to `main`, on Python 3.13 and 3.11 |
| `make site-check` | Reads the built `docs/index.html` the way a browser and a search engine do. See below. | Inside `make check`, and again with `--require-preview-png` after the PNG preview is rendered |
| `make behaviour-check` | Opens the built page in a local Chrome or Chromium and uses it: research areas, section bar, links to items, copying, theme and the hero line, in a desktop window and on a phone with reduced motion. Without a browser it prints a notice. | On every pull request and before every deploy, with `--require` |
| `make preview-image` | Builds the site, then rasterizes `docs/og-preview.svg` to `docs/og-preview.png` with a local Chrome or Chromium. Without a browser it prints a notice and skips the image. | CI runs `scripts/render_og_png.py --require` on every pull request and before every deploy, and fails if the image cannot be made |
| `make check-dois` | Looks up every DOI linked from the README at doi.org. It needs network access. | Pull requests that touch `README.md` or the link checks, every Monday at 03:17 UTC, and on demand from the Actions tab |
| `make check-repos` | Asks the GitHub API about every `https://github.com/<owner>/<repo>` link in the README, and requests every link to the main site, including its `#section`. It needs network access; set `GITHUB_TOKEN` to raise the rate limit. | With `make check-dois`, in the same workflow |
| `make check-links` | Runs `make check-dois` and `make check-repos`. | |

`make check-dois` fails when a `https://doi.org/` link is not registered, because that link shows "DOI Not Found" to visitors, and when the title registered for a DOI is clearly a different paper from the README row's title, which catches typos that land on another registered DOI. A smaller title difference is only a warning. If doi.org cannot be reached, it warns instead of failing.

`make check-repos` fails when a linked repository is missing or private, because visitors who click the link see GitHub's 404 page. A renamed repository is a warning that names the new link, since GitHub still redirects the old one, and an archived repository is a notice. It also fails when a page, file or section of the main site that the README links, such as the CV, is gone. If the GitHub API or the site cannot be reached or rate-limits the check, it warns instead of failing.

`make site-check` fails when the finished page stops holding together: a missing language, title or h1, a meta description cut mid-sentence, headings that skip a level, duplicate ids or links and labels pointing at ids that do not exist, landmarks out of place, images, links, buttons or tables without accessible names, unsafe links, a canonical or `og:url` that does not name this page, structured data that does not parse or refers to undefined nodes, a Content-Security-Policy whose hashes do not match the inline scripts, scripts, styles or fonts loaded from other sites, local files missing from the build, an em or en dash in visible text, or a page over its size budget (80 KB page, 50 KB per font, 160 KB first load). Images from other sites, images without a size and a description shorter than 50 or longer than 220 characters are only warnings, since README content causes them.

The weekly scheduled run also fails when a publisher link's DOI starts resolving at doi.org, so GitHub emails you that the link can be switched.

Scheduled runs can start hours after 03:17 UTC when GitHub is busy. GitHub also disables scheduled workflows in a public repository after 60 days without activity; re-enable "Check README links" from the Actions tab if that happens.

The scripts need Python 3.11 or newer and only the standard library. CI runs `make check` on 3.13 and on 3.11.

Dependabot opens a pull request when a GitHub Action used by the workflows has a new major version, at most one a month.

## Build and deploy

- `docs/` is generated and git-ignored. Do not commit it.
- Fonts are self-hosted: `assets/fonts/` holds the Fraunces and Manrope latin subsets with their OFL licenses, and the build copies them to `docs/fonts/`. The page makes no requests to other sites.
- shields.io badges without a logo, such as the patent badges, are drawn as HTML on the site instead of loading the image. They take the page's colours in both themes, not the badge's own.
- A table whose first column is only years, such as the publication tables, is shown as a dated list: the years form a column on the left and each quoted title is set darker. Other tables keep their header row.
- The link preview image (`og-preview.svg`, rendered to PNG) shows the name, role, institution and summary on the left and the first four research areas on the right. Its address ends in a hash of its content, so chats that cached an older one fetch the new one.
- On every push to `main`, the Deploy workflow runs `make check`, renders the PNG link preview, and publishes `docs/` to GitHub Pages.
- The footer's "Updated" date and the site's modified dates come from the last commit that changed `README.md`.
- The meta description is the intro paragraphs that fit in 220 characters, never cut mid-sentence. The first paragraph that does not fit keeps only the part before its first colon, if that part reads as a sentence. The link preview image uses a shorter version.
- The page is canonical for itself (`https://concrete-sangminlee.github.io/concrete-sangminlee/`), as are `og:url` and the preview image URL. Search engines and Lighthouse reject a canonical that points at a different page.
- The site publishes no `sitemap.xml` or `robots.txt`: it is served under a project path, where crawlers only read the main site's files.
- The page's behaviour is `PAGE_SCRIPT` in `scripts/build_readme_page.py`; with JavaScript off the page shows everything in place. When it changes, change the matching step in `scripts/check_behaviour.py`.
- A Content-Security-Policy meta tag allows only the page's own three inline scripts, by SHA-256 hash, which the build computes from the template. Changing one of them needs no manual step, and a script in the README does not run. Fetches are allowed to this origin only: with none allowed, Lighthouse could not read `/robots.txt` and lowered the SEO score.
