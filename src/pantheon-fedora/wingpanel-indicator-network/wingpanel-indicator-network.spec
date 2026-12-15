# Packaging reference: https://gitlab.archlinux.org/archlinux/packaging/packages/wingpanel-indicator-network/-/blob/6c8c259/PKGBUILD
# Fedora 44 keeps the GTK3 release (without Arch's GTK4 cherry-picks) for the
# wingpanel ABI; use Fedora's plugin layout and bundle the translations.
%global __provides_exclude_from ^%{_libdir}/wingpanel/.*\\.so$
%global appid io.elementary.wingpanel.network
%global source_sha256 6602e54b1da3e7592a648861adc196f01b8b23d88451485bbb9a2f06a9db3223

Name:           wingpanel-indicator-network
Version:        8.0.1
Release:        1%{?dist}
Summary:        Network indicator for Wingpanel
License:        GPL-3.0-or-later AND LGPL-2.1-or-later
URL:            https://github.com/elementary/panel-network
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz

BuildRequires:  coreutils
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  libappstream-glib
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gio-2.0) >= 2.74
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gmodule-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite)
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libnm) >= 1.24
BuildRequires:  pkgconfig(libnma)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(wingpanel) >= 8.0.4

Requires:       NetworkManager
Requires:       polkit
Requires:       wingpanel%{?_isa}
Recommends:     NetworkManager-wifi

%description
A Wingpanel indicator for NetworkManager connections and airplane mode.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum --check --strict
%autosetup -n panel-network-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang network-indicator
# Fedora's AppStream validator rejects stock icons on addons.
sed -i '/icon type="stock"/d' %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml

%check
appstream-util validate-relax --nonet %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml

%files -f network-indicator.lang
%license COPYING
%doc README.md
%{_libdir}/wingpanel/libnetwork.so
%{_metainfodir}/%{appid}.metainfo.xml
%{_datadir}/polkit-1/actions/%{appid}.policy

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.1-1
- Package the Network indicator for Fedora 44.
