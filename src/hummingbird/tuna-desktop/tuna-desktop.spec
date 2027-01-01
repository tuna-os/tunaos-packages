# Tuna Desktop for Hummingbird (tuna-os/tunaos-packages#832).
#
# Built by the Hummingbird build chain (Fedora 44 + public-hummingbird +
# utah-packages + this target's own published index), in the same root as
# the gtk4-layer-shell, libseat and libinput it links, and published with
# them by publish-build-chain-rpms.yml. packages/tuna-desktop/package.yaml
# is the same package for every other target: version, upstream tag,
# dependency floors, build commands and installed files follow it, and
# tests/test_hummingbird_recipe_sync.py fails when the two disagree on the
# release. Bump both together (docs/packaging/tuna-desktop-release.md).
# Runa, upstream's default shell from beta.5 (runa-tuna, with tuna-settings),
# is built here too: it needs Rust 1.99, and this root's toolchain meets it
# (public-hummingbird serves rust and cargo 1.100.1 and 1.101.0, Fedora 44
# updates 1.100.1; measured 2027-01-01). Source2 is its offline vendor asset.
# Never run upstream's runa/setup (#1699).
%bcond check 1

# The release binaries are what upstream ships and what every other target
# packages; no debuginfo subpackage, as in the recipe.
%global debug_package %{nil}
# The upstream tag minus its v. RPM's Version writes the prerelease `-` as `~`
# so it sorts before the final release.
%global upstream_version 1.0.0-beta.5

Name:           tuna-desktop
Version:        1.0.0~beta.5
Release:        2%{?dist}
Summary:        Tuna Desktop: GNOME-style Wayland desktop session in Rust (v1 beta)
License:        GPL-3.0-or-later
URL:            https://github.com/tuna-os/tuna-desktop
Source0:        %{url}/archive/refs/tags/v%{upstream_version}.tar.gz#/tuna-desktop-%{upstream_version}.tar.gz
# Vendored crates.io closure of exactly this tag (cargo vendor --locked
# --versioned-dirs), published by scripts/prepare-tuna-desktop-release.py so
# the offline buildroot never fetches crates.
Source1:        https://github.com/tuna-os/tunaos-packages/releases/download/tuna-desktop-vendor-v%{upstream_version}/tuna-desktop-vendor.tar.gz
# Runa's offline sources: the patched Rune and rune-adwaita checkouts
# (runa/.deps) that runa/setup would fetch, and runa's own vendored crates
# (runa/vendor). Unpacked over the tag's tree.
Source2:        https://github.com/tuna-os/tunaos-packages/releases/download/tuna-desktop-runa-vendor-v%{upstream_version}/tuna-desktop-runa-vendor.tar.gz

# The recipe's fedora BuildRequires. The floors: GTK 4.14 (shell-gtk's
# v4_14), gtk4-layer-shell 1.2 (gtk4-session-lock-sys v1_2) and Rust 1.99,
# Runa's rust-version (the locked crates of the GTK shell need 1.93).
# clang-devel is bindgen's libclang (pipewire/libspa).
BuildRequires:  cargo >= 1.99
BuildRequires:  rust >= 1.99
BuildRequires:  gcc
BuildRequires:  clang-devel
BuildRequires:  pkgconf-pkg-config
BuildRequires:  pkgconfig(dbus-1)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gdk-pixbuf-2.0)
BuildRequires:  pkgconfig(gtk4) >= 4.14
BuildRequires:  pkgconfig(gtk4-layer-shell-0) >= 1.2
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(gweather4)
BuildRequires:  pkgconfig(gtk4-x11)
BuildRequires:  pkgconfig(libdrm)
BuildRequires:  pkgconfig(libinput)
BuildRequires:  pkgconfig(libsecret-1)
BuildRequires:  pkgconfig(xkbcommon)
BuildRequires:  pkgconfig(xkbcommon-x11)
BuildRequires:  pkgconfig(gbm)
BuildRequires:  pkgconfig(egl)
BuildRequires:  pkgconfig(libpipewire-0.3)
BuildRequires:  pkgconfig(libseat)
BuildRequires:  pkgconfig(libsystemd)
BuildRequires:  pkgconfig(libudev)
BuildRequires:  pkgconfig(wayland-client)
BuildRequires:  pkgconfig(wayland-server)

