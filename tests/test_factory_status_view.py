"""factory_status_view: the status page's pieces, on small fixtures."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import factory_status_view as view  # noqa: E402
from site_shell import parse_iso  # noqa: E402

NOW = parse_iso("2026-08-25T06:00:00+00:00")

STATUS = {
    "measured_at": "2026-08-25T05:00:00+00:00",
    "targets": {"el10": {"x86_64": {
        "built": ["a", "b"], "needed": ["c"], "catalog_entries": 3,
        "indexes": [{"baseurl": "https://r.example/el10/",
                     "package_names": 2}]}}},
    "unmeasured_targets": {},
    "trend": {}, "history": [], "desktop_coverage": {},
}
CONTRACT = {"targets": {"el10": {
    "status": "supported", "format": "rpm", "buildroot": "epel-10",
    "architectures": ["x86_64"], "repository": "rpm-md",
    "published_index": {"x86_64": "https://r.example/el10/"}}}}
CELLS = {"native_builds": []}


def test_delta_text():
    assert view.delta_text(3) == "+3"
    assert view.delta_text(-2) == "-2"
    assert view.delta_text(0) == "no change"


def test_bar_states_built_of_total():
    assert 'aria-label="2 of 3 built"' in view.bar(2, 1)
    assert "width:0.0%" in view.bar(0, 0)


def test_render_is_a_full_document_naming_the_target():
    page = view.render(STATUS, CONTRACT, CELLS, NOW)
    assert page.lstrip().lower().startswith("<!doctype html")
    assert "el10" in page


def test_render_is_deterministic_for_a_pinned_now():
    assert (view.render(STATUS, CONTRACT, CELLS, NOW)
            == view.render(STATUS, CONTRACT, CELLS, NOW))
