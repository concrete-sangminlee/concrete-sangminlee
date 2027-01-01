from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, module)
    spec.loader.exec_module(module)
    return module


CHECK = load("check_behaviour")
SITE = load("build_readme_page")


class CheckBehaviourTests(unittest.TestCase):
    def run_main(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            code = CHECK.main(list(args))
        return code, out.getvalue()

    def site(self, tmp: str) -> str:
        (Path(tmp) / "index.html").write_text(SITE.render_site("# Jane Doe\n\nText.\n"), encoding="utf-8")
        return tmp

    def test_probe_is_allowed_and_the_page_keeps_its_policy(self) -> None:
        page = SITE.render_site("# Jane Doe\n\nText.\n")
        probed = CHECK.with_probe(page)
        policy = re.compile(r"script-src ([^;]*)")
        digest = base64.b64encode(hashlib.sha256(CHECK.PROBE.encode()).digest()).decode()
        self.assertEqual(policy.search(probed).group(1), f"'sha256-{digest}' {policy.search(page).group(1)}")
        self.assertLess(probed.index(CHECK.PROBE), probed.index("localStorage.getItem"))

    def test_missing_browser_fails_only_when_required(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(CHECK, "find_browser", return_value=None):
            self.assertEqual(self.run_main("--site", self.site(tmp))[0], 0)
            self.assertEqual(self.run_main("--site", self.site(tmp), "--require")[0], 1)

    def test_problems_fail_the_run_and_silence_is_tried_twice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(CHECK, "find_browser", return_value="chrome"):
            site = self.site(tmp)
            with mock.patch.object(CHECK, "probe", side_effect=[["The theme button is dead."], None, []]):
                code, output = self.run_main("--site", site)
            self.assertEqual((code, "desktop: The theme button is dead." in output), (1, True))
            with mock.patch.object(CHECK, "probe", return_value=None) as probe:
                code, output = self.run_main("--site", site)
            self.assertEqual((code, probe.call_count), (1, 4))
            self.assertIn("did not report back", output)

    def test_needs_a_built_site(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.run_main("--site", tmp)[0], 1)


if __name__ == "__main__":
    unittest.main()
