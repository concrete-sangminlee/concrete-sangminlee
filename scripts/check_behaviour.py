"""Use the built page in Chrome the way a visitor does, and fail when something does not respond.

Usage: python3 scripts/check_behaviour.py [--require] [--site DIR]

The unit tests and check_site.py read the page's source; neither runs its script.
This serves docs/ on 127.0.0.1, adds PROBE to the page, opens it in the browser
that render_og_png.py uses, and waits for the probe to report what failed. The
page's own Content-Security-Policy stays in force; only the probe's hash is added.

It covers the research areas, the section bar, links to sections and items,
copying a citation, the theme button and the hero line. One run is a desktop
window, the other a phone with reduced motion.

Without --require, a missing browser is only a notice. CI uses --require.
"""

from __future__ import annotations

import argparse
import base64
import functools
import hashlib
import http.server
import importlib.util
import json
import queue
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "docs"
TIMEOUT = 30.0
RUNS = (
    ("desktop", ("--window-size=1280,900",)),
    ("phone, reduced motion", ("--window-size=500,800", "--force-prefers-reduced-motion")),
)

_SPEC = importlib.util.spec_from_file_location("render_og_png", Path(__file__).with_name("render_og_png.py"))
assert _SPEC and _SPEC.loader
_PREVIEW = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_PREVIEW)
find_browser = _PREVIEW.find_browser

PROBE = r"""
(function () {
  var failed = [], root = document.documentElement;
  function ok(value, what) { if (!value) failed.push(what); }
  function all(selector) { return [].slice.call(document.querySelectorAll(selector)); }
  function wait(ms) { return new Promise(function (done) { setTimeout(done, ms); }); }
  function marked() { return all('.nav a[aria-current]').map(function (a) { return a.hash; }).join(' ') || 'nothing'; }
  function press(element, key, more) {
    var event = new KeyboardEvent('keydown', Object.assign({ key: key, bubbles: true, cancelable: true }, more));
    element.dispatchEvent(event);
    return event.defaultPrevented;
  }
  async function until(test, tries) {
    for (var i = 0; i < (tries || 40) && !test(); i++) await wait(50);
    return test();
  }

  window.addEventListener('error', function (e) { failed.push('Script error: ' + e.message); });
  window.addEventListener('unhandledrejection', function (e) { failed.push('Unhandled rejection: ' + e.reason); });
  document.addEventListener('securitypolicyviolation', function (e) { failed.push('The page policy blocked a ' + e.violatedDirective + '.'); });

  async function areas() {
    var tabs = all('[role=tab]'), panels = all('[role=tabpanel]');
    if (!tabs.length) return;
    function only(i, when) {
      ok(tabs.every(function (t, k) { return (t.getAttribute('aria-selected') === 'true') === (k === i) && (t.tabIndex === 0) === (k === i); }),
        when + ': area ' + (i + 1) + ' should be the only one selected.');
      ok(panels.every(function (p, k) { return (p.getClientRects().length > 0) === (k === i); }), when + ': panel ' + (i + 1) + ' should be the only one shown.');
    }
    var last = tabs.length - 1;
    ok(tabs[0].getClientRects().length, 'The list of research areas is hidden.');
    only(0, 'At first');
    tabs[last].click();
    only(last, 'After a click');
    press(tabs[last], 'ArrowRight');
    only(0, 'After the right arrow on the last area');
    press(tabs[0], 'ArrowDown');
    only(1, 'After the down arrow');
    ok(document.activeElement === tabs[1], 'Focus does not follow the arrow keys.');
    ok(!press(tabs[1], 'ArrowLeft', { altKey: true }), 'Alt and an arrow, the browser\'s Back, is taken by the research areas.');
    press(tabs[1], 'Home');
  }

  async function sections() {
    var links = all('.nav a');
    for (var i = 0; i < links.length; i++) {
      links[i].click();
      var hash = links[i].hash;
      ok(await until(function () { return marked() === hash; }), 'The section bar marks ' + marked() + ' after a click on ' + hash + '.');
      ok(document.querySelector('.nav-wrap').getBoundingClientRect().top > -1, 'The section bar scrolls away at ' + hash + '.');
      ok(!all('.cite-title').some(function (t) { return getComputedStyle(t).backgroundColor !== 'rgba(0, 0, 0, 0)'; }), hash + ' highlights titles inside it.');
    }
    if (links.length > 1) {
      history.back();
      hash = links[links.length - 2].hash;
      ok(await until(function () { return marked() === hash; }), 'The section bar marks ' + marked() + ' after Back to ' + hash + '.');
    }
    window.scrollTo(0, 0);
    ok(await until(function () { return marked() === 'nothing'; }), 'The section bar still marks ' + marked() + ' at the top.');
    // Reading on without a link: the bar follows the page. The last screenful only has to end at the last section.
    function top(link) { return document.getElementById(link.hash.slice(1)).getBoundingClientRect().top; }
    function first(link) { return links.filter(function (other) { return Math.abs(top(other) - top(link)) < 4; })[0].hash; }
    for (i = 0; i < links.length; i++) {
      window.scrollBy(0, top(links[i]) - 100);
      if (root.scrollHeight - window.innerHeight - window.scrollY <= window.innerHeight) break;
      hash = first(links[i]);
      ok(await until(function () { return marked() === hash; }), 'The section bar marks ' + marked() + ' while ' + hash + ' is read.');
    }
    window.scrollTo(0, root.scrollHeight);
    hash = links.length ? first(links[links.length - 1]) : 'nothing';
    ok(await until(function () { return marked() === hash; }), 'The section bar marks ' + marked() + ' at the end of the page.');
    window.scrollTo(0, 0);
    await until(function () { return marked() === 'nothing'; });
    var item = document.querySelector('.theme-panel a[href^="#"]');
    if (item) {
      var target = document.getElementById(item.hash.slice(1));
      item.click();
      ok(await until(function () { return marked() === '#' + target.closest('.section-card').id; }), 'The section bar marks ' + marked() + ' after a link to ' + item.hash + '.');
    }
    window.scrollTo(0, 0);
  }

  async function copying() {
    var button = document.querySelector('.copy'), copied = null;
    if (!button) return;
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: function (text) { copied = text; return Promise.resolve(); } } });
    var label = button.textContent, height = root.scrollHeight;
    ok(button.getClientRects().length, 'The copy button is hidden.');
    button.click();
    await wait(20);
    ok(copied && copied === button.dataset.copy, 'Copy citation does not copy the citation.');
    ok(button.textContent === 'Copied' && document.querySelector('[role=status]').textContent === 'Copied', 'Copying is not announced.');
    ok(root.scrollHeight === height, 'Copying changes the height of the page.');
    ok(await until(function () { return button.textContent === label; }, 80), 'The copy button does not get its label back.');
    copied = null;
    navigator.clipboard.writeText = function () { return Promise.reject(new Error('refused')); };
    document.execCommand = function () { copied = document.activeElement.value; return true; };
    button.click();
    ok(await until(function () { return button.textContent === 'Copied'; }) && copied === button.dataset.copy, 'Copy citation does nothing where the clipboard API is refused.');
  }

  async function theme() {
    var toggle = document.querySelector('.theme-toggle'), before = getComputedStyle(document.body).backgroundColor, pressed = toggle.getAttribute('aria-pressed');
    toggle.click();
    ok(await until(function () { return getComputedStyle(document.body).backgroundColor !== before; }), 'The theme button does not change the colours.');
    ok(toggle.getAttribute('aria-pressed') !== pressed, 'The theme button does not say that it is pressed.');
    ok(localStorage.getItem('theme') === root.getAttribute('data-theme'), 'The chosen theme is not saved.');
    ok(all('meta[name=theme-color]').every(function (m) { return m.content === getComputedStyle(root).getPropertyValue('--bg').trim(); }), 'The browser bar does not follow the theme.');
  }

  async function line() {
    var path = document.querySelector('.signal path'), still = matchMedia('(prefers-reduced-motion:reduce)').matches;
    var moved = await until(function () { return path.getAttribute('d').length > 20; });
    ok(moved !== still, still ? 'The hero line moves although reduced motion is on.' : 'The hero line does not move.');
  }

  window.addEventListener('load', async function () {
    try {
      root.style.scrollBehavior = 'auto';
      var steps = [line, areas, sections, copying, theme];
      // A broken step makes the later ones wait in vain, so stop at the first.
      for (var i = 0; i < steps.length && !failed.length; i++) await steps[i]();
    } catch (error) {
      failed.push('The check stopped: ' + error.message);
    }
    fetch('probe', { method: 'POST', body: JSON.stringify(failed) });
  });
})();
"""


