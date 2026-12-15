# Based on openSUSE:Factory switchboard-plug-network 8.2.0:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-network/switchboard-plug-network.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use Fedora GObject Introspection and vapigen to build the NMA4 Vala bindings.
%global appid io.elementary.settings.network
%global source_sha256 580bf82039f60689db711c46d87cc9d858791d44333450e773f9d3ae474e8ef2

Name:           switchboard-plug-network
Version:        8.2.0
Release:        1%{?dist}
Summary:        Switchboard Network Plug for Pantheon
License:        GPL-3.0-or-later AND LGPL-2.1-or-later
URL:            https://github.com/elementary/settings-network
Source0:        https://codeload.github.com/elementary/settings-network/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(gobject-introspection-1.0)
BuildRequires:  pkgconfig(granite-7) >= 7.4.0
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1) >= 1.4
BuildRequires:  pkgconfig(libnm) >= 1.24
BuildRequires:  pkgconfig(libnma-gtk4)
BuildRequires:  pkgconfig(switchboard-3)
BuildRequires:  pkgconfig(vapigen)
Requires:       switchboard%{?_isa}
Requires:       gsettings-desktop-schemas
Requires:       NetworkManager
Requires:       nm-connection-editor
Requires:       polkit

%description
Manage NetworkManager connections, VPNs and proxy settings.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-network-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/network/libnetwork.so
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.2.0-1
- Package the Network plug for Fedora 44.
