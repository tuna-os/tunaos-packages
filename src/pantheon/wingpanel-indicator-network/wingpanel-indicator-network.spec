Name:           wingpanel-indicator-network
Version:        8.0.1
Release:        1%{?dist}
Summary:        Network Indicator for wingpanel
License:        LGPL-2.1-or-later AND GPL-2.0-or-later AND GPL-3.0-or-later
URL:            https://github.com/elementary/wingpanel-indicator-network
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 6602e54b1da3e7592a648861adc196f01b8b23d88451485bbb9a2f06a9db3223

# Reference packaging: Arch Linux 8.0.1-3
#   https://gitlab.archlinux.org/archlinux/packaging/packages/wingpanel-indicator-network
#   commit 6c8c25990f7ce9d48e4a79c656954f2a28dfe5c0
# Fedora 44 changes:
#   - The wingpanel 8 release: Fedora 44 has the GTK 3 wingpanel 8 API, and
#     upstream main needs wingpanel 9.
#   - Requires NetworkManager, whose D-Bus service the indicator controls.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(gobject-introspection-1.0)
BuildRequires:  pkgconfig(granite)
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libnm)
BuildRequires:  pkgconfig(libnma)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(wingpanel)

Requires:       wingpanel%{?_isa}
Requires:       NetworkManager

%description
Shows the network state in wingpanel and connects to wired, wireless and VPN
networks.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n panel-network-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang network-indicator

%files -f network-indicator.lang
%license COPYING
%doc README.md
%{_libdir}/wingpanel/libnetwork.so
%{_metainfodir}/io.elementary.wingpanel.network.metainfo.xml
%{_datadir}/polkit-1/actions/io.elementary.wingpanel.network.policy

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.1-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
