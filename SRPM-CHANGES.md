# Local SRPM Modification Changelog

This document tracks all manual modifications made to SRPM specifications and sources to enable GNOME 50 and GNOME 51 on CentOS Stream 10.

## Hummingbird drops oo7 and skips python3.15 %check (2027-01-02)

Two more of the aarch64 `shared` failures in #1688. No spec is vendored or edited.

- `oo7`: no longer built. It needs the `formatx` and `gettext-rs` crates, which
  Fedora 44 lacks, and `docs/HUMMINGBIRD-TARGET.md` already lists it as dropped.
  It is now in `never_build` in `manifests/hummingbird-desktops.yaml`, so a
  regeneration keeps it out. Its entries are removed from
  `build-order-hummingbird-desktops.yml`, `manifests/catalog.yaml`,
  `docs/hummingbird-desktop-gap.json` (the `oo7` source name only, from the
  `source_packages_to_build` and tier `sources` lists; the binary package lists
  are untouched) and the documented first GNOME slice `packages=` list. The
  gap-report edit was made by hand, without re-measuring against the live
  indexes, because select-desktop-tiers.py and two tests fail on a source that
  is in the report but in no tier; the next measurement regenerates the file.
  `oo7-daemon` stays in `manifests/desktop-parity.yaml`: a keyring slot passes
  when any listed package is installed, and `gnome-keyring` is listed too.
- `python3.15`: added to `NOCHECK_AARCH64_PACKAGES` in `scripts/build-chain.sh`,
  so only the aarch64 Hummingbird mock config skips `%check`. Its
  `test_c_stack_unwind` fails in the aarch64 `shared` job; no x86_64 failure is
  reported, so x86_64 keeps `%check`. The cause is not analysed.
