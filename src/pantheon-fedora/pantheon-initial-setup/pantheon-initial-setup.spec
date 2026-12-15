# Packaging reference: https://gitlab.archlinux.org/archlinux/packaging/packages/pantheon-initial-setup/-/blob/main/PKGBUILD (8.0.1-2, ac9580f).
# Fedora: use glibc's locale catalog in place of Ubuntu language-tools. The
# unprivileged greeter launches setup and uses upstream's narrowly scoped
# polkit rule to create the first user; do not launch it via pkexec.
%global appid io.elementary.initial-setup
%global source_sha256 c380bafb4415ff0b04b892f3a3eb74c9c4c629c650debceaae553ed2f71b458d

Name:           pantheon-initial-setup
Version:        8.0.1
Release:        1%{?dist}
Summary:        First-user setup for Pantheon
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/initial-setup
Source0:        %{url}/archive/refs/tags/%{version}.tar.gz#/initial-setup-%{version}.tar.gz
Patch0:         use-glibc-locales.patch

BuildRequires:  desktop-file-utils
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(gee-0.8)
BuildRequires:  pkgconfig(glib-2.0) >= 2.74
BuildRequires:  pkgconfig(granite-7) >= 7.4.0
BuildRequires:  pkgconfig(gtk4) >= 4.14
BuildRequires:  pkgconfig(gtk4-wayland)
BuildRequires:  pkgconfig(gtk4-x11)
BuildRequires:  pkgconfig(iso-codes)
BuildRequires:  pkgconfig(json-glib-1.0)
BuildRequires:  pkgconfig(libadwaita-1) >= 1.4.0
BuildRequires:  pkgconfig(pantheon-wayland-1)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(pwquality)
BuildRequires:  pkgconfig(x11)
BuildRequires:  pkgconfig(xkbregistry)
Requires:       /usr/bin/locale
Requires:       accountsservice
Requires:       gnome-settings-daemon
Requires:       hicolor-icon-theme
Requires:       iso-codes
Requires:       pantheon-default-settings
Requires:       polkit

%description
Creates the first user account and configures language, keyboard and hostname
when started by the Pantheon LightDM greeter.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum -c -
%autosetup -n initial-setup-%{version} -p1
sed -i 's/^Exec=pkexec /Exec=/' data/initial-setup.desktop.in

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_bindir}/%{appid}
%{_datadir}/applications/%{appid}.desktop
%{_datadir}/icons/hicolor/*/apps/%{appid}.svg
%{_datadir}/metainfo/%{appid}.metainfo.xml
%{_datadir}/polkit-1/rules.d/%{appid}.rules

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.1-1
- Package Pantheon Initial Setup for Fedora 44.
