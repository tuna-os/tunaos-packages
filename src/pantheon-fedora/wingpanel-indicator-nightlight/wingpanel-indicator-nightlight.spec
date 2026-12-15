# Packaging reference: https://src.opensuse.org/pool/wingpanel-indicator-nightlight/src/commit/0151c78
# Fedora 44: keep the GTK3 plugin, use the Wingpanel-owned plugin directory,
# bundle translations, and require GNOME Settings Daemon for Night Light.
%global __provides_exclude_from ^%{_libdir}/wingpanel/.*\\.so$
%global appid io.elementary.wingpanel.nightlight
%global source_sha256 409d4f693cd86fa4bf06377ff2609df6b4c6fd07e40fc4e03af9450dcde58c57

Name:           wingpanel-indicator-nightlight
Version:        2.1.3
Release:        1%{?dist}
Summary:        Night Light indicator for Wingpanel
License:        GPL-2.0-or-later
URL:            https://github.com/elementary/panel-nightlight
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz

BuildRequires:  coreutils
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  libappstream-glib
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gmodule-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite) >= 6.0.0
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(wingpanel) >= 8.0.4

Requires:       gnome-settings-daemon
Requires:       wingpanel%{?_isa}

%description
A Wingpanel indicator that shows Night Light status and lets users snooze it.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum --check --strict
%autosetup -n panel-nightlight-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang nightlight-indicator
# Fedora's AppStream validator rejects stock icons on addons.
sed -i '/icon type="stock"/d' %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml

%check
appstream-util validate-relax --nonet %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml

%files -f nightlight-indicator.lang
%license COPYING
%doc README.md
%{_libdir}/wingpanel/libnightlight.so
%{_metainfodir}/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 2.1.3-1
- Package the Night Light indicator for Fedora 44.
