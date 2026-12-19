"""The factory-status view: coverage, trends, desktop readiness, build cells.

Pure functions from parsed measurements to an HTML string; no I/O.
"""
from __future__ import annotations

import datetime as dt

from site_shell import (  # noqa: F401
    STALE_AFTER_DAYS,
    STATE_ICONS,
    baseurl,
    days_between,
    esc,
    parse_iso,
    pill,
    stamp,
    style,
    thousands,
)


def delta_text(value: int) -> str:
    """Signed movement. Zero reads as 'no change', not as '+0'."""
    if value > 0:
        return f"+{value}"
    return str(value) if value else "no change"


def bar(built: int, needed: int) -> str:
    """Part-to-whole, one hue against a neutral remainder.

    Direct-labelled rather than legended: with two segments and the numbers
    written beside the bar, a legend box would restate what the labels say.
    """
    total = built + needed
    percent = (built / total * 100) if total else 0.0
    return (
        f'<div class="bar" role="img" aria-label="{built} of {total} built">'
        f'<div class="bar-fill" style="width:{percent:.1f}%"></div>'
        f"</div>"
    )


def coverage_rows(status: dict, contract: dict | None = None) -> list[dict]:
    """One row per measured target x architecture, in a stable order."""
    formats = {t: (c or {}).get("format", "rpm")
               for t, c in ((contract or {}).get("targets") or {}).items()}
    rows = []
    trend_rows = (status.get("trend") or {}).get("rows") or {}
    for target in sorted(status.get("targets") or {}):
        for arch in sorted(status["targets"][target]):
            data = status["targets"][target][arch]
            built = len(data.get("built") or [])
            needed = len(data.get("needed") or [])
            rows.append({
                "target": target,
                "arch": arch,
                "built": built,
                "needed": needed,
                "indexes": data.get("indexes") or [],
                "format": formats.get(target, "rpm"),
                "trend": trend_rows.get(f"{target}/{arch}") or {},
            })
    return rows


def render_hero(status: dict, contract: dict, rows: list[dict],
                now: dt.datetime) -> str:
    declared = len(contract.get("targets") or {})
    measured = len({r["target"] for r in rows})
    built = sum(r["built"] for r in rows)
    needed = sum(r["needed"] for r in rows)
    measured_at = parse_iso(status["measured_at"])
    age = days_between(now, measured_at)

    stale = ""
    if age > STALE_AFTER_DAYS:
        stale = (
            f'<p class="alarm">{pill("critical", "Stale measurement")}'
            f" These numbers are {age} days old. The daily refresh is not"
            " landing, so treat every figure below as history rather than"
            " as the factory's current state.</p>"
        )

    plural = "" if age == 1 else "s"
    age_note = "" if age == 0 else f" &middot; {age} day{plural} ago"

    tiles = [
        ("Targets declared", declared, "in the factory contract"),
        ("Targets measured", measured, "serving an index that resolves"),
        ("Packages built", built, "across every measured target x arch"),
        ("Still needed", needed, "declared in a catalog, not yet served"),
    ]
    cells = "".join(
        f'<div class="tile"><div class="tile-n">{value}</div>'
        f'<div class="tile-k">{esc(label)}</div>'
        f'<div class="tile-s">{esc(sub)}</div></div>'
        for label, value, sub in tiles
    )
    return (
        f'<section class="hero"><div class="tiles">{cells}</div>{stale}'
        f'<p class="measured">Measured '
        f'<time datetime="{esc(status["measured_at"])}">'
        f'{esc(measured_at.strftime("%Y-%m-%d %H:%M UTC"))}</time>'
        f"{age_note}</p></section>"
    )


