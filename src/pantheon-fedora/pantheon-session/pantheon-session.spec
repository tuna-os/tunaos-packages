# Packaging references: https://src.opensuse.org/pool/pantheon-session (8.0.1, f9a2172)
# and https://gitlab.archlinux.org/archlinux/packaging/packages/pantheon-session/-/blob/main/PKGBUILD (8.1.0-2).
# Fedora: use 9.0.0's native GNOME 49+ units instead of copying old autostarts.
# Keep Gala as the Wayland compositor, scope its shell-client config to its
# Wayland unit, and use Fedora's existing Bluetooth/settings autostarts.
%global source_sha256 5c8111ae0e03d762681815accb4695433223c19bb6716a9a422e556007c1a4b3
%global session_unit gnome-session@pantheon-wayland.target.d
%global gala_unit io.elementary.gala@wayland.service.d

Name:           pantheon-session
Version:        9.0.0
Release:        1%{?dist}
Summary:        Pantheon Wayland desktop session
License:        GPL-3.0-only
URL:            https://github.com/elementary/session-settings
Source0:        %{url}/archive/refs/tags/%{version}.tar.gz#/session-settings-%{version}.tar.gz
Source1:        io.elementary.desktop.wm.shell
Source2:        pantheon-gala.conf
BuildArch:      noarch

BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  systemd-rpm-macros
BuildRequires:  pkgconfig(gnome-settings-daemon) >= 49
BuildRequires:  pkgconfig(systemd)
Requires:       elementary-settings-daemon
Requires:       gala-wayland
Requires:       gcr
Requires:       gnome-keyring
Requires:       gnome-session >= 49
Requires:       gnome-settings-daemon >= 49
Requires:       pantheon-agent-polkit
Requires:       pantheon-applications-menu
Requires:       pantheon-bluetooth-daemon
Requires:       pantheon-default-settings
Requires:       pantheon-dock
Requires:       pantheon-quick-settings
Requires:       wingpanel
Recommends:     orca
Recommends:     xdg-user-dirs-gtk

%description
Registers the Pantheon Wayland session with display managers and configures
GNOME Session to start Gala and the Pantheon desktop components.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum -c -
%autosetup -n session-settings-%{version}
# Fedora's GSD omits its Wacom unit. Bluetooth and Settings use XDG autostart
# here. The upstream parental controls service remains optional (Wants=).
sed -i -e "/^    'org\.gnome\.SettingsDaemon\.Wacom',/d" \
    -e "/^    'io\.elementary\.bluetooth',/d" \
    -e "/^    'io\.elementary\.settings-daemon',/d" meson.build
# No X11 fallback is built. Label the selectable session as Pantheon.
sed -i '/^FallbackSession=/d' session/pantheon-wayland.session.in
sed -i 's/^Name=Secure Session$/Name=Pantheon (Wayland)/' wayland-sessions/pantheon-wayland.desktop.in

%build
%meson -Dx11=false -Dmimeapps-list=false -Dsystemduserunitdir=%{_userunitdir}
%meson_build

%install
%meson_install
install -Dpm0644 %{SOURCE1} %{buildroot}%{_datadir}/%{name}/xdg/io.elementary.desktop.wm.shell
install -Dpm0644 %{SOURCE2} %{buildroot}%{_userunitdir}/%{gala_unit}/pantheon.conf

%files
%license LICENSE
%doc README.md
%dir %{_datadir}/gnome-session/sessions
%{_datadir}/gnome-session/sessions/pantheon-wayland.session
%dir %{_datadir}/wayland-sessions
%{_datadir}/wayland-sessions/pantheon-wayland.desktop
%{_datadir}/%{name}/
%{_userunitdir}/%{session_unit}/
%{_userunitdir}/%{gala_unit}/

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 9.0.0-1
- Register the Pantheon Wayland session on Fedora 44.
