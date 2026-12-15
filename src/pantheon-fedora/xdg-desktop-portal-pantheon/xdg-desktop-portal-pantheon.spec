# Packaging reference: https://gitlab.archlinux.org/archlinux/packaging/packages/xdg-desktop-portal-pantheon/-/blob/main/PKGBUILD (8.2.0-1).
# Fedora: take the 8.3.0 release with upstream ScreenCast fixes; use Fedora's
# user unit directory and D-Bus activation, not a global portal default.
%global source_sha256 cab75a98f82681f726b51b925247dfbf105adf5c86cb5291887fb5e0279f6cc1

Name:           xdg-desktop-portal-pantheon
Version:        8.3.0
Release:        1%{?dist}
Summary:        Desktop portal backend for Pantheon
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/portals
Source0:        %{url}/archive/refs/tags/%{version}.tar.gz#/portals-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  systemd-rpm-macros
BuildRequires:  vala
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(gtk4-wayland)
BuildRequires:  pkgconfig(gtk4-x11)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(pantheon-wayland-1)
BuildRequires:  pkgconfig(systemd)
BuildRequires:  pkgconfig(x11)
Requires:       accountsservice
Requires:       xdg-desktop-portal

%description
Pantheon's backend for XDG desktop portals, including screenshot, screencast,
wallpaper and access dialogs.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum -c -
%autosetup -n portals-%{version}

%build
%meson -Dsystemduserunitdir=%{_userunitdir}
%meson_build

%install
%meson_install
%find_lang %{name}

%files -f %{name}.lang
%license COPYING
%doc README.md
%{_libexecdir}/%{name}
%{_datadir}/dbus-1/services/org.freedesktop.impl.portal.desktop.pantheon.service
%{_datadir}/glib-2.0/schemas/%{name}.gschema.xml
%{_datadir}/metainfo/io.elementary.portals.metainfo.xml
%{_datadir}/xdg-desktop-portal/portals/pantheon.portal
%{_userunitdir}/%{name}.service

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.3.0-1
- Package the Pantheon desktop portal for Fedora 44.