def render_coverage(rows: list[dict]) -> str:
    if not rows:
        return ""
    cards = []
    for row in rows:
        trend = row["trend"]
        badges = []
        if trend.get("new"):
            badges.append(pill("good", "newly measured"))
        for name in (trend.get("regressed") or [])[:1]:
            count = len(trend["regressed"])
            label = (f"REGRESSED: {count} name{'' if count == 1 else 's'} "
                     f"no longer served")
            badges.append(pill("critical", label))
        stalled = trend.get("stalled")
        if stalled:
            prefix = "≥ " if stalled.get("at_least") else ""
            badges.append(pill(
                "warning", f"flat {prefix}{stalled['days']} days"))
        built_delta = trend.get("built_delta")
        if built_delta:
            badges.append(pill("good" if built_delta > 0 else "serious",
                               f"built {delta_text(built_delta)}"))

        indexes = "".join(
            "<li>" + baseurl(i["baseurl"], row.get("format", "rpm"),
                             f'{i.get("package_names", 0)} names') + "</li>"
            for i in row["indexes"]
        )
        total = row["built"] + row["needed"]
        cards.append(
            f'<article class="card">'
            f'<h3>{esc(row["target"])} <span class="arch">'
            f'{esc(row["arch"])}</span></h3>'
            f'<p class="counts"><strong>{row["built"]}</strong> built'
            f'<span class="dim"> of {total}</span>'
            f'<span class="need">{row["needed"]} needed</span></p>'
            f'{bar(row["built"], row["needed"])}'
            f'<div class="badges">{"".join(badges)}</div>'
            f'{f"<ul class=idx>{indexes}</ul>" if indexes else ""}'
            f"</article>"
        )

    # A table view is not optional: it is how the same numbers stay readable
    # without colour, and how they can be copied.
    body = "".join(
        f"<tr><td>{esc(r['target'])}</td><td>{esc(r['arch'])}</td>"
        f"<td class=num>{r['built']}</td><td class=num>{r['needed']}</td>"
        f"<td class=num>{r['built'] + r['needed']}</td>"
        f"<td class=num>{delta_text(r['trend'].get('built_delta') or 0)}</td>"
        f"</tr>"
        for r in rows
    )
    table = (
        '<details class="tableview"><summary>Table view</summary>'
        "<table><thead><tr><th>Target</th><th>Arch</th><th>Built</th>"
        "<th>Needed</th><th>Catalog</th><th>Change</th></tr></thead>"
        f"<tbody>{body}</tbody></table></details>"
    )
    return (f'<section id="coverage"><h2>Coverage</h2>'
            f'<div class="grid">{"".join(cards)}</div>{table}</section>')


def render_unmeasured(status: dict) -> str:
    unmeasured = status.get("unmeasured_targets") or {}
    if not unmeasured:
        return ""
    items = "".join(
        f"<li><strong>{esc(name)}</strong> "
        f'<span class="dim">{esc(data.get("format", "?"))} &middot; '
        f'{data.get("catalog_entries", 0)} catalog entries</span><br>'
        f'<span class="reason">{esc(data.get("reason", ""))}</span></li>'
        for name, data in sorted(unmeasured.items())
    )
    return (
        '<section id="unmeasured"><h2>Declared but unmeasured</h2>'
        "<p class=lede>These targets exist in the contract and have catalog "
        "entries, but nothing here can be measured yet. They are listed so "
        "the coverage above is never mistaken for the whole picture.</p>"
        f"<ul class=gaps>{items}</ul></section>"
    )


def render_desktop(status: dict) -> str:
    coverage = status.get("desktop_coverage") or {}
    if not coverage:
        return ""
    blocks = []
    for target, data in sorted(coverage.items()):
        rows = []
        for arch, desktops in sorted((data.get("architectures") or {}).items()):
            for desktop, info in sorted(desktops.items()):
                present, roots = info.get("present", 0), info.get("roots", 0)
                missing = info.get("missing") or []
                state = "good" if present >= roots and roots else "warning"
                rows.append(
                    f"<tr><td>{esc(arch)}</td><td>{esc(desktop)}</td>"
                    f"<td class=num>{present}/{roots}</td>"
                    f"<td>{pill(state, 'complete' if state == 'good' else f'{len(missing)} missing')}"
                    f"</td></tr>"
                )
        blocks.append(
            f"<h3>{esc(target)} <span class=dim>"
            f'{esc(data.get("roots_manifest", ""))}</span></h3>'
            "<table><thead><tr><th>Arch</th><th>Desktop</th>"
            "<th>Roots</th><th>State</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>"
        )
    return (f'<section id="desktops"><h2>Desktop closures</h2>'
            f'{"".join(blocks)}</section>')


