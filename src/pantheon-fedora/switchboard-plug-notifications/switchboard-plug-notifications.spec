# Based on openSUSE:Factory switchboard-plug-notifications 8.0.1:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-notifications/switchboard-plug-notifications.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use Fedora build and runtime providers for the upstream plug.
%global appid io.elementary.settings.notifications
%global source_sha256 ad3cf69f9a55f185ec6af192790608e9c4c6b2921b248158f9bd2bc41015cedb

Name:           switchboard-plug-notifications
Version:        8.0.1
Release:        1%{?dist}
Summary:        Switchboard Notifications Plug for Pantheon
License:        GPL-2.0-or-later
URL:            https://github.com/elementary/settings-notifications
Source0:        https://codeload.github.com/elementary/settings-notifications/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1) >= 1.4
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       elementary-notifications
Requires:       gala

%description
Manage per-application notifications and Do Not Disturb.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-notifications-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/personal/libnotifications.so
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.1-1
- Package the Notifications plug for Fedora 44.
