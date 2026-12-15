# Based on openSUSE:Factory switchboard-plug-datetime 8.1.0:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-datetime/switchboard-plug-datetime.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use Fedora build and runtime providers for the upstream plug.
%global appid io.elementary.settings.datetime
%global source_sha256 18f9fc3f0921cade781a3d08625b7df6217ec74006b214ef6fc0a744d43273c2

Name:           switchboard-plug-datetime
Version:        8.1.0
Release:        1%{?dist}
Summary:        Plug to configure the date and time for the user for Pantheon
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/settings-datetime
Source0:        https://codeload.github.com/elementary/settings-datetime/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1) >= 1.4.0
BuildRequires:  pkgconfig(libical-glib)
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       accountsservice
Requires:       gsettings-desktop-schemas
Requires:       polkit
Requires:       systemd
Recommends:     wingpanel-indicator-datetime

%description
Manage date, time, timezone and clock settings.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-datetime-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/system/libdatetime.so
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.1.0-1
- Package the Date & Time plug for Fedora 44.