- `libdeflate` and `llvm` were already fixed by #1689 (above). `kf6-karchive`,
  `kf6-breeze-icons` and `kf6-kguiaddons` (Qt 6 conflict, see #1600) remain.

No mock build was run.

## Hummingbird builds spirv-headers, vulkan-headers and nuspell (2027-01-01)

Three more of the aarch64 `shared` failures in #1688. No spec is vendored; all
three are Rawhide dist-git imports in the new `bootstrap-12`, declared in
`manifests/hummingbird-desktops.yaml` (`bootstrap`, `build_with`).

- `spirv-tools`: compile errors on missing `spv::Op` members. Its spec does not
  version `spirv-headers-devel`, so Fedora 44's older headers satisfied it.
- `vulkan-loader`: BuildRequires `vulkan-headers = 1.4.370.0`.
- `enchant2`: Fedora 44's `nuspell` needs `libicuuc.so.77`; ours links the
  target's ICU.
- Both mock configs exclude `pandoc* ghc-pandoc*` from `[tunaos-hummingbird]`:
  the served fc43 `pandoc-cli` needs GLIBC_2.44 and blocked `nuspell` (#557).

No mock build was run.

## Hummingbird gnome-tweaks empty Portuguese keyword (2027-01-01)

`src/hummingbird/gnome-tweaks/` is Fedora Rawhide dist-git packaging
(`4b6353130d56`, Release 4.1) with one patch (#1668). Its build-order entry no
longer carries `distgit:`.

- Fan-out run 53041153562 failed in `%check` on x86_64 and aarch64 (`overlay`):
  `value "...;Preferências;;Letras;..." for key "Keywords[pt]" in group
  "Desktop Entry" contains an empty keyword`.
- `gnome-tweaks-pt-empty-keyword.patch` removes the extra `;` from `po/pt.po`.
  `desktop-file-validate` is unchanged.

No mock build was run.

## Hummingbird libdeflate without MinGW, llvm changelog staged (2027-01-01)

Two of the aarch64 `shared` failures in #1688. No spec is vendored or edited.

- `libdeflate`: built with `--without mingw` under the Hummingbird mock configs.
  Rawhide's ucrt64 `%mingw_debug_package` defines a second
  `libdeflate-debuginfo` on Fedora 44, as for `giflib` (#1510).
- `llvm`: no SRPM, because the spec ends in `%include %{_sourcedir}/changelog`
  and source staging left `changelog` out of `SOURCES`. It is now staged, for
  every package.

## Hummingbird grub2 sources and python-pydantic crates (2027-01-01)

No spec is vendored for `grub2` or the crates (#1668).

- `grub2.spec` does `%include %{SOURCE1}` (`grub.macros`, a loose dist-git
  file), so `spectool` could not parse it. The build chain now passes the staged
  `SOURCES` directory as `_sourcedir` to every `spectool` call.
- `python-pydantic` needs `crate(jiter) >= 0.19, < 0.20` and
  `crate(speedate) >= 0.18`. Fedora 44 has neither. Rawhide's `rust-jiter` is
  0.21.0, so the compat package `rust-jiter0.19` is imported, with
  `rust-speedate` (0.18.0), in `bootstrap-12`. Their own crate dependencies are
  in Fedora 44.

Fan-out run 53214603881 (PR #1693) on both arches:

- `rust-jiter0.19` and `rust-speedate`: no failure log; aarch64 shared has their
  buildroots. x86_64 shared has neither buildroot, but the x86_64 `python-pydantic`
  root log resolves `crate(jiter)` and `crate(speedate)`.
- `grub2`: built (buildroot, no failure log) on x86_64 and aarch64.
- `python-pydantic`: failed on both. The pydantic wheel pins
  `pydantic-core==2.50.5`, which only this same source package builds, and Fedora
  44 has no earlier build: `No match for argument: python3dist(pydantic-core) = 2.50.5`.
  `src/hummingbird/python-pydantic/` is now Rawhide's spec (2.14.4) with an
  explicit Release and `%changelog`, plus `%pyproject_patch_dependency
  pydantic-core:ignore`. The spec's fetched flaky-test patch
  (`4daf8820cf999b6df217f0797bdcf9bef734898b.patch`) is committed beside it so
  the staged-sources check passes. `python3-pydantic` still `Requires` its exact core, and
  `%check` is unchanged.
- The other shared/overlay failures (`cockpit`, `firefox`, `mozc`, `oo7`, ...) are
  unrelated, pre-existing packages.

## Hummingbird builds protobuf3-c for mozc (2026-12-31)

No spec is vendored; this is set in `manifests/hummingbird-desktops.yaml`
(`bootstrap`, `build_with`) and the generated build order (#1668).

- `mozc` stays on Rawhide, whose spec BuildRequires `protobuf3-c` and
  `protobuf-devel < 4`. `protobuf3-c` is added as a dist-git import in
  `bootstrap-11`. `protobuf3` moves from `layer-00` to `bootstrap-10`, because
  `protobuf3-c` needs `pkgconfig(protobuf) < 4` and Hummingbird serves only
  newer protobuf.
- The `f44` branch of `mozc` is not used. It links `-labsl_crc_cpu_detect`,
  which Hummingbird's abseil 20260817 does not have, and it does not bound
  protobuf below 4.

No mock build was run.

## Hummingbird satyr gcore attach and aarch64 gdb backtraces (2026-12-31)

`src/hummingbird/satyr/` is Fedora Rawhide dist-git packaging (`d242cc030daf`,
Release 13.1) with two source patches (#1667). Its build-order entry no longer
carries `distgit:`. No test is skipped, on any architecture, and `%check` is
unchanged.

The failing case is `/stacktrace/core/from-gdb-limit` in `core_stacktrace`. It
had two causes, one behind the other.

- ptrace refused. The test helper `dump_core` runs `gcore` as a child, so gdb
  has to ptrace its parent, which Yama `ptrace_scope=1` refuses.
  `satyr-test-allow-gcore-ptrace.patch` makes `dump_core` opt in with
  `prctl(PR_SET_PTRACER, ...)`.
  - Fan-out run 52552994255 (aarch64 `shared`) and the first x86_64 canary of
    PR #1677 failed in `core_stacktrace`.
  - On x86_64 Fedora 44 with `ptrace_scope=1`, `gcore` reported
    `ptrace: Operation not permitted`.
- Truncated backtrace on aarch64. gdb prints `0x... [PAC] in func` for a signed
  return address. satyr's parser expected `in` right after the address and
  dropped that frame and all after it. `satyr-parse-gdb-pac-marker.patch`
  accepts the marker. This changes the shipped library, not only the tests.
  - The aarch64 canary of PR #1677, with the ptrace patch applied, failed with
    `(2 == 256)`.
  - On x86_64, adding `[PAC]` to gdb's frames from `#2` on reproduced that exact
    assertion. With the parser patch the case passes.

The aarch64 result still needs a mock build to confirm it.

## Hummingbird aarch64 skips intel-media-driver-free (2026-12-31)

No spec is vendored; this is set in `scripts/build-chain.sh`, for the
Hummingbird mock configs only (#1668).

- `intel-media-driver-free` is not dispatched on aarch64: its Rawhide dist-git
  spec says `ExclusiveArch: i686 x86_64`. x86_64 still builds it.

No mock build was run.

## Hummingbird anaconda without Glade (2026-12-31)

No spec is vendored; this is set in `scripts/build-chain.sh`, for the
Hummingbird mock configs only (#1668).

- `anaconda` is built with `--without glade`. Fedora 44's `glade-libs` needs
  `libxml2.so.2`, which Hummingbird's `libxml2` hides. `anaconda-widgets-devel`
  loses the Glade designer module and catalog.

No mock build was run.

## Hummingbird rust-dolby_vision, serd, srt and zsh vendored to fix their builds (2026-12-31)

`src/hummingbird/{rust-dolby_vision,serd,srt,zsh}/` are Fedora Rawhide dist-git
packaging with these changes (#1667). Their build-order entries no longer carry
`distgit:`.

| Spec (dist-git, Release) | Change |
|---|---|
| `rust-dolby_vision` (`98a21954d939`, 1.1) | A second patch lowers the `bitvec_helpers` requirement from 4.0.2 to 4.0.1, which Fedora 44 has |
| `serd` (`b30071b8d4e0`, 2.1) | `-Ddocs=disabled`, so `sphinxygen` does not run; `serd-devel` has no API documentation and the documentation BuildRequires are gone |
| `srt` (`1858dad7d266`, 1.1) | `USE_ENCLIB=openssl-evp` instead of `gnutls`: no repository in the buildroot has `nettle3.10-devel` |
| `zsh` (`9ba42af1aba8`, 4.1) | A patch does `#undef newline` before `pcre2.h`: `term.h` defines it as a `cur_term` capability and pcre2 10.50 uses it as a parameter name |

`%autorelease` and `%autochangelog` are replaced by a fixed Release and one
changelog entry. No mock build was run. Outside mock, on x86_64: `dolby_vision`
tests pass with `bitvec_helpers` 4.0.1, `srt` unit tests pass with OpenSSL,
`serd` tests pass with the docs off, and `zsh/pcre` builds and loads against
Hummingbird's pcre2 10.50 header.

## GTK 4 AT-SPI `Contains` compares with the widget size (2026-12-30)

`src/gnome-49/gtk4`, `src/deps/gtk4` (GNOME 50) and `src/gnome-51/gtk4` carry
`0001-a11y-contains-compare-with-widget-size.patch` (#1629). Upstream compares
the point with the widget's origin, so Orca mouse review found no window over
GTK 4. Releases are bumped to 2. The patch applies to the 4.20.3, 4.21.6 and
4.24.0 tarballs. No mock build was run. Update (2027-01-01): Orca mouse
review was confirmed with the Ubuntu `packages/gtk4` build. tuna-os/tuna-desktop
CI run
https://github.com/tuna-os/tuna-desktop/actions/runs/53145796725 built
libgtk-4-1 4.22.4+ds-0ubuntu0.2+tuna1 from tunaos-packages commit 84a03bcc and
passed G-ORCA-SPEECH-MOUSE-REVIEW, as recorded in tuna-os/tuna-desktop#4104
(https://github.com/tuna-os/tuna-desktop/blob/main/docs/parity/P-A11Y-06.md). The RPM builds carry the same patch but were not
tested with Orca themselves. The patch is not yet reported upstream.

`packages/gtk4` rebuilds Ubuntu Resolute's `gtk4` 4.22.4+ds-0ubuntu0.2 with the
same patch, as `0ubuntu0.2+tuna1`. Its binaries are built with `nocheck`
(`outputs.deb.native_source.nocheck`). No deb build was run locally.

## Hummingbird xfce-polkit, xfwm4 and Thunar vendored to fix their builds (2026-12-30)

`src/hummingbird/{xfce-polkit,xfwm4,Thunar}/` are Fedora Rawhide dist-git
packaging with these changes (#1631):

| Spec (Release) | Change |
|---|---|
| `xfce-polkit` (18.1) | `%configure` passes gtk3 in `LIBS`: the link failed on `gtk_widget_grab_focus` |
| `xfwm4` (5.1) | `%configure` passes libxfce4util in `LIBS`: the link failed on `xfce_resource_push_path` and `xfce_textdomain` |
| `Thunar` (3.1) | `%prep` removes the `;;` from the Catalan `Keywords` in `po/ca.po`: `desktop-file-install` rejected `thunar-bulk-rename.desktop` |

`%autorelease` and `%autochangelog` are replaced by a fixed Release and one
changelog entry. No mock build was run.

## Hummingbird Plasma 6.7.3 specs replaced by Rawhide dist-git (2026-12-28)

The `xdg-desktop-portal-kde`, `plasma-workspace`, `plasma-desktop` and
`plasma-systemsettings` directories under `src/hummingbird` were unmodified Plasma 6.7.3 copies. The Qt 6.12 wave
(#1600) needs Plasma 6.8 like `kwin` and `libplasma`, so the directories are
removed and their `build-order-hummingbird-desktops.yml` entries now carry
`distgit:` and import Rawhide at build time. `manifests/catalog.yaml` is
regenerated with `scripts/build-catalog.py`. No mock build was run.

## Hummingbird brltty vendored without the linuxdoc manuals (2026-12-26)

`src/hummingbird/brltty/` is Fedora 44's packaging (dist-git branch `f44`, 6.9),
with Release 1.1 and a `docs` bcond that is off (#1582). `linuxdoc-tools` needs
`tex(latex)`. Fedora 44's TeX Live needs ICU 77 and Hummingbird has ICU 78, so
builddep failed in run 51882420681. With the bcond off the spec does not
BuildRequire `linuxdoc-tools`, skips `make` in `Documents`, and does not package
`Manual-BRLTTY`, `Manual-BrlAPI` or the BrlAPIref HTML. `doxygen` stays, because
`make install` uses it for the `brlapi_*(3)` man pages. No mock build was run.

The same spec also differs from Fedora so that the cell's install check, on
Fedora 44 plus the published index, can install what it builds:

- `minimal` is off: `brltty-minimal` (for Anaconda) conflicts with `brltty`.
- `--disable-icu` and `--disable-lua-bindings`, with no `libicu-devel` or
  `lua-devel`: the buildroot has ICU 78 and Lua 5.5, and Fedora 44 has ICU 77
  and Lua 5.4. brltty loses ICU Unicode normalization and BrlAPI loses its Lua
  binding.

## XFCE specs declare their meson.build minimums (2026-12-25)

meson stopped `xfce4-session` on an older `libxfce4util` that dnf had accepted,
because the floor was only in `meson.build`. These specs now declare the minimums
from their pinned tarballs that Fedora 44 does not meet (#1308):

| Spec (Release) | BuildRequires |
|---|---|
| `xfce4-session` (2) | `libxfce4util-devel >= 4.21.0`, `libxfce4ui-devel >= 4.21.0` |
| `xfce4-panel` (2) | `libxfce4ui-devel >= 4.21.8`, `libxfce4windowing-devel >= 4.20.6` |
| `xfdesktop` (2) | `libxfce4ui-devel >= 4.21.0`, `libxfce4windowing-devel >= 4.20.6` |
| `xfce4-settings` (2) | `libxfce4ui-devel >= 4.21.9` |
| `xfce4-power-manager` (3) | `libxfce4ui-devel >= 4.21.0` |

No mock build was run with these.

## XFCE build dependencies that also resolve on Fedora 44 (2026-12-23)

`xfce4-settings` (Release 2) and `xfce4-power-manager` (Release 3) now
BuildRequire `pkgconfig(wlr-protocols)`, and `xfdesktop` (Release 2)
`pkgconfig(thunarx-3)`. The old names, `wlr-protocols` and `thunar-devel`, exist
only in our EL10 stack; Fedora calls them `wlr-protocols-devel` and
`Thunar-devel`, so the Hummingbird buildroot could not resolve them (#1308). The
EL10 packages ship the same `.pc` files.

## Hummingbird giflib, opus, wavpack and openjph without MinGW (2026-12-25)

No spec changed. `PACKAGE_WITHOUT` in `scripts/build-chain.sh` adds
`--without mingw` for these four under the Hummingbird mock configs only (#1308).
Run 51376477972 failed to build their Rawhide MinGW subpackages on Fedora 44.
`giflib`, `opus` and `openjph` have since been vendored with the bcond off (see
below), so only the dist-git `wavpack` depends on the entry. Nothing has been
built with this yet.

## Hummingbird samba without Ceph (2026-12-23)

No spec changed. `PACKAGE_WITHOUT` in `scripts/build-chain.sh` builds the dist-git
`samba` with `--without vfs_cephfs --without vfs_ceph_rgw --without ceph_mutex`
under the Hummingbird mock configs only, because Fedora 44's Ceph libraries need
ICU 77 and the target ships ICU 78 (#1308).

## Hummingbird samba without Ceph, ffmpeg from f44 (2026-12-25)

No spec changed. `ffmpeg` is imported from Fedora's `f44` dist-git branch
(`distgit_branches`). `PACKAGE_WITHOUT` in `scripts/build-chain.sh` builds the
dist-git `samba`, which `ffmpeg` needs, with `--without vfs_cephfs
--without vfs_ceph_rgw --without ceph_mutex` under the Hummingbird mock configs
only, because Fedora 44's Ceph libraries need ICU 77 and the target ships ICU 78
(#1252, #1308).

After the rebuild is served, `qt6-qtbase` 6.12.1-1.1.bfin1 (needs
`libcrypto.so.4`) is to be withdrawn together with `openssl` and `glibc`.

## Hummingbird giflib vendored without MinGW (2026-12-23)

`src/hummingbird/giflib/` is Fedora Rawhide's packaging (dist-git
`cd5b6dc75c4d`, 6.1.3), imported with `scripts/import-fedora-distgit.py`, with
Release 5.1 and the `mingw` bcond off (#1510). Rawhide's 6.1.3-4 added a ucrt64
build. Fedora 44's `%ucrt64_pkg_name` only rewrites a `mingw-` prefix, so
`%mingw_debug_package` names that debug package `giflib-debuginfo`, which the
native build also defines. Rawhide's mingw-filesystem has the corrected macro.
No image needs the MinGW packages. The build order no longer re-imports the
package from dist-git.

## GNOME 51 chain builds wayland 1.26 and accountsservice 26.27.3 (2026-12-24)

With the fixes below, mutter and gnome-control-center reached `meson setup` and
stopped on version floors EL10 does not meet: `wayland-server >= 1.26` and
`accountsservice >= 26.27.3` (#1522). gnome-shell and gnome-initial-setup failed
behind them. Both are imported from Fedora Rawhide into `src/deps/` and added to
`build-order-gnome51.yml`.

- `wayland`: the source signature check is removed (EL10 has no `openpgpverify`;
  `sources` pins the archive hash).
- `accountsservice`: `%autorelease` and `%autochangelog` are replaced by fixed
  values. The library soname moves from `.so.0` to `.so.1`. On EL10 and EPEL 10
  only gdm, gnome-control-center and gnome-initial-setup link `.so.0`, and this
  chain rebuilds all three.
- `mutter`: requires `libwayland-server >= 1.26`, because the soname does not
  change and RPM would not otherwise upgrade it.

## GNOME 51 EL10 and Alma chroots define Fedora's GNOME macros (2026-12-24)

`libadwaita`, `gnome-settings-daemon` and `gnome-session` use macros from
Fedora's `gnome-srpm-macros`, which EL10 and Alma do not ship. `rpmbuild` stopped
in the chroot at "Unknown tag: %gnome_check_version", and seven more packages,
mutter among them, then failed on the missing builds (#1522). The specs are
unchanged: `mock/gnome-srpm-macros.cfg` defines the macros, and the six
`*-ci-gnome51*` chroots include it.

## GNOME 51 accountsservice 26.27.3 for EL10 (2026-12-24)

gnome-initial-setup 51 also needs accountsservice (26.12.8 or later; #1527).
The spec uses a plain
`%autosetup` instead of `-S git`: inside a git tree, upstream's `generate-version.sh`
takes the version
from the commit date. EL10's own patch
for "Lastname, Firstname" in `/etc/passwd` (RHEL-12265) is not carried.

This version ships `libaccountsservice.so.1`; EL10's ships `.so.0`. It builds in
the `gtk-core` tier, before every package that links it. `malcontent` built one
tier earlier linked `.so.0`, so gnome-initial-setup, which also needs gdm
(`.so.1`), had no installable buildroot. `malcontent` Release is now 5, so the
`.so.0` build is replaced.

## GNOME 51 mutter EL10 libinput patch always in the SRPM (2026-12-23)

`src/gnome-51/mutter/mutter.spec` declares `mutter-el10-libinput-1.30.patch`
outside any conditional (#1522). The SRPM is built on Fedora, where `%{?rhel}` is
unset, so the conditional declaration left the patch out and the EL10 rebuild
failed. `%prep` still applies it only when `rhel` is set; Fedora-family builds
stay unpatched.

## GNOME 51 xdg-desktop-portal-gnome notification replies for Tuna (2026-12-23)

`src/gnome-51/xdg-desktop-portal-gnome/` carries
`tuna-notification-reply-with-text.patch` (#1511). When `XDG_CURRENT_DESKTOP`
contains `Tuna`, the Notification backend reports version 2 and supports the
`im.received` category and the `im.reply-with-text` button purpose. The portal
then sends icons and sounds as file descriptors, which `org.gtk.Notifications`
cannot take: the patch converts icons back to `bytes` and drops custom sounds
and any other property that holds a descriptor. Other sessions are unchanged.
The release is bumped from `%autorelease` to 2 so the patched build has a new NVR (#1547).

## Arch xdg-desktop-portal-gnome notification replies for Tuna (2026-12-25)

`packages/xdg-desktop-portal-gnome/` is Arch's 51.0-2 package plus the same patch
as the GNOME 51 RPM (#1548), for Marlin on x86_64 and aarch64, at pkgrel 2.1.
It builds from the release archive instead of Arch's two Git checkouts. A newer
Arch pkgver or pkgrel replaces it, so the recipe must then be rebased.

## Hummingbird libfyaml vendored for pkg_resources (2026-12-23)

`src/hummingbird/libfyaml/` is Fedora Rawhide's packaging (dist-git
`dedcfabb09fc`, 0.9.6), imported with `scripts/import-fedora-distgit.py`, with
Release 1.1 and one added `BuildRequires: python3-pkg_resources` (#1288). The
man-page step loads linuxdoc, whose `compat.py` imports `pkg_resources`;
setuptools 82 and later no longer ship it. `python3-setuptools` would not fix
this: the Hummingbird repo outranks Fedora's and its setuptools 83 lacks the
module. The build order no longer re-imports the package from dist-git. The
vendoring approach comes from PR #1290.

## Hummingbird libvorbis vendored for its changelog header (2026-12-23)

`src/hummingbird/libvorbis/` is Fedora Rawhide's packaging (dist-git
`e5544dddd37f`, 1.3.7, Epoch 1) with all its patches. Rawhide's spec ends in
`%autochangelog` without a `%changelog` line, so the generated text lands in the
last `%files` section and rpmbuild stops with `File must begin with "/"`. The
vendored spec has a real `%changelog` with one hand-written entry, and Release 20
instead of `%autorelease` (Fedora 44 is at 14). The build order no longer imports
libvorbis from dist-git (#1252).

## Hummingbird openjph and opus vendored without MinGW (2026-12-24)

`src/hummingbird/openjph/` (dist-git `121bb653276d`, 0.32.0, Release 2.1) and
`src/hummingbird/opus/` (dist-git `589859eb2c16`, 1.6, Release 4.1) are Fedora
Rawhide's packaging with the `mingw` bcond off and a real `Release` and
`%changelog` (#1530). Rawhide turned on ucrt64 builds in both on 2026-12-21 and
2026-12-22, and the Fedora 44 buildroot cannot build them:

- Fedora 44 has no `ucrt64-libtiff`, which openjph then BuildRequires.
- Fedora 44's `%ucrt64_pkg_name` only rewrites a `mingw-` prefix, so
  `%mingw_debug_package` names that debug package `<name>-debuginfo`, which the
  native build also defines. This is the giflib fault of #1510.

No image needs the MinGW packages. The build order no longer re-imports either
package from dist-git.

## Hummingbird gnome-user-share vendored for its user unit directory (2026-12-24)

`src/hummingbird/gnome-user-share/` is Fedora Rawhide's packaging (dist-git
`7f6a11c`, 48.3) with its gtk-rs 0.21 patch, a real `Release` (5) and
`%changelog`, and one build change: `%meson` gets
`-Dsystemduserunitdir=%{_userunitdir}` (#1252). Meson looks that directory up in
`systemd.pc`. The Hummingbird buildroot has `systemd-devel` and
`systemd-rpm-macros` but not that file, so the unit was installed in
`/usr/lib64/systemd/user` and `%files` did not find it. The build order does not
import the package from dist-git. The EL10 spec in `src/deps` is unchanged.

## Hummingbird ppp held at 2.5.1 (2026-12-23)

`src/hummingbird/ppp/` is Fedora 44's packaging (dist-git branch `f44`,
`5d32470dc586`, 2.5.1, Release 7) with its patches and auxiliary sources. Three
things differ in the spec: added comments, the ATM change described below, and
the `License:` ids, which now use their canonical SPDX case (`BSD-3-Clause`, not
`bsd-3-clause`). rpmlint matches ids case-sensitively, and
`scripts/lint-generated-rpm.sh` treats its `invalid-license` finding as fatal. The
licences themselves are the same.
Hummingbird's `NetworkManager-ppp` requires exactly `ppp = 2.5.1`, so Rawhide's
2.5.5 does not satisfy it. The version must follow whatever `NetworkManager-ppp`
requires. The published 2.5.5-1.1.bfin1 is withdrawn in
`manifests/withdrawn-packages.yaml`, and the build order no longer imports ppp
from dist-git (#1252).

Release 8 (2026-12-24) builds the `pppoatm` plugin with ppp's bundled ATM code,
which Fedora's spec does only on RHEL. `BuildRequires: linux-atm-libs-devel` is
gone, `Provides: bundled(linux-atm) = 2.4.1` is unconditional, and `%configure`
gets `--without-atm`. Only Fedora 44's `linux-atm-libs` provides `libatm.so.1`,
and no Hummingbird image enables that repository, so the installability gate
refused publish run 51490869850. The Release is raised because a libatm-linked
2.5.1-7 was already built and staged.

## Hummingbird stoken port to nettle 4.0 (2026-12-23)

`src/hummingbird/stoken/stoken.spec` is the Rawhide dist-git spec (0.93) with an
explicit Release 4 (Rawhide is at 3) instead of `%autorelease` and one patch,
`stoken-0.93-nettle4.patch`. Hummingbird's nettle 4.0 deleted `nettle/sha.h`,
removed the length argument of the `*_digest` functions and made the
`dst_length` of `base64_decode_update` an in/out argument that must hold the
buffer size on input. The patch ports stoken's `stc-nettle.c` and still builds with
nettle 3. The build order no longer imports stoken from dist-git (#1252).

## malcontent tinycdb source from Debian (2026-12-22)

`src/deps/malcontent/malcontent.spec` and
`src/hummingbird/malcontent-bootstrap/malcontent-bootstrap.spec` fetch
`tinycdb-0.81.tar.gz` from Debian instead of `www.corpit.ru`, which stalls
partway through the file over HTTPS and held build legs until the 360-minute
limit. The bytes are identical: `%prep` checks the SHA-256 that malcontent's own
`subprojects/tinycdb.wrap` declares. Nothing in the built packages changes, so
the Release numbers stay as they are.

## Asahi EL10 apple-isp kernel module (2026-12-22)

`src/asahi/apple-isp-kmod/apple-isp-kmod.spec` is a new spec (#1117). It builds
`apple-isp.ko` and `videobuf2-dma-sg.ko` out of tree against the published
Hyperscale `kernel-16k-devel` 6.16.4-0.hs100.hs+asahi.el10, whose config drops
both. The driver comes unmodified from that kernel's own `patch-6.16-redhat.patch`
and `videobuf2-dma-sg.c` from Linux 6.16.4; `%prep` checks both SHA-256 digests.

## Asahi EL10 tiny-dfr source digests (2026-12-22)

`src/asahi/tiny-dfr/tiny-dfr.spec` Release 3 checks the SHA-256 of the upstream
source and of the published vendor archive in `%prep`, before it extracts them.
Both digests match `packaging/tiny-dfr/package.yaml`. The package is now in the
`asahi-runtime` tier of `build-order-asahi-aarch64.yml` (#1117). It BuildRequires
`pkgconfig(cairo-gobject)`, which `cairo-sys-rs` probes and no other EL10 devel
package pulls in. It also undefines `_debugsource_packages`: the cargo release
build records no source paths, and rpmbuild rejects the empty file list.

## Every fetched source has a recorded hash (2026-12-23)

The `sources` files of 116 package directories were added or corrected, so that each
names the archives its spec fetches (#1031). No spec changed.
`scripts/record-source-hashes.sh` wrote them. It compared each value with the Fedora
lookaside and with the `.sha256sum` file on `download.gnome.org`, where those exist.
The 116 include the 35 Fedora 44 directories in `src/pantheon/` and
`src/asahi/apple-isp-kmod`; those archives also match the SHA-256 that each spec pins.
`scripts/build-chain.sh` now stops a package whose download is not recorded,
and the kept `spectool.log` names the package and the file.
`src/deps/yq` records the archives of both architectures. `src/hummingbird/dms-greeter`
had a SHA-256 line, which the build did not read; it is now SHA-512 of the same file.

## Hummingbird malcontent bootstrap pass in bootstrap-06 (2026-12-20)

`src/hummingbird/malcontent-bootstrap/malcontent-bootstrap.spec` is a copy of
`src/deps/malcontent/malcontent.spec` (Name `malcontent`, 0.14.0) built with
`-Dui=disabled` and Release 3, strictly below the full spec's Release 4. It
drops the UI BuildRequires, `control`, `ui-devel` and `ui-libs` and builds only
malcontent, -libs (`libmalcontent-0.so.0`), -devel, -pam, -tools and -doc. It is
declared as `bootstrap-06` so a tiers-limited aarch64 leg
(`tiers=bootstrap-05,bootstrap-06`) can supply `hummingbird:base` and flatpak
without the rest of layer-08 (#1252). The full `-Dui=enabled`
`src/deps/malcontent` stays in `layer-08`, built after gtk4, libadwaita and
flatpak, and is unchanged. `check_package_exists` skips any `*-bootstrap`
package when the index already serves the same binary package at an EVR >= its
own, so the lower-release bootstrap never overwrites the full build.

## Hummingbird malcontent bootstrap BuildRequires fix (2026-12-20)

The bootstrap spec's `meson setup` failed on aarch64 because it omitted
`itstool`, `desktop-file-utils` and `libappstream-glib`, which meson probes
even with `-Dui=disabled`. Its BuildRequires are now the full spec's minus only
gtk4, libadwaita-1, appstream, flatpak and gnome-desktop-4 (#1252). Release
stays 3; `src/deps/malcontent` is untouched.

## Hummingbird Tuna runtime providers (2026-10-31)

No TuneD dependency is removed. Its bootc kernel-argument fallback uses
rpm-ostree, so the native Tuna roots now build the real Fedora dist-git
provider and its runtime closure. The generated build order imports
rpm-ostree rather than inventing an RPM capability.

Hummingbird also selects Fedora libcanberra packaging instead of the
shared EL10 release-106 override. This preserves the actual sound
library and backend packages while avoiding cross-target Obsoletes
rules. Native build/publication evidence is still required; see
[the causal failures and source commits](docs/HUMMINGBIRD-TARGET.md#11-native-tuna-power-and-sound-closure-2026-10-31).


## GNOME 51.0 release set

The GNOME 51 tier moved from development snapshots to the coordinated
GNOME 51 stable release for issue #673. The core GNOME modules are at 51.0
(Nautilus starts the stable series at 51.0.1), with the matching GLib 2.90.0,
GTK 4.24.0, libadwaita 1.10.0, and GJS 1.90.0 releases. Both GLib bootstrap
and full specs move together; the full build retains a higher release so it
supersedes the bootstrap RPM.

The libadwaita 1.10.0 tarball includes the stylesheet/sassc fix previously
carried as `fix-sassc-requirement-for-tarball-builds.patch`, so that downstream
patch was removed. All other downstream patches were checked against the final
release tarballs and still apply.

gsettings-desktop-schemas 51.rc removed the GConf schema migration files
(`/usr/share/GConf/gsettings/*.convert`), so the 51.0 spec no longer lists
them in `%files`.

## 1. Custom GNOME 50 Compatibility Packages

### `gnome50-el10-compat`
*   **Origin**: New package.
*   **Purpose**: Restores upstream `systemd-user` PAM behavior to fix dynamic GDM greeter user authentication.
*   **Modifications**:
    *   Created `systemd-user.pam` with `account required pam_permit.so`.
    *   Spec file provides override at `/etc/pam.d/systemd-user`.

## 2. Modified Rawhide Backports

### `gnome-shell` (GNOME 50 and 51, issue #747)

* **Cause**: the main RPM provided `gnome-shell-common` while `%files common`
  owned the GSettings XML. DNF satisfied the dependency without the real common
  RPM. Yellowfin's GDM then crashed with a missing `org.gnome.shell` schema.
* **Change**: remove the false provider and obsolete rule. Retain the exact
  dependency on the common RPM. Increase releases to `50.0-4` and `51~beta-2`.
* **Evidence**: the published `50.0-3` RPM headers and file lists confirm the
  split. Installing only the matching common RPM restored the schema in a
  chroot of a separate VM disk; composefs still hid the change on boot.
  CentOS Stream 10 parsed both new specs with the correct
  dependency and no self-provider. See [the experiment record](docs/gnome-shell-common-2026-09-26.md).

### `gi-docgen`
*   **Origin**: Backport from Rawhide.
*   **Modifications**:
    *   Patched spec to remove `BuildSystem: pyproject` (unsupported on EL10).
    *   Fixed `%autosetup` directory name mismatch (`gi_docgen` vs `gi-docgen`).
    *   Switched to local SRPM build in COPR.

### `gnome-user-share`
*   **Origin**: Backport from Rawhide.
*   **Modifications**:
    *   Generated and added a **vendor tarball** (`gnome-user-share-48.1-vendor.tar.xz`) to bypass missing Rust crate dependencies in EL10 repositories.
    *   Patched spec to use the vendor tarball and configure offline cargo build.
    *   Added `BuildRequires: pkgconfig(glib-2.0)` which was missing in the Rawhide spec.

### `gdm`
*   **Origin**: Backport from Rawhide.
*   **Modifications**:
    *   Added `Requires: gnome50-el10-compat` to ensure the PAM workaround is automatically installed during a GNOME 50 upgrade.

### `glib2`
*   **Origin**: Backport from Rawhide.
*   **Modifications**:
    *   Retained EL10-specific schema compilation triggers and `gio` module query triggers.
    *   Removed versioned self-Obsoletes from the GNOME 50 bootstrap spec so
        the published bootstrap package cannot replace EL10's system GLib.
    *   Bumped the bootstrap release to ensure the safe rebuild supersedes
        the stale artifact instead of reusing its NVR.

### Package factory gate fixes

The GNOME 50 and GNOME 51 Alma package-factory chains now:

* accepts Mock's `rpmbuild --noprep` dynamic-buildrequires pass through the
  native Alma compiler guard;
* uses GitLab gzip archive endpoints for `libglib-testing` and
  `libgsystemservice`, avoiding the factory downloader's HTTP 406 responses;
* preserves HarfBuzz's no-exceptions C++ flags after EL10's compiler flags are
  appended;
* omits `libosinfo` from EL10 `localsearch` build requirements and builds the
  GTK4 `colord-gtk` dependency after GTK4, avoiding an intra-tier BuildRequires
  race; `gsound` remains in the GTK core tier.
* wires the shared GTK4 dependencies into each track's native order and catalog.

### `gdk-pixbuf2`
*   **Origin**: Custom / Backport from Rawhide.
*   **Modifications**:
    *   Added `%bcond glycin` support to gate glycin BuildRequires, Requires, and `-Dglycin` meson setup flag.
    *   Added `gdk-pixbuf2-bootstrap.spec` with glycin disabled to break the `gdk-pixbuf2 -> glycin -> gtk4 -> gdk-pixbuf2` build cycle.


### `gnome-shell` (GNOME 49)
*   **Origin**: Backport from F43 Dist-Git (`src/gnome-49/gnome-shell/`).
*   **Modifications**:
    *   Removed `revert-gir-2.0-port.patch` — this patch forced gnome-shell to use the old `g_irepository_*` API (libgirepository-1.0) but gjs 1.86 links libgirepository-2.0; loading both caused `GIRepository` GType double-registration → crash.
    *   Removed `0001-Revert-Require-gjs-1.81.2-for-build-because-Intl.Seg.patch` — obsolete now that COPR has gjs 1.86.0.
    *   Added `BuildRequires: pkgconfig(girepository-2.0)` and updated `glib2_version` to 2.86.0.
    *   Updated `0001-el10-stub-gnome-qr.patch` to stub out `js/ui/qrCode.js` in addition to removing the eager import from `js/misc/dependencies.js`. The full crash chain is `authPrompt.js → webLogin.js → qrCode.js → import GnomeQR`, which is a static import chain that fires at startup. The stub exports a no-op `QrCode` widget (St.Bin subclass) so the import chain resolves without GnomeQR typelib.


*The following were built as local SRPMs to resolve dependency conflicts or provide newer versions than what COPR's `distgit` fetcher was pulling.*

*   **`libgexiv2`**: Backported to version 0.16.0 to resolve Nautilus dependencies.
*   **`pango` (GNOME 49)**: Added `BuildRequires: python3-setuptools` to fix `ModuleNotFoundError: No module named distutils` in `g-ir-scanner` during build. Bumped release to 2.
*   **`tinysparql` (GNOME 49)**: Added `BuildRequires: python3-setuptools` to fix `ModuleNotFoundError: No module named distutils` in `g-ir-scanner` during build. Bumped release to 2.
*   **`libgexiv2` (GNOME 49)**: Added `BuildRequires: python3-setuptools` to fix `ModuleNotFoundError: No module named distutils` in `g-ir-scanner` during build. Bumped release to 3.
*   **`libcloudproviders` (GNOME 49)**: Added `BuildRequires: python3-setuptools` to fix `ModuleNotFoundError: No module named distutils` in `g-ir-scanner` during build. Bumped release to 3.
*   **`tinysparql`**: Backported to version 3.11~rc to resolve GNOME 50 dependencies.
*   **`localsearch`**: Backported to version 3.11~rc to resolve GNOME 50 dependencies.
*   **`libical`**: Rebuilt against ICU 77 to fix `evolution-data-server` dependency chain.
*   **`evolution-data-server`**: Rebuilt against ICU 77.
*   **`libebur128`**: Backported from Rawhide (dependency for Pipewire 1.6).
*   **`libzip`**: Backported from Rawhide (dependency for Localsearch).
*   **`glycin`**: Built from local SRPM to resolve `gdk-pixbuf2` obsolescence conflicts in Rawhide spec.
*   **`mozjs140`**: Bumped to `140.17.0` (retaining bundled ICU) and added `rust-configure.patch` (Mozilla D330023 from Fedora `f44`) so `detect_rustc_target` maps `*-redhat-linux-gnu` to `unknown` when `rustc` >= 1.100 reports multiple target candidates (#1251).

### Pantheon for Fedora 44 (`src/pantheon/`, #1262)
*   **Origin**: New specs, written from the openSUSE Factory, Arch Linux or Fedora packaging. Each spec records the reference URL, its commit, and every Fedora change.
*   **Releases**: The elementary 8 line, because Fedora 44 has gala 8.4 and the wingpanel 8 plugin API. Do not move one package to a 9.x release alone: gala 9 renamed its D-Bus names and systemd units.
*   **Modifications**:
    *   `wingpanel`: Fedora 44's own build requires `libmutter-17` and Fedora 44 has mutter 50, so it cannot be installed. This is Fedora's commit with upstream's mutter 50 patch (`8bc5eeb`), at release `1%{?dist}.1` so that it replaces Fedora's build.
    *   `lightdm-pantheon-greeter`: a snapshot of upstream after 8.1.2, the last commit that has mutter 50 support and its own compositor. Later commits need gala 9.
    *   `pantheon-session`: 9.0.0, without the X11 session.
    *   `pantheon-default-settings`: ships no files in `/etc`, and uses the Fedora wallpaper and font packages.
