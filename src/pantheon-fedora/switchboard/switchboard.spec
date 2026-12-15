# Based on openSUSE Factory switchboard 8.0.3:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard/switchboard.spec
# Fedora keeps the ABI library with the application, owns the common plug
# directories here, and uses RPM file triggers and a single translation list.
%global appid io.elementary.settings
%global abi 3
%global source_sha256 cc41024b918cfcd0bd89b3c72e079ff12804cebefbaf34d5adb84191531ee7d1

Name:           switchboard
Version:        8.0.3
Release:        1%{?dist}
Summary:        Modular desktop settings hub for Pantheon
License:        GPL-2.0-or-later AND LGPL-2.1-or-later
URL:            https://github.com/elementary/settings
Source0:        https://codeload.github.com/elementary/settings/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  desktop-file-utils
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson >= 0.57.0
BuildRequires:  pkgconf-pkg-config
BuildRequires:  sassc
BuildRequires:  vala
BuildRequires:  pkgconfig(gee-0.8)
BuildRequires:  pkgconfig(gio-unix-2.0)
BuildRequires:  pkgconfig(gmodule-2.0)
BuildRequires:  pkgconfig(granite-7) >= 7.0.0
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1) >= 1.4
Requires:       dconf
Requires:       hicolor-icon-theme

%description
Switchboard is the Pantheon system settings hub. Individual settings pages
are supplied by separately installed plugs.

%package devel
Summary:        Development files for Switchboard plugs
Requires:       %{name}%{?_isa} = %{version}-%{release}

%description devel
Headers, Vala bindings and pkg-config metadata for the Switchboard plug API.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-%{version}

%build
%meson
%meson_build

%install
%meson_install
desktop-file-validate %{buildroot}%{_datadir}/applications/%{appid}.desktop
mkdir -p %{buildroot}%{_libdir}/switchboard-%{abi}/{hardware,network,personal,system}
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_bindir}/%{appid}
%{_libdir}/libswitchboard-%{abi}.so.*
%dir %{_libdir}/switchboard-%{abi}
%dir %{_libdir}/switchboard-%{abi}/{hardware,network,personal,system}
%{_datadir}/applications/%{appid}.desktop
%{_datadir}/dbus-1/services/%{appid}.service
%{_datadir}/glib-2.0/schemas/%{appid}.gschema.xml
%{_datadir}/icons/hicolor/*/apps/%{appid}.svg
%{_datadir}/metainfo/%{appid}.appdata.xml

%files devel
%{_includedir}/switchboard-%{abi}/
%{_libdir}/libswitchboard-%{abi}.so
%{_libdir}/pkgconfig/switchboard-%{abi}.pc
%{_datadir}/vala/vapi/switchboard-%{abi}.deps
%{_datadir}/vala/vapi/switchboard-%{abi}.vapi

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.3-1
- Package Switchboard and its GTK 4 plug SDK for Fedora 44.
