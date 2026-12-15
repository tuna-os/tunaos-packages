# Packaging reference: https://src.opensuse.org/pool/wingpanel-indicator-power/src/commit/befd897
# Fedora 44: keep the GTK3 plugin, use the Wingpanel-owned plugin directory,
# bundle translations, and declare Fedora's D-Bus service dependencies.
%global __provides_exclude_from ^%{_libdir}/wingpanel/.*\\.so$
%global appid io.elementary.wingpanel.power
%global source_sha256 b5ce3e2243c2efc0519c075c7a99c627f9381d9d310e1a936eb7666e6e815d00

Name:           wingpanel-indicator-power
Version:        8.0.2
Release:        1%{?dist}
Summary:        Power indicator for Wingpanel
License:        GPL-3.0-or-later AND GPL-2.0-or-later
URL:            https://github.com/elementary/panel-power
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz

BuildRequires:  coreutils
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  libappstream-glib
BuildRequires:  meson >= 0.58.0
BuildRequires:  vala
BuildRequires:  pkgconfig(gee-0.8)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gmodule-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite) >= 6.0.0
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libgtop-2.0)
BuildRequires:  pkgconfig(libnotify)
BuildRequires:  pkgconfig(libudev)
BuildRequires:  pkgconfig(wingpanel) >= 8.0.4

Requires:       gnome-settings-daemon
Requires:       gsettings-desktop-schemas
Requires:       upower
Requires:       wingpanel%{?_isa}
Recommends:     gnome-power-manager
Recommends:     ppd-service

%description
A Wingpanel indicator for battery status, brightness and power profiles.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum --check --strict
%autosetup -n panel-power-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang power-indicator
# Fedora's AppStream validator rejects stock icons on addons.
sed -i '/icon type="stock"/d' %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml

%check
appstream-util validate-relax --nonet %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml

%files -f power-indicator.lang
%license COPYING
%doc README.md
%{_libdir}/wingpanel/libpower.so
%{_datadir}/glib-2.0/schemas/io.elementary.desktop.wingpanel.power.gschema.xml
%{_metainfodir}/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Package the Power indicator for Fedora 44.
