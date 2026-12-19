"""repository_browser_view: the package browser, written to a tmp tree."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import repository_browser_view as browser  # noqa: E402
from site_shell import parse_iso  # noqa: E402

NOW = parse_iso("2026-08-25T06:00:00+00:00")

CONTENTS = {
    "generated": "2026-08-25T05:00:00+00:00",
    "totals": {"names": 1, "packages": 1},
    "indexes": [
        {"target": "el10", "arches": ["x86_64"], "format": "rpm",
         "url": "https://r.example/el10/", "error": None,
         "packages": [{"name": "foo", "evr": "0:1.0-1", "arch": "x86_64",
                       "source": "foo-src", "location": "Packages/foo.rpm"}]},
        {"target": "arch", "arches": ["x86_64"], "format": "pkg.tar.zst",
         "url": "https://r.example/arch/", "error": "HTTP 404",
         "packages": []},
    ],
}
CONTRACT = {"targets": {"el10": {"format": "rpm"},
                        "gentoo": {"format": "gpkg"}}}


def test_slug_is_filename_safe():
    assert browser.slug("https://r.example/el10/x86_64/") == "r-example-el10-x86-64"


def test_repo_rows_carry_slug_and_count_and_keep_every_index():
    rows = browser.repo_rows(CONTENTS)
    assert {r["slug"] for r in rows} == {"r-example-el10", "r-example-arch"}
    assert {r["target"]: r["count"] for r in rows} == {"el10": 1, "arch": 0}


def test_write_browser_writes_overview_and_one_page_per_readable_index(tmp_path):
    written = browser.write_browser(CONTENTS, CONTRACT, tmp_path, NOW)
    assert written == 2                       # overview + the one readable index
    overview = (tmp_path / "packages.html").read_text(encoding="utf-8")
    assert "unreachable" in overview
    assert "gentoo" in overview               # declared but not listed
    pages = list((tmp_path / "repo").glob("*.html"))
    assert [p.stem for p in pages] == ["r-example-el10"]
    assert "Packages/foo.rpm" in pages[0].read_text(encoding="utf-8")