# RPM derives the ELF library requirements itself. These keep the version
# floors and what it cannot see: libpam is dlopen()ed by the lock screen,
# libsecret is reached over D-Bus, dbus and pipewire are services, and the
# settings-daemon plugins, session targets, SVG loader and sound theme are
# started or loaded at run time.
Requires:       dbus
Requires:       glib2
Requires:       gnome-settings-daemon
Requires:       gnome-session
Requires:       gdk-pixbuf2
Requires:       librsvg2
Requires:       fontconfig
Requires:       libcanberra
Requires:       sound-theme-freedesktop
Requires:       gtk4 >= 4.14
Requires:       gtk4-layer-shell >= 1.2
Requires:       libadwaita
Requires:       libdrm
Requires:       libinput
Requires:       libsecret
Requires:       libX11
Requires:       libXfixes
Requires:       libXi
Requires:       libxkbcommon
Requires:       libxkbcommon-x11
Requires:       mesa-libEGL
Requires:       mesa-libgbm
Requires:       pipewire
Requires:       libseat
Requires:       systemd-libs
Requires:       libwayland-client
Requires:       libwayland-server
Requires:       pam
# Interpreter of the shipped tuna-geoclue-agent-policy (upstream PKGBUILD).
Requires:       python3
# Runa draws with Vulkan: the loader, and Mesa's drivers (lavapipe is the
# software one, for a computer whose graphics card has none). v4l-utils
# (v4l2-ctl) is for Settings' Webcam panel.
Requires:       vulkan-loader
Requires:       mesa-vulkan-drivers
Requires:       v4l-utils
# Extensions' dbus-talk filter, and the screen recorder's gst-launch-1.0
# pipeline (PipeWire source, VP8).
Requires:       xdg-dbus-proxy
Requires:       gstreamer1
Requires:       gstreamer1-plugins-base
Requires:       gstreamer1-plugins-good
Requires:       pipewire-gstreamer
# The former name (tuna-os/tuna-desktop#505), as on every other target.
Provides:       roost

%description
Tuna Desktop (formerly Roost) is a Smithay-based Wayland desktop that aims
at GNOME 51 parity: a supervised compositor with a GNOME-style GTK shell,
optional scrollable tiling and an IBus bridge; login is through GDM. This
package ships the seven session binaries (with the X11 frames client and the
GDM login screen, tuna-greeter, installed inactive), the wayland-sessions
entry, the lock-screen PAM services, the session target, the inactive greeter
and Initial Setup units, the shell's GSettings schema, the Lockdown portal
backend, the image-build GeoClue agent policy helper and a private cursor
fallback, plus
the retained session and PAM bridge for the former `roost` name.

%prep
%autosetup -n tuna-desktop-%{upstream_version}
tar --extract --file %{SOURCE1}
tar --extract --file %{SOURCE2}
mkdir -p .cargo
cat > .cargo/config.toml <<'EOF'
[source.crates-io]
replace-with = "vendored-sources"

[source.vendored-sources]
directory = "vendor"

[source."git+https://github.com/hanthor/jxl-oxide?rev=50092d2"]
git = "https://github.com/hanthor/jxl-oxide"
rev = "50092d2"
replace-with = "vendored-sources"

[net]
offline = true
EOF
# Runa's workspace reads this instead of the root's (the script's
# RUNA_CARGO_CONFIG): it points at the unpacked runa/vendor.
mkdir -p runa/.cargo
cat > runa/.cargo/config.toml <<'EOF'
[source.crates-io]
replace-with = "vendored-sources"

[source.vendored-sources]
directory = "vendor"

[net]
offline = true
EOF

%build
# Every binary reports this from --version; read at compile time.
export TUNA_VERSION=v%{upstream_version}
# The pipewire crate compiles C through cc (libspa-sys), whose LTO bitcode
# loses its symbols at the Rust link; fat LTO objects keep real code beside it.
export CFLAGS="${CFLAGS:-} -ffat-lto-objects"
export CARGO_HOME="$PWD/.cargo-home"
cargo build --release --locked --offline -p tuna-compositor -p tuna-wallpaper-svg -p tuna-shell-host -p tuna-shell-gtk -p tuna-x11-frames -p tuna-greeter
# Runa, a workspace of its own, into a target directory of its own. Cargo reads
# .cargo/config.toml from the current directory, not the manifest's. Runa's
# fat-LTO release profile made rustc die with `signal: 9, SIGKILL` here (run
# 53210553278), so build it with no LTO, 16 codegen units and two jobs.
export CARGO_PROFILE_RELEASE_LTO=off CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16 CARGO_BUILD_JOBS=2
(cd runa && cargo build --release --locked --offline --target-dir ../target/runa)

%install
for b in compositor session shell-gtk ibus-bridge wallpaper-svg x11-frames greeter; do
    install -Dm0755 target/release/tuna-$b %{buildroot}%{_bindir}/tuna-$b
