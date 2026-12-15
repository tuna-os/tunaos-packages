# Based on openSUSE:Factory switchboard-plug-onlineaccounts 8.0.2:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-onlineaccounts/switchboard-plug-onlineaccounts.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# The 8.0.2 Meson build uses evolution-data-server, not libaccounts-glib.
%global appid io.elementary.settings.onlineaccounts
%global source_sha256 f0389e1ed119304daa9376eefc406171262fff6e6666f5d1d1b1133377763188

Name:           switchboard-plug-onlineaccounts
Version:        8.0.2
Release:        1%{?dist}
Summary:        Online Accounts plug for Switchboard
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/settings-onlineaccounts
Source0:        https://codeload.github.com/elementary/settings-onlineaccounts/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gcc-c++
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(camel-1.2) >= 3.28
BuildRequires:  pkgconfig(granite-7) >= 7.1.0
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1) >= 1.4.0
BuildRequires:  pkgconfig(libedataserver-1.2) >= 3.45.1
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       evolution-data-server
Requires:       hicolor-icon-theme

%description
Configure email and CalDAV accounts for Pantheon applications.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-onlineaccounts-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license LICENSE
%doc README.md
%{_libdir}/switchboard-3/network/libonlineaccounts.so
%{_datadir}/icons/hicolor/*/apps/%{appid}.svg
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Package the Online Accounts plug for Fedora 44.
