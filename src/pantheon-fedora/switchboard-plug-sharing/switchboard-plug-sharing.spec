# Based on openSUSE:Factory switchboard-plug-sharing 8.0.3:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-sharing/switchboard-plug-sharing.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use Fedora build and runtime providers for the upstream plug.
%global appid io.elementary.settings.sharing
%global source_sha256 39b0f6773844f531577e0dfdf6d47466136bf4eb9e9ce2ed5338874fb1b5ecbf

Name:           switchboard-plug-sharing
Version:        8.0.3
Release:        1%{?dist}
Summary:        Configure the sharing of system services
License:        GPL-2.0-or-later
URL:            https://github.com/elementary/settings-sharing
Source0:        https://codeload.github.com/elementary/settings-sharing/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4) >= 4.10
BuildRequires:  pkgconfig(libadwaita-1) >= 1.4
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       gnome-settings-daemon
Requires:       pantheon-bluetooth-daemon
Requires:       rygel

%description
Configure Bluetooth receiving and media sharing.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-sharing-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/network/lib%{appid}.so
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.3-1
- Package the Sharing plug for Fedora 44.
