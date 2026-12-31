# Debian and Ubuntu packaging

The factory builds DEB packages from maintained `debian/` directories.
It publishes and signs repositories for APT under `apt/ubuntu/` and `apt/debian/`.
`manifests/package-factory.yaml` declares these R2 namespaces.

Do not add a PPA to a TunaOS image. Import the source/package metadata here,
record its provenance in `packages/<name>/source.yaml`, and rebuild it in CI.

## Owned Ubuntu Orca source package

`packages/orca/package.yaml` selects the existing Tideforge target for
Ubuntu 26.04 (`resolute`) on both `amd64` and `arm64`.
The factory planner finds owned recipes automatically.
Do not add a separate list of builds or change the default for publication.
This recipe does not publish packages when you add it.

This recipe uses `outputs.deb.native_source`, not the renderer that generates
package files for Debian. It takes the complete source from the primary Ubuntu archive:
the exact signed `.dsc` for `50.3-0ubuntu0.1`, orig tarball and Debian tarball.
SHA-256 hashes lock each file.

`packages/orca/source.yaml` records the hashes and the downstream version,
`50.3-0ubuntu0.1+tuna1`. Assembly checks the descriptor's identity, source
filenames, sizes and SHA-256 values against those archives.
These checks use checksums to establish provenance.
They do not verify the archive signature.

The complete Ubuntu `debian/` directory remains authoritative.
Assembly does not regenerate `control`, `rules`, copyright, install files,
the wrapper, maintainer behavior or the existing `unity-a11y.patch`.
It appends a maintained Tuna patch to quilt's series when the recipe declares
one, and prepends an entry to the downstream changelog.

The renderer rejects an invalid mode for native sources before assembly can
replace package files. Recipes that generate package files keep their existing behavior.

### Assembly and native build

Run these commands from the repository root.
Assembly needs Python 3.12 or newer, PyYAML and an empty output directory.
It also needs network access to the primary archive with the locked checksums,
or access to the existing source cache.
These commands are for the build owner.
**They do not prove that a build or installation has passed.**

```bash
work="$PWD/.factory/orca-native/deb"
mkdir -p "$work"
python3 scripts/tideforge.py render packages/orca/package.yaml \
  --target ubuntu --output "$work/rendered"
python3 scripts/assemble-deb-source-tree.py packages/orca/package.yaml "$work" ubuntu
docker run --rm -v "$work:/work" ubuntu:26.04 bash -lc '
  set -euo pipefail
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y --no-install-recommends build-essential ca-certificates
  cd "$(cat /work/source-dir)"
  apt-get build-dep -y --no-install-recommends "$PWD"
  dpkg-buildpackage -us -uc -S -sa
  dpkg-buildpackage -us -uc -b
'
```

Use the target's native architecture.
Do not use a foreign Python runtime or copy a site-packages tree.
Enable Ubuntu's native `universe` component if the build image does not enable it.
Do not import a PPA or packages from another distribution to satisfy dependencies.

`apt-get build-dep` must read the preserved Ubuntu `debian/control`,
including its versioned AT-SPI requirements.
Do not bypass dependency checks with `-d`.
Build the complete source and binaries with the native
`dpkg-dev`/debhelper/Meson toolchain.

Record the `.dsc`, orig and Debian tarballs, `.changes`, `.buildinfo` and real
`.deb` artifacts in the build receipt.
Include assembly's provenance from `source/original-source/`.
A tree from assembly alone or a list of source files is not a compiled package.

The planner IDs for the existing isolated builds of owned recipes are
`tideforge-orca-ubuntu-amd64` and `tideforge-orca-ubuntu-arm64`.
The build owner uses the normal runner for factory cells and verifies a clean install.
Do not change the publisher's default wave or production repositories for this test.

For `native_source` recipes, the cell runner builds the changed source with
`-S -sa` before it builds binaries with the normal `-b`.
It does not skip native checks.
It keeps the complete changed source and all files that complete that source.
It also keeps `.changes` and `.buildinfo` for both source and binaries.

The upstream and changed sources reside in `artifacts/source/`.
Each source has its own `.dsc` and `.debian.tar.xz`.
Both use the same `.orig.tar.xz` file.
The output does not contain a nested `original-source/` directory.