def with_probe(page: str) -> str:
    """The page with PROBE as its first script, allowed by the page's own policy."""
    digest = base64.b64encode(hashlib.sha256(PROBE.encode("utf-8")).digest()).decode("ascii")
    page = page.replace("script-src ", f"script-src 'sha256-{digest}' ", 1)
    return page.replace("<title>", f"<script>{PROBE}</script><title>", 1)


def probe(browser: str, site: Path, flags: tuple[str, ...] = (), timeout: float = TIMEOUT) -> list[str] | None:
    """Open the page once. Returns what failed, or None when the page never reported back."""
    page = with_probe((site / "index.html").read_text(encoding="utf-8")).encode("utf-8")
    results: queue.Queue[list[str]] = queue.Queue()

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != "/":
                super().do_GET()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def do_POST(self) -> None:
            results.put(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        command = [
            browser,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--no-first-run",
            f"--user-data-dir={profile}",
            *flags,
            f"http://127.0.0.1:{server.server_port}/",
        ]
        chrome = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            return results.get(timeout=timeout)
        except queue.Empty:
            return None
        finally:
            chrome.kill()
            chrome.wait()
            server.shutdown()
            server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Use the built page in Chrome and report what does not respond.")
    parser.add_argument("--site", type=Path, default=DOCS_DIR)
    parser.add_argument("--require", action="store_true", help="fail if there is no browser")
    args = parser.parse_args(argv)

    if not (args.site / "index.html").is_file():
        print(f"error: {args.site / 'index.html'} does not exist; run the site build first.", file=sys.stderr)
        return 1
    browser = find_browser()
    if browser is None:
        message = "No Chromium-family browser found, so the page's behaviour was not checked."
        print(f"{'error' if args.require else 'notice'}: {message}", file=sys.stderr if args.require else sys.stdout)
        return 1 if args.require else 0

    problems: list[str] = []
    for name, flags in RUNS:
        # A slow machine can miss the time limit once; what the page itself reports is final.
        failed = probe(browser, args.site, flags)
        if failed is None:
            failed = probe(browser, args.site, flags)
        if failed is None:
            failed = [f"The page did not report back within {TIMEOUT:.0f} seconds."]
        problems += [f"{name}: {message}" for message in failed]
    for problem in problems:
        print(f"error: {problem}")
    print("Behaviour check: OK." if not problems else f"Behaviour check: {len(problems)} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
