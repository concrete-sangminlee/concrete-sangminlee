PYTHON ?= python3

.PHONY: lint build site-check behaviour-check preview-image test check check-dois check-repos check-links

# Fails when README.md drifts from the shapes the site and structured data rely on.
lint:
	$(PYTHON) scripts/lint_readme.py

build:
	$(PYTHON) scripts/build_readme_page.py

# Reads the built page in docs/ the way a browser and a crawler do; run after `build`.
site-check:
	$(PYTHON) scripts/check_site.py

# Uses the built page in a local Chrome or Chromium, if one is found; run after `build`.
behaviour-check:
	$(PYTHON) scripts/check_behaviour.py

# Rasterizes docs/og-preview.svg to PNG with a local Chrome or Chromium, if one is found.
preview-image: build
	$(PYTHON) scripts/render_og_png.py

test:
	$(PYTHON) -m unittest discover -s tests -p 'test_*.py'

check: lint build site-check test

# Needs network access to doi.org; not part of `check`.
check-dois:
	$(PYTHON) scripts/check_dois.py

# Needs network access to api.github.com; set GITHUB_TOKEN to raise the rate limit. Not part of `check`.
check-repos:
	$(PYTHON) scripts/check_repo_links.py

# Both online checks, as the weekly workflow runs them.
check-links: check-dois check-repos