Both cache producers run `tideforge-action-cache.py verify` after they record
a fresh ActionResult and before they save or publish it.
The verifier rejects duplicate basenames in new and restored artifacts.

Recipes that generate package files still build binaries only.

### Installed package and runtime proof

Install only in a disposable native guest or container with Ubuntu 26.04.
Use its native APT sources to resolve dependencies:

```bash
apt-get update
apt-get install -y ./orca_50.3-0ubuntu0.1+tuna1_all.deb
dpkg-query -W -f='${Package} ${Version} ${Architecture}\n' orca
dpkg-query -S /usr/lib/python3/dist-packages/orca/scripts/apps/tuna-shell-gtk/script.py
```

The package manager must own the installed module.
Do not overlay files, set `PYTHONPATH`, monkeypatch Orca while it runs,
or change user preferences to make the proof pass.
The smoke check for this recipe proves only the version of the package
and who owns the module.
It does not prove spoken feedback.

The maintained patch installs `tuna-shell-gtk/__init__.py` and
`tuna-shell-gtk/script.py` through upstream's `python3.install_sources`.
It does not install a flat `tuna-shell-gtk.py`.
Ubuntu's exact 50.3 package files put existing app scripts under
`usr/lib/python3/dist-packages/orca/scripts/apps/`.
The primary archive's `orca_50.3-0ubuntu0.1_all.deb` contains
`Thunderbird/script.py` at that prefix.
The checks above use this prefix to verify who owns the module.

To qualify speech for passwords, use the actual `tuna-shell-gtk` app on the
native system. Use its identity, its GTK entry for passwords and its stream
of AT-SPI events.
You also need a session accessibility bus, the installed native Orca,
Speech Dispatcher and a path that outputs and captures speech.

Prove counts for committed insert/delete/reinsert events and paste events.
Do not record secret text or raw keys.
Preserve the first failure and any missing identity.
A headless import does not qualify the native runtime path.
An announcement from a synthetic shell does not qualify it either.

Compare how the source from the target handles events for passwords with
the behavior in this maintained patch.
Do this before you bump the version or retire the patch.
Repeat the proof in the native runtime.
A higher version of Ubuntu does not by itself prove that this behavioral gap
has closed.
Retire the owned patch when the native source supplies the correction.
Do not keep a runtime shim or force an unrelated backport.

## Vala backport for Pantheon on Resolute

`packages/vala/package.yaml` rebuilds Debian Vala 0.56.19-1 as
`0.56.19-1+tuna1`, preserving its source packaging. The `valac` and GTK 4
binding smoke checks prove that `InterfaceContrast`,
`gtk_interface_color_scheme` and `class Svg` are available. Settings-daemon
9.1.0 is unpinned on the backport. Wingpanel, the eight indicators,
applications-menu and quick-settings require it too. So does
`io.elementary.settings.mouse-touchpad` and
`io.elementary.settings.datetime` 9.0.0, for `Gtk.Svg`. The patches of the ten
plugins also require `libwingpanel-9-dev (>= 8.0.4+git20261208)`, so a build
cannot use a wingpanel without `Wingpanel.ServerType`.

`io.elementary.panel.bluetooth` keeps packaging `52178a8`, because `0cb9d22`
depends on `io.elementary.bluetooth-daemon (>= 8.0.0)`. This repo ships 1.1.0.

### The gala 9 set