done
install -Dm0755 target/runa/release/runa-tuna %{buildroot}%{_bindir}/runa-tuna
install -Dm0755 target/runa/release/tuna-settings %{buildroot}%{_bindir}/tuna-settings
# Private GNOME 51 scalable cursor fallback.
install -d %{buildroot}%{_datadir}/tuna-desktop/icons
cp -a share/tuna-desktop/icons/. %{buildroot}%{_datadir}/tuna-desktop/icons/
# The shell's Lockdown portal backend and the session's portal preferences.
install -Dm0644 share/xdg-desktop-portal/portals/tuna.portal %{buildroot}%{_datadir}/xdg-desktop-portal/portals/tuna.portal
install -Dm0644 packaging/marlin/tuna-portals.conf %{buildroot}%{_datadir}/xdg-desktop-portal/tuna-portals.conf
# Image-build helper (upstream packaging/arch/PKGBUILD, v1.0.0-beta.3): adds
# the tuna-shell agent to a pristine GeoClue vendor whitelist when an image
# build runs it with TUNA_IMAGE_BUILD=1; never changes live policy.
install -Dm0755 packaging/marlin/tuna-geoclue-agent-policy %{buildroot}%{_libexecdir}/tuna-geoclue-agent-policy
install -Dm0644 share/wayland-sessions/tuna.desktop %{buildroot}%{_datadir}/wayland-sessions/tuna.desktop
install -Dm0644 share/systemd/user/tuna-session.target %{buildroot}%{_prefix}/lib/systemd/user/tuna-session.target
# The GDM login screen (tuna-desktop#1164) and GNOME Initial Setup without
# GNOME Shell (#1430), installed inactive: an image opts in (docs/greeter.md).
install -Dm0644 share/systemd/user/tuna-greeter.service %{buildroot}%{_prefix}/lib/systemd/user/tuna-greeter.service
install -Dm0644 share/greeter/gnome-login.session.conf %{buildroot}%{_datadir}/tuna-desktop/greeter/gnome-login.session.conf
install -Dm0644 share/systemd/user/tuna-initial-setup.service %{buildroot}%{_prefix}/lib/systemd/user/tuna-initial-setup.service
install -Dm0644 share/initial-setup/gnome-initial-setup.conf %{buildroot}%{_datadir}/tuna-desktop/initial-setup/gnome-initial-setup.conf
# The shell's own settings (org.tuna.shell.blur); glib2's file trigger compiles them.
install -Dm0644 share/glib-2.0/schemas/org.tuna.shell.gschema.xml %{buildroot}%{_datadir}/glib-2.0/schemas/org.tuna.shell.gschema.xml
# Lock-screen PAM services (tuna-desktop#62): the compositor's unlock and
# its fingerprint unlock (pam_fprintd).
install -Dm0644 share/pam.d/tuna-lock %{buildroot}%{_sysconfdir}/pam.d/tuna-lock
install -Dm0644 share/pam.d/tuna-lock-fingerprint %{buildroot}%{_sysconfdir}/pam.d/tuna-lock-fingerprint
# Smart-card unlock (pam_sss).
install -Dm0644 share/pam.d/tuna-lock-smartcard %{buildroot}%{_sysconfdir}/pam.d/tuna-lock-smartcard
# The early tray watcher (tuna-shell-gtk), the compositor's SaveRestore
# portal and Tuna's keys in Settings > Keyboard.
install -Dm0644 share/dbus-1/services/org.kde.StatusNotifierWatcher.service %{buildroot}%{_datadir}/dbus-1/services/org.kde.StatusNotifierWatcher.service
install -Dm0644 share/xdg-desktop-portal/portals/tuna-session.portal %{buildroot}%{_datadir}/xdg-desktop-portal/portals/tuna-session.portal
install -Dm0644 share/gnome-control-center/keybindings/50-tuna-shell.xml %{buildroot}%{_datadir}/gnome-control-center/keybindings/50-tuna-shell.xml
# Retained legacy bridge (tuna-desktop#780): the hidden roost.desktop keeps a
# session GDM remembers as "roost" starting Tuna Desktop, and roost-lock
# serves a session started before the upgrade. The roost-* binary links went
# with tuna-desktop#775.
install -Dm0644 share/compat/wayland-sessions/roost.desktop %{buildroot}%{_datadir}/wayland-sessions/roost.desktop
install -Dm0644 share/compat/pam.d/roost-lock %{buildroot}%{_sysconfdir}/pam.d/roost-lock

%if %{with check}
%check
# The recipe's verify smoke, against the built tree: every binary reports
# the upstream tag minus its v, and the session entries launch the
# supervisor.
for b in compositor session shell-gtk ibus-bridge wallpaper-svg x11-frames greeter; do
    v="$(%{buildroot}%{_bindir}/tuna-$b --version)"
    test "${v##* }" = "%{upstream_version}" || { echo "tuna-$b --version reports '$v'" >&2; exit 1; }
done
for b in runa-tuna tuna-settings; do
    test -x %{buildroot}%{_bindir}/$b
    v="$(%{buildroot}%{_bindir}/$b --version)"
    test "${v##* }" = "%{upstream_version}" || { echo "$b --version reports '$v'" >&2; exit 1; }
