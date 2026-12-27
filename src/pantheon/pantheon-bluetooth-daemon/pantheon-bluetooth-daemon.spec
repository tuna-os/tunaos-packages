Name:           pantheon-bluetooth-daemon
Version:        1.1.0
Release:        1%{?dist}
Summary:        Bluetooth daemon for Pantheon
License:        GPL-3.0-or-later AND LGPL-2.1-or-later
URL:            https://github.com/elementary/bluetooth-daemon
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 d9884ecd92821747f278940b903910ab2e7bcdcbcc364570b19a514149c73906

# Reference packaging: openSUSE Factory 1.1.0
#   https://src.opensuse.org/pool/pantheon-bluetooth-daemon
#   commit 900a9b4fa4664f62a666790e2722102aec44a608676185c558b33e2dd83d91bc
# Fedora 44 changes:
#   - Not in the list of tunaos-packages#1262. It owns the schema that
#     switchboard-plug-bluetooth and switchboard-plug-sharing open, and Fedora
#     44 does not have it.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(granite)
BuildRequires:  pkgconfig(gtk+-3.0)

Requires:       bluez
Requires:       hicolor-icon-theme

%description
Keeps the Bluetooth state, pairs devices and receives files in the Pantheon
session.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n bluetooth-daemon-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.bluetooth

%files -f io.elementary.bluetooth.lang
%license LICENSE
%doc README.md
%{_bindir}/io.elementary.bluetooth
%config(noreplace) %{_sysconfdir}/xdg/autostart/io.elementary.bluetooth.desktop
%{_datadir}/applications/io.elementary.bluetooth.desktop
%{_datadir}/glib-2.0/schemas/io.elementary.bluetooth.gschema.xml
%{_datadir}/icons/hicolor/*/apps/io.elementary.bluetooth.svg
%{_metainfodir}/io.elementary.bluetooth.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 1.1.0-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
