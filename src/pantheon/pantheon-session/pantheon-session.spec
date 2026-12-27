Name:           pantheon-session
Version:        9.0.0
Release:        1%{?dist}
Summary:        Pantheon session files
License:        GPL-2.0-or-later
URL:            https://github.com/elementary/session-settings
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 5c8111ae0e03d762681815accb4695433223c19bb6716a9a422e556007c1a4b3

# Reference packaging: openSUSE Factory 8.0.1
#   https://src.opensuse.org/pool/pantheon-session
#   commit f9a2172e601fb689f3ed78c20dcf199ce5d2c6118380fa9d6c0b4300a8f893ca
# Fedora 44 changes:
#   - 9.0.0, not the 8.x or 9.1.0 release: 8.x copies autostart files that
#     gnome-settings-daemon 49 and later do not have, and 9.1.0 requires a
#     systemd unit of gala 9. Fedora 44 has gnome-settings-daemon 50 and gala
#     8.
#   - No X11 session: mutter 50 has no X11 backend.
#   - The fallback session is gnome, not icewm.
#   - Requires the parts without which the session does not start or is not
#     usable. The drop-in only Wants gnome-keyring, orca, the Bluetooth daemon
#     and the parental controls, so they are weak dependencies or left to the
#     image.

BuildArch:      noarch

BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  systemd-rpm-macros
BuildRequires:  pkgconfig(gnome-settings-daemon)
BuildRequires:  pkgconfig(systemd)

Requires:       elementary-notifications
Requires:       elementary-settings-daemon
Requires:       gala-wayland
Requires:       gnome-session
Requires:       gnome-settings-daemon
Requires:       pantheon-agent-polkit
Requires:       pantheon-default-settings
Requires:       pantheon-quick-settings
Requires:       wingpanel
Recommends:     gnome-keyring
Recommends:     pantheon-bluetooth-daemon
Recommends:     switchboard

%description
The Pantheon Wayland session: its display manager entry, its gnome-session
definition, its systemd drop-in and its default applications.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n session-settings-%{version}

%build
%meson \
  -Dfallback-session=gnome -Dmimeapps-list=true -Dsystemd=true -Dx11=false
%meson_build

%install
%meson_install

%files
%license LICENSE
%doc README.md
%{_datadir}/applications/pantheon-mimeapps.list
%{_datadir}/gnome-session/sessions/pantheon-wayland.session
%{_datadir}/wayland-sessions/pantheon-wayland.desktop
%dir %{_userunitdir}/gnome-session@pantheon-wayland.target.d
%{_userunitdir}/gnome-session@pantheon-wayland.target.d/session.conf

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 9.0.0-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