done
grep -qx 'Exec=tuna-session' %{buildroot}%{_datadir}/wayland-sessions/tuna.desktop
grep -qx 'DesktopNames=Tuna;GNOME;' %{buildroot}%{_datadir}/wayland-sessions/tuna.desktop
grep -qx 'Exec=tuna-session' %{buildroot}%{_datadir}/wayland-sessions/roost.desktop
grep -qx 'NoDisplay=true' %{buildroot}%{_datadir}/wayland-sessions/roost.desktop
%endif

%files
%license LICENSE
%doc docs/nested-session.md
%{_bindir}/tuna-compositor
%{_bindir}/tuna-session
%{_bindir}/tuna-shell-gtk
%{_bindir}/tuna-ibus-bridge
%{_bindir}/tuna-wallpaper-svg
%{_bindir}/tuna-x11-frames
%{_bindir}/tuna-greeter
%{_bindir}/runa-tuna
%{_bindir}/tuna-settings
%{_datadir}/tuna-desktop/icons
%{_datadir}/tuna-desktop/greeter/gnome-login.session.conf
%{_datadir}/tuna-desktop/initial-setup/gnome-initial-setup.conf
%{_datadir}/glib-2.0/schemas/org.tuna.shell.gschema.xml
%{_datadir}/xdg-desktop-portal/portals/tuna.portal
%{_datadir}/xdg-desktop-portal/tuna-portals.conf
%{_datadir}/xdg-desktop-portal/portals/tuna-session.portal
%{_datadir}/dbus-1/services/org.kde.StatusNotifierWatcher.service
%{_datadir}/gnome-control-center/keybindings/50-tuna-shell.xml
%{_libexecdir}/tuna-geoclue-agent-policy
%{_datadir}/wayland-sessions/tuna.desktop
%{_datadir}/wayland-sessions/roost.desktop
%{_prefix}/lib/systemd/user/tuna-session.target
%{_prefix}/lib/systemd/user/tuna-greeter.service
%{_prefix}/lib/systemd/user/tuna-initial-setup.service
%config(noreplace) %{_sysconfdir}/pam.d/tuna-lock
%config(noreplace) %{_sysconfdir}/pam.d/tuna-lock-fingerprint
%config(noreplace) %{_sysconfdir}/pam.d/tuna-lock-smartcard
%config(noreplace) %{_sysconfdir}/pam.d/roost-lock

%changelog
* Fri Jan 01 2027 TunaOS Package Factory <packages@tunaos.org> - 1.0.0~beta.5-2
- Build and ship Runa (runa-tuna, tuna-settings) offline from the
  tuna-desktop-runa-vendor asset; this root's Rust (1.100.1 and up) meets its
  1.99 floor. Requires vulkan-loader, mesa-vulkan-drivers and v4l-utils
  (tuna-os/tunaos-packages#1699)
- Build Runa without LTO, with 16 codegen units and two jobs: its fat-LTO
  profile got rustc SIGKILLed (out of memory) in the canary
* Fri Jan 01 2027 TunaOS Package Factory <packages@tunaos.org> - 1.0.0~beta.5-1
- Tuna Desktop v1.0.0-beta.5 for Hummingbird, with the GTK shell (Runa is not
  packaged yet); drops the tuna-shell-host binary upstream removed and adds
  the smart-card PAM service, the tray watcher activation file, the
  SaveRestore portal and the Settings keybindings
* Sat Dec 05 2026 TunaOS Package Factory <packages@tunaos.org> - 1.0.0~beta.4-1
- Tuna Desktop v1.0.0-beta.4 for Hummingbird; ships tuna-x11-frames, the
  inactive GDM login screen (tuna-greeter) and Initial Setup units, the
  org.tuna.shell schema and the tuna-lock-fingerprint PAM service, as
  upstream's PKGBUILD does
* Sat Nov 14 2026 TunaOS Package Factory <packages@tunaos.org> - 1.0.0~beta.3-1
- Tuna Desktop v1.0.0-beta.3 for Hummingbird; ships the GeoClue agent policy
  helper /usr/libexec/tuna-geoclue-agent-policy as upstream's PKGBUILD does
* Fri Oct 30 2026 TunaOS Package Factory <packages@tunaos.org> - 1.0.0~beta.2-2
- Rebuild without tuna-greeter (tuna-os/tunaos-packages#950)
* Thu Oct 29 2026 TunaOS Package Factory <packages@tunaos.org> - 1.0.0~beta.2-1
- Tuna Desktop v1.0.0-beta.2 for Hummingbird
* Fri Oct 16 2026 TunaOS Package Factory <packages@tunaos.org> - 1.0.0~beta.1-1
- Tuna Desktop v1.0.0-beta.1 for Hummingbird (tuna-os/tunaos-packages#832)
