# Based on openSUSE:Factory switchboard-plug-about 8.2.3:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-about/switchboard-plug-about.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Require Fedora providers for the settings, firmware and PackageKit services.
%global appid io.elementary.settings.system
%global source_sha256 cb89517e7e00b42ccbe42df0b4122438e5751b5bfdfe155c84c2c2fb51528c3f

Name:           switchboard-plug-about
Version:        8.2.3
Release:        1%{?dist}
Summary:        Switchboard plug to show system information
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/settings-system
Source0:        https://codeload.github.com/elementary/settings-system/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(appstream) >= 1.0
BuildRequires:  pkgconfig(fwupd)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(gudev-1.0)
BuildRequires:  pkgconfig(json-glib-1.0)
BuildRequires:  pkgconfig(libgtop-2.0)
BuildRequires:  pkgconfig(libsoup-3.0)
BuildRequires:  pkgconfig(packagekit-glib2)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(switchboard-3)
BuildRequires:  pkgconfig(udisks2)
Requires:       switchboard%{?_isa}
Requires:       elementary-settings-daemon
Requires:       fwupd
Requires:       PackageKit
Requires:       polkit
Requires:       udisks2
Recommends:     switcheroo-control

%description
System information, updates, firmware and driver settings.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-system-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libsystem.so
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.2.3-1
- Package the About plug for Fedora 44.
