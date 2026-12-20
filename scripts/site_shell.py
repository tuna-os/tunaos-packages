"""Shared page shell, style tokens and formatting helpers for the Pages site.

Side-effect free apart from `load`, which only reads.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import pathlib

import yaml

import factory_contract

# How old a measurement may be before the page stops presenting it as current.
# Matches the ::warning threshold in scripts/factory-status.py so the page and
# the workflow cannot disagree about what "stale" means.
STALE_AFTER_DAYS = 2

# Palette parameters, taken unchanged from the data-viz reference instance.
# Only two encodings are used and neither is categorical:
#   * built-vs-remaining is part-to-whole, so it takes the SEQUENTIAL hue
#     (one blue) against a neutral remainder -- target identity is carried by
#     the row label, never by colour, so no per-target hue is invented and
#     there is no categorical palette to validate;
#   * state takes the reserved status palette, always with an icon and a word
#     beside it so the colour never carries the meaning alone.
TOKENS_LIGHT = {
    "surface-1": "#fcfcfb",
    "surface-2": "#f0efec",
    "surface-3": "#e4e3df",
    "border": "#d9d8d3",
    "text-primary": "#0b0b0b",
    "text-secondary": "#52514e",
    "text-muted": "#77756f",
    "fill": "#2a78d6",
    "fill-soft": "#cde2fb",
    "good": "#0ca30c",
    "warning": "#fab219",
    "serious": "#ec835a",
    "critical": "#d03b3b",
}
TOKENS_DARK = {
    "surface-1": "#1a1a19",
    "surface-2": "#242423",
    "surface-3": "#2e2e2c",
    "border": "#3a3a37",
    "text-primary": "#ffffff",
    "text-secondary": "#c3c2b7",
    "text-muted": "#96958c",
    "fill": "#3987e5",
    "fill-soft": "#184f95",
    "good": "#0ca30c",
    "warning": "#fab219",
    "serious": "#ec835a",
    "critical": "#d03b3b",
}

# Status is icon + label + colour, never colour alone.
STATE_ICONS = {
    "good": "●",
    "warning": "▲",
    "serious": "▲",
    "critical": "■",
    "muted": "○",
}


def thousands(value: int) -> str:
    """9966 is a count someone has to read, not an identifier."""
    return f"{value:,}"


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def load(path: pathlib.Path):
    text = path.read_text(encoding="utf-8")
    return json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)


def parse_iso(stamp: str) -> dt.datetime:
    value = dt.datetime.fromisoformat(stamp)
    return value if value.tzinfo else value.replace(tzinfo=dt.UTC)


def stamp(value: str) -> str:
    """One date format for the whole site.

    The status half wrote "2026-08-25 05:09 UTC" and the browser half wrote
    the raw ISO string; on two linked pages that reads as two different
    clocks."""
    try:
        return parse_iso(value).strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return value


def days_between(later: dt.datetime, earlier: dt.datetime) -> int:
    return max(0, (later - earlier).days)


# The file each format's index metadata actually lives in, relative to the
# baseurl. A baseurl is what you hand a package manager; it is NOT a page --
# R2 serves objects and has no directory listing, so linking the bare prefix
# gives every reader a 404 (measured 2026-08-26: all 8 of them). These DO
# resolve, so they are what gets linked; the baseurl itself is rendered as
# copyable text.
INDEX_FILE = {
    "rpm": "repodata/repomd.xml",
    "deb": "InRelease",
    "pkg.tar.zst": "tunaos.db",
    "gpkg": "Packages",
}


def baseurl(url: str, fmt: str = "rpm", names: str = "") -> str:
    """A served index, shown as copyable text plus a link that resolves."""
    meta = INDEX_FILE.get(fmt)
    tail = f' <span class="dim">{esc(names)}</span>' if names else ""
    if not meta:
        return f"<code>{esc(url)}</code>{tail}"
    href = url.rstrip("/") + "/" + meta
    return (f"<code>{esc(url)}</code> "
            f'<a class="meta" href="{esc(href)}">index</a>{tail}')


def pill(state: str, label: str) -> str:
    """A state chip: colour, icon and word together."""
    return (f'<span class="pill pill-{esc(state)}">'
            f'<span class="ico" aria-hidden="true">{STATE_ICONS[state]}</span>'
            f"{esc(label)}</span>")


def style() -> str:
    def block(tokens):
        return "".join(f"--{k}:{v};" for k, v in tokens.items())
    return (
        "<style>"
        f":root{{{block(TOKENS_LIGHT)}color-scheme:light;}}"
        f"@media (prefers-color-scheme:dark){{:root:not([data-theme=\"light\"])"
        f"{{{block(TOKENS_DARK)}color-scheme:dark;}}}}"
        f":root[data-theme=\"dark\"]{{{block(TOKENS_DARK)}color-scheme:dark;}}"
        "*{box-sizing:border-box}"
        "body{margin:0;background:var(--surface-1);color:var(--text-primary);"
        "font:16px/1.55 ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,"
        "Helvetica,Arial,sans-serif;}"
        ".wrap{max-width:1080px;margin:0 auto;padding:32px 20px 64px}"
        "h1{font-size:1.6rem;margin:0 0 4px}"
        "h2{font-size:1.15rem;margin:40px 0 12px;padding-bottom:8px;"
        "border-bottom:1px solid var(--border)}"
        "h3{font-size:1rem;margin:22px 0 8px}"
        "a{color:var(--fill)}"
        ".sub{color:var(--text-secondary);margin:0 0 8px}"
        ".lede{color:var(--text-secondary);margin:0 0 14px;max-width:70ch}"
        ".tiles{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,"
        "minmax(190px,1fr));margin:20px 0 10px}"
        ".tile{background:var(--surface-2);border:1px solid var(--border);"
        "border-radius:10px;padding:14px 16px}"
        ".tile-n{font-size:1.9rem;font-weight:650;letter-spacing:-.02em}"
        ".tile-k{font-weight:600;font-size:.9rem}"
        ".tile-s{color:var(--text-muted);font-size:.78rem;margin-top:2px}"
        ".measured{color:var(--text-muted);font-size:.85rem;margin:6px 0 0}"
        ".alarm{background:var(--surface-2);border:1px solid var(--critical);"
        "border-radius:10px;padding:12px 14px;margin:14px 0 0;"
        "color:var(--text-secondary);font-size:.9rem}"
        ".grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,"
        "minmax(300px,1fr))}"
        ".card{background:var(--surface-2);border:1px solid var(--border);"
        "border-radius:12px;padding:14px 16px}"
        ".card h3{margin:0 0 6px;font-size:1rem}"
        ".arch{color:var(--text-muted);font-weight:500;font-size:.85rem}"
        ".counts{margin:0 0 8px;font-size:.9rem;color:var(--text-secondary)}"
        ".counts strong{font-size:1.25rem;color:var(--text-primary)}"
        ".need{float:right;color:var(--text-muted)}"
        ".bar{height:10px;border-radius:5px;background:var(--surface-3);"
        "overflow:hidden;display:flex}"
        ".bar-fill{background:var(--fill);border-radius:5px;"
        "box-shadow:0 0 0 2px var(--surface-2)}"
        ".badges{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}"
        ".pill{display:inline-flex;align-items:center;gap:5px;font-size:.75rem;"
        "border-radius:999px;padding:2px 9px;background:var(--surface-3);"
        "border:1px solid var(--border);color:var(--text-secondary)}"
        ".ico{font-size:.7em;line-height:1}"
        ".pill-good .ico{color:var(--good)}.pill-warning .ico{color:var(--warning)}"
        ".pill-serious .ico{color:var(--serious)}"
        ".pill-critical{border-color:var(--critical)}"
        ".pill-critical .ico{color:var(--critical)}"
        ".pill-muted .ico{color:var(--text-muted)}"
        # overflow-wrap:anywhere breaks a long URL only where it must,
        # instead of mid-token on every line the way break-all did.
        ".idx{margin:10px 0 0;padding-left:16px;font-size:.78rem;"
        "color:var(--text-secondary);overflow-wrap:anywhere}"
        ".idx li{margin-bottom:4px}"
        "a.meta{font-size:.9em;white-space:nowrap}"
        ".dim{color:var(--text-muted)}"
        ".reason{color:var(--text-secondary);font-size:.85rem}"
        ".gaps{padding-left:18px}.gaps li{margin-bottom:10px}"
        "table{border-collapse:collapse;width:100%;font-size:.85rem;"
        "display:block;overflow-x:auto;white-space:nowrap}"
        "th,td{text-align:left;padding:7px 10px;"
        "border-bottom:1px solid var(--border)}"
        "th{color:var(--text-secondary);font-weight:600}"
        "td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}"
        "code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;"
        "font-size:.85em}"
        "input[type=search]{width:100%;max-width:420px;padding:8px 11px;"
        "font:inherit;font-size:.9rem;border-radius:8px;margin:4px 0 6px;"
        "border:1px solid var(--border);background:var(--surface-2);"
        "color:var(--text-primary)}"
        "pre{background:var(--surface-2);border:1px solid var(--border);"
        "border-radius:8px;padding:12px 14px;overflow-x:auto;font-size:.85rem}"
        "tr[hidden]{display:none}"
        ".tableview{margin-top:16px}"
        ".tableview summary{cursor:pointer;color:var(--text-secondary);"
        "font-size:.85rem}"
        "footer{margin-top:48px;padding-top:16px;"
        "border-top:1px solid var(--border);color:var(--text-muted);"
        "font-size:.8rem}"
        "</style>"
    )


def shell(title: str, description: str, body: str, *, depth: int = 0,
          script: str = "") -> str:
    """The page frame both the status page and the browser pages wear."""
    up = "../" * depth
    return (
        "<!doctype html>"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{esc(title)}</title>"
        f'<meta name="description" content="{esc(description)}">'
        f"{style()}</head><body><div class=wrap>"
        f"{body}"
        "<footer>Generated by <code>scripts/render-factory-site.py</code> "
        "from <code>docs/repo-contents.json</code>, which "
        "<code>scripts/snapshot-repo-contents.py</code> reads from the served "
        "indexes themselves. Nothing here is a hand-kept list. "
        f'<a href="{up}index.html">Factory status</a> &middot; '
        '<a href="https://github.com/tuna-os/tunaos-packages">Source</a>.'
        f"</footer></div>{script}</body></html>"
    )


def targets_map(contract) -> dict[str, dict]:
    """Declared targets as plain reporting dicts, from a dict or a typed contract."""
    if contract is None:
        return {}
    if isinstance(contract, factory_contract.FactoryContract):
        return {name: tc.reporting.as_dict()
                for name, tc in contract.targets.items()}
    return contract.get("targets") or {}
