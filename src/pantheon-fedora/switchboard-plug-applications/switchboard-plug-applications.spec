# Based on openSUSE:Factory switchboard-plug-applications 8.3.0:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-applications/switchboard-plug-applications.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use Fedora build and runtime providers for the upstream plug.
%global appid io.elementary.settings.applications
%global source_sha256 5797e717ec6fb64112c1e2e126001959cd902f0001943dba1b89787f082377c7

Name:           switchboard-plug-applications
Version:        8.3.0
Release:        1%{?dist}
Summary:        Application configuration management
License:        GPL-3.0-or-later AND LGPL-3.0-or-later
URL:            https://github.com/elementary/settings-applications
Source0:        https://codeload.github.com/elementary/settings-applications/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(flatpak) >= 1.1.2
BuildRequires:  pkgconfig(granite-7) >= 7.6.0
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1) >= 1.4
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       flatpak
Requires:       hicolor-icon-theme
Requires:       xdg-desktop-portal

%description
Default applications, startup applications and Flatpak permissions.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-applications-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/personal/libapplications.so
%{_datadir}/metainfo/%{appid}.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/%{appid}.svg

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.3.0-1
- Package the Applications plug for Fedora 44.
