"""site_shell: the helpers every rendered page leans on."""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import site_shell as shell_mod  # noqa: E402


def test_parse_iso_treats_a_naive_stamp_as_utc():
    assert shell_mod.parse_iso("2026-08-25T05:00:00").tzinfo == dt.UTC


def test_parse_iso_keeps_an_explicit_offset():
    value = shell_mod.parse_iso("2026-08-25T05:00:00+00:00")
    assert value == dt.datetime(2026, 8, 25, 5, tzinfo=dt.UTC)


def test_stamp_formats_and_passes_through_garbage():
    assert shell_mod.stamp("2026-08-25T05:09:00+00:00") == "2026-08-25 05:09 UTC"
    assert shell_mod.stamp("not a date") == "not a date"


def test_days_between_never_goes_negative():
    a = dt.datetime(2026, 8, 25, tzinfo=dt.UTC)
    b = dt.datetime(2026, 8, 20, tzinfo=dt.UTC)
    assert shell_mod.days_between(a, b) == 5
    assert shell_mod.days_between(b, a) == 0


def test_load_reads_json_and_yaml(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps({"k": 1}), encoding="utf-8")
    (tmp_path / "a.yaml").write_text("k: 2\n", encoding="utf-8")
    assert shell_mod.load(tmp_path / "a.json") == {"k": 1}
    assert shell_mod.load(tmp_path / "a.yaml") == {"k": 2}


def test_esc_and_thousands():
    assert shell_mod.esc('<a "b">') == "&lt;a &quot;b&quot;&gt;"
    assert shell_mod.thousands(9966) == "9,966"


def test_baseurl_links_the_index_file_that_resolves():
    html = shell_mod.baseurl("https://r.example/el10/", "rpm")
    assert 'href="https://r.example/el10/repodata/repomd.xml"' in html
    assert "<a" not in shell_mod.baseurl("https://r.example/x", "unknown")


def test_pill_carries_icon_and_word():
    html = shell_mod.pill("good", "ok")
    assert "pill-good" in html and "ok" in html and "ico" in html
