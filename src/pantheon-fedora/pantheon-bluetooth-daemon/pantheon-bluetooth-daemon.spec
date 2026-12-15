# Packaging reference: https://src.opensuse.org/pool/pantheon-bluetooth-daemon (1.1.0, 900a9b4).
# Fedora: use the standard XDG autostart path and Fedora's split BlueZ OBEX
# provider; let hicolor own its icon directories.
%global appid io.elementary.bluetooth
%global source_sha256 d9884ecd92821747f278940b903910ab2e7bcdcbcc364570b19a514149c73906

Name:           pantheon-bluetooth-daemon
Version:        1.1.0
Release:        1%{?dist}
Summary:        Bluetooth file transfers for Pantheon
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/bluetooth-daemon
Source0:        %{url}/archive/refs/tags/%{version}.tar.gz#/bluetooth-daemon-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(granite)
BuildRequires:  pkgconfig(gtk+-3.0)
Requires:       bluez
Requires:       bluez-obexd
Requires:       hicolor-icon-theme

%description
Pantheon's Bluetooth daemon lets users send and receive files over Bluetooth.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum -c -
%autosetup -n bluetooth-daemon-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license LICENSE
%doc README.md
%config(noreplace) %{_sysconfdir}/xdg/autostart/%{appid}.desktop
%{_bindir}/%{appid}
%{_datadir}/applications/%{appid}.desktop
%{_datadir}/glib-2.0/schemas/%{appid}.gschema.xml
%{_datadir}/icons/hicolor/*/apps/%{appid}.svg
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 1.1.0-1
- Package Pantheon Bluetooth file transfers for Fedora 44.
