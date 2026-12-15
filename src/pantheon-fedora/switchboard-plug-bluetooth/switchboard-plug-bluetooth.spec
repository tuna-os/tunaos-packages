# Based on openSUSE:Factory switchboard-plug-bluetooth 8.0.2:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-bluetooth/switchboard-plug-bluetooth.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use Fedora build and runtime providers for the upstream plug.
%global appid io.elementary.settings.bluetooth
%global source_sha256 518424aea186699ad20f3a8eb032254b571d46d5989249ab6ef4abaf7a935ab9

Name:           switchboard-plug-bluetooth
Version:        8.0.2
Release:        1%{?dist}
Summary:        Switchboard Bluetooth Plug for Pantheon
License:        GPL-3.0-or-later AND LGPL-3.0-or-later
URL:            https://github.com/elementary/settings-bluetooth
Source0:        https://codeload.github.com/elementary/settings-bluetooth/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(granite-7) >= 7.4.0
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1) >= 1.4.0
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       bluez
Requires:       pantheon-bluetooth-daemon
Requires:       wingpanel-indicator-bluetooth

%description
Discover, pair and manage Bluetooth devices.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-bluetooth-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/network/libbluetooth.so
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Package the Bluetooth plug for Fedora 44.
