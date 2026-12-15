# Based on openSUSE:Factory switchboard-plug-wacom 8.0.2:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-wacom/switchboard-plug-wacom.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use Fedora build and runtime providers for the upstream plug.
%global appid io.elementary.settings.wacom
%global source_sha256 f1dde0f746103bd1c2665ef2ef779b332c530e8cb897fd20d045ea8e473d5248

Name:           switchboard-plug-wacom
Version:        8.0.2
Release:        1%{?dist}
Summary:        Manage drawing tablets and Wacom devices
License:        GPL-2.0-or-later
URL:            https://github.com/elementary/settings-wacom
Source0:        https://codeload.github.com/elementary/settings-wacom/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(gtk4-wayland)
BuildRequires:  pkgconfig(gtk4-x11)
BuildRequires:  pkgconfig(gudev-1.0)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(libwacom)
BuildRequires:  pkgconfig(switchboard-3)
BuildRequires:  pkgconfig(x11)
BuildRequires:  pkgconfig(xi)
Requires:       switchboard%{?_isa}
Requires:       gsettings-desktop-schemas

%description
Configure drawing tablets and stylus settings.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-wacom-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libwacom.so
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Package the Wacom plug for Fedora 44.