gala 9 renamed its D-Bus interfaces from `org.pantheon.gala` to
`io.elementary.gala`. It also replaced `io.elementary.gala.target` with
`io.elementary.gala.service`. These packages use the names, so always move and
publish them together (tunaos-packages#1450):

| Package | Pin | Packaging | Uses |
|---|---|---|---|
| `gala` | tag 9.0.0 | `6c819dd` | exports the names |
| `io.elementary.wingpanel` | `b8c8d69` | `b6c2c27` | `WingpanelInterface`, `PerformAction` |
| `io.elementary.panel.keyboard` | `6e392db` | `1769268` | `DesktopIntegration` |
| `io.elementary.panel.power` | `a05fcca` | `156e8d8` | `BrightnessManager` |
| `io.elementary.dock` | `a035a72` | `828f9a9` | `DesktopIntegration`, `WindowDragProvider` |
| `io.elementary.portals` | tag 9.0.0 | `8b554d5` | `DesktopIntegration` |
| `io.elementary.session-settings` | tag 9.1.0 | `95b0289` | `io.elementary.gala.service` |

`io.elementary.settings-daemon` 9.1.0, `io.elementary.settings.power` 9.0.0
and `io.elementary.settings.keyboard` 9.1.0 already use the gala 9 names.
No other recipe uses the old names.

- Wingpanel stops at `b8c8d69`. `426ac8d` changes the `libwingpanel-9` soname
  from 8 to 0 under the same package name. To move past it, rebuild every plugin
  in the same change.
- Wingpanel installs a gala plugin, so its patch requires
  `libgala-dev (>= 9.0.0)`.
- Wingpanel, the keyboard and power indicators, dock and session-settings depend
  on `gala (>= 9.0.0)`. So do the Tumbleweed RPMs of portals and
  settings-daemon. The set is published for `ubuntu` and `opensuse-tumbleweed`,
  so their cells resolve the published gala 9.
- Publish the set in one dispatch of `publish-tideforge-debs.yml`, for both
  architectures. The publisher replaces the index once, so the served D-Bus names
  always match:

  ```text
  packages: gala,io.elementary.wingpanel,io.elementary.panel.keyboard,io.elementary.panel.power,io.elementary.dock,io.elementary.portals,io.elementary.session-settings
  distros:  ubuntu
  ```

  For openSUSE Tumbleweed, dispatch `publish-tideforge-rpms.yml` with
  `gala,io.elementary.wingpanel,io.elementary.panel.keyboard,io.elementary.panel.power,io.elementary.dock,io.elementary.settings-daemon,io.elementary.portals,io.elementary.session-settings`.
- If a future gala move breaks these names again, declare `ci.peers` in the
  recipes that need the new gala until it is published (see "Peers: siblings that
  are not published yet").

The DEB buildroot keeps published packages at priority 100 by default; when an
archive candidate misses a versioned `Build-Depends` and the published index
has a matching version, `scripts/apt-version-gap-pins.sh` temporarily raises
only that source package from the published host to priority 600 for the build.

#### pantheon-wayland 9 and the display plug

`pantheon-wayland-1` 9.0.0 ships `libpantheon-wayland.so.9` under the same binary
package name (tunaos-packages#1662). It is published for `ubuntu` and
`ubuntu-rolling`. What links it (`io.elementary.initial-setup`,
`io.elementary.portals`, `pantheon-agent-polkit` and
`io.elementary.settings.display`) takes it from the served index.

trixie has gala 8, and pantheon-wayland 9 depends on gala 9. So
`pantheon-wayland-1-trixie` stays on 1.1.0.

#### The gala 8 set on trixie

trixie builds gala 8 (`packages/gala-trixie`), so the shell and session parts have
their own `-trixie` recipes (tunaos-packages#1645):

| Recipe | Version | What stops a newer release |
|---|---|---|
| `io.elementary.wingpanel-trixie` | 8.0.4 | 9.0.0 uses the gala 9 names |
| `io.elementary.dock-trixie` | 8.2.0 | 8.3.0 needs granite 7.7 |
| `io.elementary.session-settings-trixie` | 9.0.0 | 9.1.0 needs `io.elementary.gala.service` |
| `io.elementary.settings-daemon-trixie` | 8.5.0 | 9.0.0 needs GTK 4.20 |
| `io.elementary.portals-trixie` | 8.1.0 | 8.2.0 needs granite 7.7 |

#### Tumbleweed's own builds

openSUSE Tumbleweed ships its own builds of three of these. On 2026-12-22 we
downloaded the six RPMs listed below, for both architectures, and searched their
payloads (tunaos-packages#1462). Each one contains `org.pantheon.gala` and
`org.pantheon.gala.DesktopIntegration`, which gala 9 does not export. The dock
uses the new `io.elementary.gala` name only for window drags. The Factory specs
carry no patches. We did not test these builds in a session.

| Tumbleweed package | x86_64 | aarch64 | Replaced by |
|---|---|---|---|
| `pantheon-dock` | 8.3.3-1.4 | 8.3.3-1.2 | `io.elementary.dock` |
| `pantheon-settings-daemon` | 8.5.0-1.6 | 8.5.0-1.4 | `io.elementary.settings-daemon` |
| `xdg-desktop-portal-pantheon` | 8.2.0-1.5 | 8.2.0-1.3 | `io.elementary.portals` |

- Our RPMs provide the Tumbleweed name, and obsolete and conflict with the
  Tumbleweed package and its `-lang` package, because they own the same files.
- Install our packages by their own names. Our repository has a lower priority
  than Tumbleweed's, so a request for `pantheon-settings-daemon`, such as the
  one from `io.elementary.greeter`, selects Tumbleweed's build unless ours is
  installed or named in the same transaction.
- When Tumbleweed ships versions that use the gala 9 names, drop the
  `opensuse-tumbleweed` target from these recipes.

## Upstream packaging at a release tag

Some upstream projects keep their own `debian/` directory.
elementary keeps it on a `deb-packaging` branch of each repository.
Pantheon uses this shape on grouper (tunaOS#5433), and on flounder and flounder-sid (tunaos-packages#1645).
Use `outputs.deb.upstream_packaging` to rebuild that packaging:

```yaml
version: "9.0.0"
release: tuna1
source:
  url: https://github.com/elementary/gala/archive/refs/tags/9.0.0.tar.gz
sources:
  - url: https://github.com/elementary/gala/archive/<full commit>.tar.gz
    filename: gala-deb-packaging-<commit>.tar.gz
    destination: .
    strip_components: 1
outputs:
  deb:
    upstream_packaging:
      suite: resolute
      format: "3.0 (native)"
      debian_tree: gala-deb-packaging-<commit>.tar.gz
targets: [ubuntu]
```

A project that tags `debian/` into its releases, such as touchegg, has no
packaging commit. Declare no auxiliary source, and set `debian_tree` to the
`source.filename` of the release archive.

The validator enforces these rules:

- The primary source is the release-tag archive of `version`.
- Unless `debian/` is in the release archive, the only auxiliary source is a packaging commit from the same GitHub repository.
  Pin a full commit, not a branch name.
- Pick the newest packaging commit whose changelog names the release.
  A newer commit can depend on source changes after the tag.
- `release` is `tunaN`. The Debian version is `<version>+tunaN` for a native tree.
  It is `<version>-0tunaN` for a quilt tree.
- The accepted deb targets are `ubuntu` (`resolute`), `ubuntu-rolling` (`stonking`),
  `trixie` (`trixie`) and `debian` (`sid`). One recipe can list more than one of them.
- `suite` must be the suite of one of the listed targets.
  Each target publishes to its own repository.
  The changelog names the suite of the target being built, not the value of `suite`.
- With no `debian/source/format` file, declare `format: "1.0"`.

### Snapshots when no tag builds

Some elementary tags cannot build on resolute.
Resolute ships mutter 50 (`libmutter-18`).
The greeter 8.1.2 and wingpanel 8.0.4 tags support mutter 49 at most.
Upstream added mutter 50 support on `main` only.
Other tags need packages that resolute removed, such as libchamplain-0.12.
For these, the owner decided to pin an upstream `main` commit (tunaOS#5433).

Add `snapshot` to `upstream_packaging`:

```yaml
version: "8.0.4+git20261128.3011d7d"
source:
  url: https://github.com/elementary/wingpanel/archive/<full main commit>.tar.gz
outputs:
  deb:
    upstream_packaging:
      snapshot: {base: "8.0.4", commit: <full main commit>, date: "20261128"}
```

- `version` is `<base>+git<date>.<first 7 characters of the commit>`.
  A later tag, such as 8.0.5, sorts above it.
- `base` is the last tag. The packaging changelog must name it.
- Sometimes the packaging already names a release that upstream did not tag yet.
  Then set `unreleased: true` and use `<base>~git<date>.<commit>`.
  The tilde makes that release sort above the snapshot when upstream tags it.
- Pin the packaging branch head, because it tracks `main`.
  A tag build uses the release commit of the packaging instead.
  Hold the packaging back when its head requires a newer companion package than
  this repo ships. For example, `io.elementary.panel.bluetooth` stays at
  `52178a8` because the next packaging commit depends on
  `io.elementary.bluetooth-daemon (>= 8.0.0)`.
- When upstream releases a tag that builds, change the recipe back to the tag.

Use upstream's packages as they are.
Do not replace the Pantheon greeter with another greeter.

Assembly stops if the release archive already contains `debian/`.
It also stops if `debian/control` names another source, or if the source format differs.
The expected source name is the recipe name.
A second recipe for one upstream source sets `upstream_packaging.source` instead.
For example, `gala-trixie` sets `source: gala`.
It also stops if the first entry in the changelog names another release.

Assembly then makes only these changes to the upstream `debian/` tree:

- It adds one changelog entry.
- It applies the patches of the recipe, if the recipe has them (see below).
- It writes `TunaOS Package Factory <packages@tunaos.org>` as `Maintainer` in `debian/control`.
  The upstream maintainer moves to `XSBC-Original-Maintainer`.
  Assembly stops if `debian/control` does not name exactly one `Maintainer`.

A quilt build uses the release-tag archive as its orig tarball.
The cell builds the source package and then the binaries.
It keeps both archives under `original-source/` as evidence.

### Patches for upstream packaging

Sometimes the upstream `debian/` tree is not correct for the target.
For example, `gala.postinst` runs `gsettings`, but the upstream `Depends` field does not name `libglib2.0-bin`.
A minimal install then fails with `gsettings: not found`.
To correct it, add `patches` to `upstream_packaging`:

```yaml
outputs:
  deb:
    upstream_packaging:
      suite: resolute
      format: "3.0 (native)"
      debian_tree: gala-deb-packaging-<commit>.tar.gz
      patches:
        - path: packages/gala/patches/0001-depend-on-libglib2.0-bin-for-postinst.patch
          sha256: <SHA-256 of the patch file>
```

The validator and assembly enforce these rules:

- Each entry has only `path` and `sha256`.
- The patch is a `.patch` file in `packages/<name>/patches/`.
- The SHA-256 value must agree with the file.
- The patch can change only files in `debian/`. Do not patch the upstream source.
- The patch must apply with `patch -p1` from the root of the extracted source.

A patch of the upstream source cannot go in `patches`, and a `3.0 (native)` tree has no quilt.
`io.elementary.greeter` shows how to carry one anyway:
the `debian/` patch adds the source patch as `debian/tuna-patches/*.patch`
and makes `debian/rules` apply it before configure, once per tree
(`tests/test_greeter_user_card_guard.py`).

A recipe can only use build dependencies from the target archive or a published index.
Verify installs the package from its own build and the published index only.
So publish the packages that other recipes build against or depend on first.
If that order would break what the index serves, use peers.

### Peers: siblings that are not published yet

Some recipes must move together, so none of them can be published first.
For these, name the sibling in the recipe that needs it:

```yaml
ci: {peers: [gala]}
```

A list applies to every target of the recipe.
When only one target needs the peer, use a mapping from target to list:

```yaml
ci:
  peers:
    trixie: [gala-trixie]
```

The cell builds each peer from its recipe in this repository.
The peer then outranks the archive and the published index, in the build and in verify.
The PR gate, the push to `main` and the publishers use the same scripts, so they all do this.

- Peers are for DEB targets and openSUSE Tumbleweed. The validator rejects other targets.
- A peer must enable the same target.
- A peer may have peers of its own only if the recipe lists all of them before it,
  for example `trixie: [gala-trixie, pantheon-wayland-1-trixie]`.
  The earlier peer is then built twice: once on its own, and once for the later peer.
- The peer's recipe is part of the action key of the cell.
- The cell keeps the peer in `artifacts/peers/`. Publishers do not ship it from there:
  add the peer to the wave as a package of its own.
- The action cache restores the peer to the same directory. The SBOM and the
  reproducibility check of the cell leave it out.
- Each cell builds the peer again, so remove the key after the wave is published.