def render_config(contract: dict, cells: dict) -> str:
    rows = []
    for name, target in sorted((contract.get("targets") or {}).items()):
        status_name = target.get("status", "unknown")
        state = {"supported": "good"}.get(
            status_name.split()[0] if status_name else "", "muted")
        index = target.get("published_index") or {}
        served = sum(len(v) if isinstance(v, list) else 1
                     for v in index.values())
        rows.append(
            f"<tr><td><strong>{esc(name)}</strong></td>"
            f"<td>{pill(state, status_name)}</td>"
            f"<td>{esc(target.get('format', ''))}</td>"
            f"<td>{esc(target.get('repository', ''))}</td>"
            f"<td>{esc(', '.join(target.get('architectures') or []))}</td>"
            f"<td>{esc(target.get('buildroot', ''))}</td>"
            f'<td class=num>{served or "&mdash;"}</td></tr>'
        )
    targets_table = (
        "<table><thead><tr><th>Target</th><th>Status</th><th>Format</th>"
        "<th>Repository</th><th>Architectures</th><th>Buildroot</th>"
        "<th>Indexes</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )

    cell_rows = []
    for cell in sorted(cells.get("native_builds") or [],
                       key=lambda c: (c.get("family", ""), c.get("id", ""))):
        enabled = cell.get("enabled", True)
        cell_rows.append(
            f"<tr><td><code>{esc(cell.get('id', ''))}</code></td>"
            f"<td>{esc(cell.get('family', ''))}</td>"
            f"<td>{esc(cell.get('track', ''))}</td>"
            f"<td>{esc(cell.get('target', ''))}</td>"
            f"<td>{esc(cell.get('architecture', ''))}</td>"
            f"<td>{pill('good' if enabled else 'muted', 'enabled' if enabled else 'disabled')}</td>"
            f"</tr>"
        )
    cells_table = (
        "<table><thead><tr><th>Cell</th><th>Family</th><th>Track</th>"
        "<th>Target</th><th>Arch</th><th>State</th></tr></thead>"
        f"<tbody>{''.join(cell_rows)}</tbody></table>"
    )
    return (
        '<section id="config"><h2>Configuration</h2>'
        "<p class=lede>Read straight from "
        "<code>manifests/package-factory.yaml</code> and "
        "<code>manifests/package-builds.yaml</code>. If this disagrees with "
        "the coverage above, the contract and the measurement disagree.</p>"
        f"<h3>Targets</h3>{targets_table}"
        f"<h3>Native build cells</h3>{cells_table}</section>"
    )


def render(status: dict, contract: dict, cells: dict,
           now: dt.datetime, contents: dict | None = None) -> str:
    rows = coverage_rows(status, contract)
    # Only offered when the snapshot is actually there to link to: a link to a
    # page that was not rendered is worse than no link.
    browse = ""
    if contents is not None:
        totals = contents.get("totals", {})
        # The link text is a phrase that stands on its own. It used to run
        # "Browse the N package names" straight into "repo.tunaos.org is
        # serving right now", which read as one broken sentence.
        browse = (f'<p class="lede">A different question: what is actually IN '
                  f"the repository, as opposed to how much of the plan is "
                  f'built. <a href="packages.html">Browse the '
                  f'{thousands(totals.get("names", 0))} package names '
                  f"repo.tunaos.org serves</a>.</p>")
    return (
        "<!doctype html>"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>TunaOS Package Factory</title>"
        '<meta name="description" content="What the TunaOS package factory '
        'has built, for which targets, and what it is still missing.">'
        f"{style()}</head><body><div class=wrap>"
        "<h1>TunaOS Package Factory</h1>"
        '<p class="sub">What the factory has built, for which targets, and '
        "what it is still missing &mdash; rendered from the factory's own "
        "measurements, not from a hand-written summary.</p>"
        f"{browse}"
        f"{render_hero(status, contract, rows, now)}"
        f"{render_coverage(rows)}"
        f"{render_unmeasured(status)}"
        f"{render_desktop(status)}"
        f"{render_config(contract, cells)}"
        "<footer>Generated by <code>scripts/render-factory-site.py</code> "
        "from <code>docs/factory-status.json</code>, "
        "<code>manifests/package-factory.yaml</code> and "
        "<code>manifests/package-builds.yaml</code>. "
        "Every figure is a measurement of a live published index; none is "
        "asserted by hand. "
        '<a href="https://github.com/tuna-os/tunaos-packages">Source</a>.'
        "</footer></div></body></html>"
    )
