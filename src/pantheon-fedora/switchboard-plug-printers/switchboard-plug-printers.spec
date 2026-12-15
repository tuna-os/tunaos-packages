# Based on openSUSE:Factory switchboard-plug-printers 8.0.2:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-printers/switchboard-plug-printers.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use Fedora build and runtime providers for the upstream plug.
%global appid io.elementary.settings.printers
%global source_sha256 248c08451f533d6492fce7297de44ccff2bb7bfe4566546c87393a865bffc3e3

Name:           switchboard-plug-printers
Version:        8.0.2
Release:        1%{?dist}
Summary:        Printers plug for Switchboard
License:        LGPL-3.0-or-later
URL:            https://github.com/elementary/settings-printers
Source0:        https://codeload.github.com/elementary/settings-printers/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  cups-devel
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(granite-7) >= 7.4.0
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1) >= 1.4
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       cups
Requires:       cups-pk-helper

%description
Manage CUPS printers and print jobs.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-printers-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/lib%{appid}.so
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Package the Printers plug for Fedora 44.
