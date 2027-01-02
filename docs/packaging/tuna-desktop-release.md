# Pointing tuna-desktop at a release tag

`packages/tuna-desktop/package.yaml` builds one tag of
[tuna-os/tuna-desktop](https://github.com/tuna-os/tuna-desktop). Six fields
move together for each tag: `version`, `release`, `source`, the vendored crate
asset, `build.environment.TUNA_VERSION` and the verify smoke's `want=`.
`scripts/prepare-tuna-desktop-release.py` sets all six, and
`tests/test_prepare_tuna_desktop_release.py` fails when they name different
tags.

## Version forms

Each format shows tag `vX.Y.Z-pre.N` (for example `v1.0.0-beta.1`) as follows:

| Where | Value | Why |
| --- | --- | --- |
| `TUNA_VERSION` | `v1.0.0-beta.1` | The tag. Every binary's `--version` prints it without the `v`. |
| verify `want=` | `1.0.0-beta.1` | What the smoke expects from `--version`. |
| recipe `version`, RPM `Version:` | `1.0.0~beta.1` | RPM sorts `~` before the release (`1.0.0~beta.1 < 1.0.0`). RPM forbids `-` in `Version:`. |
| Debian upstream version | `1.0.0~beta.1` (package `1.0.0~beta.1-1`) | dpkg sorts `~` first in the same way. |
| pacman `pkgver` | `1.0.0beta.1` | pkgver forbids `~` and `-`. libalpm already sorts a trailing alphabetic segment older (`1.0.0beta.1 < 1.0.0`). Upstream's `packaging/arch/PKGBUILD` uses the same value. |

Tideforge renders the pacman value with `tideforge.pacman_version()`.
`validate` only accepts versions that are valid in all three formats. A `~`
must be followed by a letter, because `1.0~1` would become `1.01` for
pacman, which sorts after `1.0`.

## Filling a new tag

Run this after the tag is pushed upstream, from a clean checkout of this repo
with `cargo`, `gh` (authenticated, allowed to create releases) and network
access:

```sh
python3 scripts/prepare-tuna-desktop-release.py v1.0.0-beta.1 --publish
python3 -m pytest -q tests/test_prepare_tuna_desktop_release.py tests/test_tideforge.py
python3 scripts/tideforge.py validate packages/tuna-desktop/package.yaml
```

If your `gh` login cannot create releases, dispatch the
`tuna-desktop-vendor-release` workflow on `main` with the tag as input. It
creates the vendor release and discards its recipe edits. Then run the script
without `--publish` to fill the recipe; it checks the published asset.

The script:

1. Downloads `archive/refs/tags/<tag>.tar.gz` and records its sha256. It checks that the top-level directory is `tuna-desktop-<tag without v>`.
2. Runs `cargo vendor --locked --versioned-dirs` in the extracted tag. It packs `vendor/` as a deterministic tar: `--sort=name --format=gnu --owner=0 --group=0 --numeric-owner`, normalized modes, the tag commit's time as `--mtime`, and `gzip -n -9`. It packs twice and stops if the two hashes differ.
3. Extracts the tag archive again into a fresh directory, unpacks the vendor tar there, and writes the recipe's own `cargo_config` to `.cargo/config.toml`. Then it runs `cargo metadata --locked --offline` with an empty `CARGO_HOME`, so that nothing `cargo vendor` fetched can stand in for a missing replacement.
4. Finds release `tuna-desktop-vendor-<tag>` in `tuna-os/tunaos-packages` through `gh api` REST requests on `github.com`. It does not use `gh release` or GraphQL. Only HTTP 404 means that the release is absent. Authentication, rate-limit, server or transport errors stop the script before it edits the recipe.

   With `--publish`, it creates a missing release, not a draft, prerelease or latest release. It uploads the exact gzip bytes with the fixed asset name. The API supplies the URL on `uploads.github.com`. The script does not overwrite assets or retry uploads.

   It then downloads the asset from its public URL. The SHA-256 must equal the local build's hash. Without `--publish`, a missing release stops the script before it edits the recipe. Creation, upload or hash errors also stop it before it edits the recipe.
5. Rewrites only the six fields and deletes the `# PLACEHOLDER:` comments. Each edit must match exactly once. Then it validates the result with Tideforge and the tag-consistency check before it writes the file.

### Runa

A tag with a `runa/` workspace (beta.5 and later) also gets release
`tuna-desktop-runa-vendor-<tag>` with `tuna-desktop-runa-vendor.tar.gz`.
`runa/setup` fetches Rune and rune-adwaita over the network, so the script
runs it here, without the release token. The asset holds the patched
`runa/.deps/` checkouts and `runa/vendor/`, without Git data. Unpack it in the
tag's tree and put the script's `RUNA_CARGO_CONFIG` in
`runa/.cargo/config.toml` to build offline; do not run `runa/setup` again.

Runa needs Rust 1.99 (`runa/Cargo.toml` `rust-version`), so the recipe builds
it only on the targets whose builder image installs a toolchain that meets that
floor. The asset is a `sources:` entry and the `runa/` build, install,
`files.targets`, `verify.targets` and `verify.artifact` entries are scoped to
those targets (`build.targets`, `install.targets`; see #1699). The build runs
`cargo build --release --locked --offline --target-dir ../target/runa` inside
`runa/` (cargo reads `.cargo/config.toml` from the current directory, not the
manifest's) and installs `runa-tuna` and `tuna-settings` in
`/usr/bin`. The build sets `CARGO_PROFILE_RELEASE_LTO=off`,
`CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16` and `CARGO_BUILD_JOBS=2`: Runa's
fat-LTO release profile got rustc SIGKILLed (`signal: 9, SIGKILL`, run
53210553278) on the arch, fedora, rawhide and Hummingbird builders. The script keeps the asset's URL and hash in step with the tag.
The Hummingbird spec (`src/hummingbird/tuna-desktop`) takes the same asset as
`Source2`; bump its URL tag and its `sources` SHA512 with the recipe.

The Toolchain column is the newest `rust` (or `rustc`) that the target's
builder image resolves, read on 2027-01-01 from the package index of the
repositories that image enables (`probe_image` in `manifests/package-factory.yaml`;
x86_64 and aarch64 carry the same versions). It is not the recipe's own
`rust >= 1.93` floor, which is what the GTK shell needs.

| Target | Runa | Toolchain |
| --- | --- | --- |
| `arch` | built (`rust>=1.99`) | 1.101.0 |
| `rawhide` | built (`rust >= 1.99`) | 1.100.1 |
| `fedora` (45) | built (`rust >= 1.99`) | 1.100.1 from `updates` (the release repository alone has 1.98.1) |
| `eln` | built (`rust >= 1.99`) | 1.100.1 |
| `el10` | built (`rust >= 1.99`) | 1.100.0 (CentOS Stream 10 AppStream) |
| `debian` (sid) | built (`rustc (>= 1.99)`) | 1.99.1 |
| `opensuse-tumbleweed` | built (`rust >= 1.99`) | 1.100.1 |
| `gentoo` | built (`RUST_MIN_VER="1.99"`) | 1.99.1 (stable amd64 `dev-lang/rust-bin`); the ebuild states one floor, `build.rust_version`, which is Runa's |
| Hummingbird spec | built (`rust >= 1.99`) | 1.101.0 and 1.100.1 in public-hummingbird, 1.100.1 in Fedora 44 updates |
| `ubuntu` (resolute) | not built | `rustc` 1.93.1; `rustc-1.97` 1.97.1 in `-updates` |
| `ubuntu-rolling` (stonking) | not built | 1.97.1 |
| `noble` | not built | `rustc-1.97` 1.97.1 (its `rustc` is 1.75) |
| `trixie` | not built | `rustc-web` 1.96.0; 1.99.1 is only in `trixie-backports`, which the builder does not enable |
| wolfi (`wolfi/recipes/tuna-desktop.yaml`) | built (`rust-1.99`) | the Wolfi index has `rust-1.99` to `rust-1.101`; it has no `v4l-utils`, so that runtime dependency is left out |

A target that is not built keeps the GTK shell only, and the compositor falls
back to `tuna-shell-gtk`. A target moves to the built rows by adding
`rust >= 1.99` to its build list and to each of the Runa entries above.
The runtime lists of the Runa targets add the Vulkan loader, Mesa's Vulkan
drivers (the software one is lavapipe) and `v4l-utils`, as upstream's PKGBUILD
does; on `el10` and `eln`, `v4l-utils` is in CRB. Gentoo lists the loader and
`media-libs/libv4l` only (`v4l2-ctl` comes from `media-libs/libv4l`, USE `utils`, on by default; Gentoo has no `media-tv/v4l-utils`): `media-libs/mesa[vulkan]` needs a USE change the builder's
profile does not make, so Mesa's Vulkan drivers follow the user's USE flags.

The other beta.5 programs and data files of the PKGBUILD ship with Runa on the
same targets, the Hummingbird spec and the Wolfi recipe: the Extensions window and its ports (with their manifests,
schemas, icons and screenshots), `tuna-identityd`, `tuna-mcp` with the agent
skill, dictation (`tuna-dictation-engine`, its IBus component and schema and the
two pinned tinyasr model files in `sources`), `tuna-crash-agent`,
`tuna-portal-accounts`, `tuna-clouddrive`, `tuna-assisted`, `tuna-assist-app` and
`tuna-read-aloud`, with their user units, D-Bus activation files, desktop
entries and Nautilus extensions, and Settings' desktop file, polkit policy and
camera autostart. They need Rust 1.96 (the locked `matrix-sdk-crypto`,
`p2panda-core` and `vodozemac`) and GStreamer's development files (on Gentoo,
`media-libs/gstreamer` and `media-libs/gst-plugins-base` at build time, and
those two plus `media-libs/gst-plugins-good` at run time, since
`tuna-assisted` and `tuna-assist-app` link GStreamer), so the
targets whose toolchain is below the Runa floor (`ubuntu`, `ubuntu-rolling`,
`noble`, `trixie`) do not ship them yet.

Use `--keep DIR` to keep the downloads and the vendor tar for inspection. Run
the script again with the same tag to check an existing release: it rebuilds
the asset and compares it with the published one.

Commit the recipe change. Then let the factory build the `tideforge-tuna-desktop-*`
cells: `arch-x86_64`, `fedora`, `rawhide`, `eln`, `el10` and `opensuse-tumbleweed`
on `x86_64` and `aarch64`, `ubuntu` (resolute), `ubuntu-rolling` (the interim
release of Ubuntu), `debian` (sid) and `trixie` on `amd64` and `arm64`,
and `gentoo-amd64`.
Each smoke runs every binary and checks `--version` against `want=`.

## Colour runtime dependency contract

Every target needs the **colord daemon**, not only its client
library, and **GNOME Color Manager** for Settings' `gcm-viewer` profile view.
The ColourManager uses colord's system D-Bus service;
neither that service nor a session helper is discoverable through ELF
dependency checks. These are hard runtime dependencies, including on
minimal images that omit recommended packages.

Native package identities are `colord` and `gnome-color-manager` on Arch,
Fedora/Rawhide/ELN/EL10, Debian sid/trixie, Ubuntu resolute and 26.10, and Tumbleweed.
Gentoo uses `x11-misc/colord` and `gnome-extra/gnome-color-manager`.
The source-backed package metadata is available from:

- [Arch Extra](https://archlinux.org/packages/extra/x86_64/gnome-color-manager/)
  (also declares the `colord` daemon dependency).
- [Fedora dist-git](https://src.fedoraproject.org/rpms/gnome-color-manager/raw/rawhide/f/gnome-color-manager.spec)
  and this factory's `manifests/catalog.yaml` runtime entries for both packages.
- [Package metadata from EL10 AppStream](https://rpmfind.net/linux/rpm2html/search.php?query=gnome-color-manager&system=almalinux&arch=)
  and [colord](https://www.rpmfind.net/linux/RPM/almalinux/10.2/appstream/s390x/colord-1.4.7-6.el10.s390x.html).
- [Debian trixie](https://packages.debian.org/trixie/gnome-color-manager)
  (also links sid and identifies `colord` as the system daemon).
- [Ubuntu resolute](https://packages.ubuntu.com/resolute/gnome-color-manager).
- [openSUSE package metadata](https://software.opensuse.org/package/gnome-color-manager).
- Gentoo's upstream metadata for
  [colord](https://raw.githubusercontent.com/gentoo/gentoo/master/x11-misc/colord/metadata.xml)
  and [GNOME Color Manager](https://raw.githubusercontent.com/gentoo/gentoo/master/gnome-extra/gnome-color-manager/metadata.xml).

`tests/test_tideforge.py::test_tuna_desktop_native_runtime_includes_colour_services`
checks actual rendered `Requires`, `Depends`, pacman `depends`, and Gentoo
`RDEPEND` for every declared target. Dependency-only corrections do not change
the six release fields above; qualification and publication remain separate.

GNOME 51 calibration does not launch `gcm-calibrate`. Its
[`panels/color/cc-color-calibrate.c`](https://github.com/GNOME/gnome-control-center/blob/51.0/panels/color/cc-color-calibrate.c)
calls `org.gnome.Mutter.ColorManager.CalibrateMonitor` and the returned
session's gamma-LUT methods, then starts colord's session-bus ColorHelper.
The candidate compositor provides the former in `color_manager.rs`;
`runtime/color.rs` applies and reports its calibration state.
The [`colord` package on Debian](https://packages.debian.org/trixie/amd64/colord/filelist)
provides `/usr/libexec/colord-session`,
`/usr/share/dbus-1/services/org.freedesktop.ColorHelper.service` and
`/usr/lib/systemd/user/colord-session.service`, alongside the system daemon.
The [manager payload](https://packages.debian.org/trixie/amd64/gnome-color-manager/filelist)
contains `gcm-import`, `gcm-inspect`, `gcm-picker` and `gcm-viewer`, not
`gcm-calibrate`; that absent executable is not this GNOME 51 workflow's
dependency.
GNOME 51's
[`panels/color/cc-color-panel.c`](https://github.com/GNOME/gnome-control-center/blob/51.0/panels/color/cc-color-panel.c)
function `gcm_prefs_profile_view` spawns `gcm-viewer --profile <id>
--parent-window <handle>` through `G_SPAWN_SEARCH_PATH`; toolbar refresh gates
the View button on `g_find_program_in_path ("gcm-viewer")`. This is the
manager package's concrete consumer. For profile import, Settings calls
`cd_client_import_profile_sync`, not `gcm-import`.


## RPM targets

The `fedora`, `rawhide`, `eln`, `el10` and `opensuse-tumbleweed` build lists use
`pkgconfig()` names, which resolve the same way on all five (zypper installs
by capability as dnf does). Fedora 44, Rawhide, ELN and Tumbleweed supply all
dependencies. `rawhide` is its own target (buildroot `fedora:rawhide`, served
at `rpm/rawhide/{arch}`) because `fedora` builds in a Fedora 44 root, whose
packages cannot qualify for bonito-rawhide.

On `el10`, the factory supplies `gtk4-layer-shell-devel` from
`packages/gtk4-layer-shell`. The build gets it from the published index of the
target, so `publish-tideforge-rpms.yml` must publish that package for `el10`
before the `tuna-desktop` `el10` cells can build. Tumbleweed's runtime
`Requires` use its shared-library package names (`libgtk-4-1`,
`libgtk4-layer-shell0`, `Mesa-libEGL1`, ...). Publish each target with
`publish-tideforge-rpms.yml`, `packages: tuna-desktop`, `target: <target>`.

## Deb targets

The `ubuntu` and `debian` lists use the same Debian package names: resolute
and sid ship every build dependency, including `libgtk4-layer-shell-dev` and a
`rustc` of at least 1.93. The runtime `Depends` repeat upstream's own `.deb`
(`scripts/tuna-release` in tuna-desktop) next to `${shlibs:Depends}`. Publish with
`publish-tideforge-debs.yml`, `packages: tuna-desktop`.

`trixie` (Debian 13) ships gtk4-layer-shell 1.0.4, below the 1.2 floor.
The factory does not replace that system library, because every consumer on
the image would then get the new one. Instead, the `trixie` build compiles a
private gtk4-layer-shell 1.3.0 (the `sources` entry with `targets: [trixie]`).
The library goes in `/usr/lib/<multiarch>/tuna-desktop/`, and `patchelf` sets
a RUNPATH on the binaries that link it. The toolchain is trixie's
`rustc-web` 1.96, not its `rustc` 1.85. Publish with `distros: debian-trixie`.

`ubuntu-rolling` is the Ubuntu interim release that TunaOS stingray uses.
Stingray follows `ubuntu:rolling`. Today that release is 26.10
(`suites: [stonking]`, image `ubuntu:26.10`). The target uses the `ubuntu`
lists without change. 26.10 has every build dependency, which includes rustc
1.97 and gtk4-layer-shell 1.3.0.

The name of the target is the track, not the release. Thus its repo
`tideforge/ubuntu-rolling` and the TunaOS rollout
record stay the same across interim releases. When the stingray base moves to
the next release, change `suites` and `probe_image` of the target together.
Also increase the `release` of this recipe. The flat repo keeps its pool, thus
a new build must not use a version that the repo already serves. Publish with
`distros: ubuntu-rolling`.

`noble` is Ubuntu 24.04, the base of gurnard, and has no gtk4-layer-shell.
Thus `packages/gtk4-layer-shell` publishes `libgtk4-layer-shell0`/`-dev`
1.3.0 to the `ubuntu-noble` repository, and tuna-desktop links that system
library. The `rustc` of noble is 1.75. The build uses the versioned
`rustc-1.97`/`cargo-1.97` of Ubuntu: a build step puts
`/usr/lib/rust-1.97/bin` first on `PATH`. Publish with
`distros: ubuntu-noble`. The tuna-desktop build gets
`libgtk4-layer-shell-dev` only from the served `ubuntu-noble` index.

## Gentoo target

`gentoo` renders the recipe into `gui-wm/tuna-desktop/tuna-desktop-<PV>.ebuild`
in the `tunaos` overlay (`1.0.0~beta.1` becomes PV `1.0.0_beta1`; see ADR
0002). The ebuild inherits `cargo.eclass` with `RUST_MIN_VER` from
`build.rust_version` (1.99, Runa's floor), fetches the same tag archive and
vendor asset plus the Runa vendor asset and the dictation models, and runs
the recipe's build and install commands. Every dependency is stable on amd64
in `::gentoo`; the build takes them from Gentoo's binhost, and builds only
gtk4-layer-shell from source. A version bump needs no Gentoo-specific edit
beyond `build.rust_version` when the floor moves. Publish with
`publish-tideforge-gentoo.yml`, `packages: tuna-desktop`. A consumer adds the
binhost to `binrepos.conf` with `verify-signature = true` and lsigns
`public.gpg` in `/etc/portage/gnupg`:

```ini
# /etc/portage/binrepos.conf/tunaos.conf
[tunaos]
priority = 10
sync-uri = https://repo.tunaos.org/gentoo/binpkgs/amd64
verify-signature = true

# /etc/portage/repos.conf/tunaos.conf (only to rebuild from source)
[tunaos]
location = /var/db/repos/tunaos
sync-type = zipfile
sync-uri = https://repo.tunaos.org/gentoo/overlay/tunaos-overlay.zip
```

The served index contains `CPV: gui-wm/tuna-desktop-1.0.0_beta1` and
`PATH: gui-wm/tuna-desktop/tuna-desktop-1.0.0_beta1-1.gpkg.tar`.
Guppy's desktop stage uses `default/linux/amd64/23.0/desktop/systemd`,
`--binpkg-respect-use=y`, `*/* -abi_x86_32`, and an elogind mask. The
earlier `--binpkg-respect-use=n` setting applies to its base bootstrap,
not its desktop install. Keep the desktop policy: otherwise Gentoo's binhost
can select incompatible elogind/multilib dependency builds. This package's
only IUSE is cargo.eclass's `debug`, disabled in both profiles.

The edge blocks requests with `User-Agent: Python-urllib/*`.
For binary downloads, Portage supplies its own HTTP identification.
For overlay sync, Portage's `zipfile` module uses the generic agent.
The verifier supplies `User-Agent: TunaOS-Package-Verifier/1.0` to `emaint`.
Source-overlay consumers must also set an agent for HTTP requests.
The binhost does not need the overlay.

## Hummingbird

Tideforge does not build tuna-desktop for Hummingbird. Its `hummingbird`
target stays `scaffold`, and its publisher cannot write the build-chain prefix
safely (#832). The Hummingbird build chain builds it from the reviewed spec
`src/hummingbird/tuna-desktop/tuna-desktop.spec`. The root is the Fedora 44 +
public-hummingbird + utah-packages root, which also builds gtk4-layer-shell,
libseat and libinput. The `tuna` entry in `manifests/hummingbird-desktops.yaml`
declares the roots. Fedora does not ship tuna-desktop, so the generated
`build-order-hummingbird-desktops.yml` builds it in `local-00`, the last tier.

The script does not edit the spec. For each new tag, do these steps:

1. Set `upstream_version` to the tag without the `v`.
2. Set `Version:` to the `~` form and reset `Release:` to 1.
3. Add a `%changelog` entry.
4. Replace the two lines of `sources` with the SHA-512 values of the tag archive and of the vendor asset (`sha512sum`).
5. Make the `.cargo/config.toml` block in `%prep` replace the same sources as the recipe's `build.cargo_config`. For beta.5, that adds the block for the `jxl-oxide` git source.

When the spec and the recipe have different versions,
`tests/test_hummingbird_recipe_sync.py` fails. To publish, run
`publish-build-chain-rpms.yml` with
`cells: hummingbird-x86_64,hummingbird-aarch64` and `tiers: local-00`.
The packages go to `hummingbird/20251124-{x86_64,aarch64}`.
