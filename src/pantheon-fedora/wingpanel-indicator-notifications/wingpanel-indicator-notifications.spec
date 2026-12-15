# Packaging reference: https://src.opensuse.org/pool/wingpanel-indicator-notifications/src/commit/7f9c51b
# Fedora 44: keep the GTK3 plugin, use the Wingpanel-owned plugin directory,
# bundle translations, and require Fedora's elementary notification server.
%global __provides_exclude_from ^%{_libdir}/wingpanel/.*\\.so$
%global appid io.elementary.wingpanel.notifications
%global source_sha256 be67c607bc2cba244c7fdb2be617b6a1dc12498a5e4615f50cedb7a801b17640

Name:           wingpanel-indicator-notifications
Version:        7.1.1
Release:        1%{?dist}
Summary:        Notifications indicator for Wingpanel
License:        LGPL-2.1-or-later AND GPL-3.0-or-later
URL:            https://github.com/elementary/panel-notifications
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz

BuildRequires:  coreutils
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  libappstream-glib
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gdk-pixbuf-2.0)
BuildRequires:  pkgconfig(gee-0.8)
BuildRequires:  pkgconfig(gio-unix-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gmodule-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite) >= 6.0.0
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libhandy-1)
BuildRequires:  pkgconfig(wingpanel) >= 8.0.4

# The indicator shares the server's notification settings and D-Bus actions.
Requires:       elementary-notifications
Requires:       wingpanel%{?_isa}

%description
A Wingpanel indicator for missed notifications and Do Not Disturb.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum --check --strict
%autosetup -n panel-notifications-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang notifications-indicator
# Fedora's AppStream validator rejects stock icons on addons.
sed -i '/icon type="stock"/d' %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml

%check
appstream-util validate-relax --nonet %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml

%files -f notifications-indicator.lang
%license COPYING
%doc README.md
%{_libdir}/wingpanel/libnotifications.so
%{_datadir}/glib-2.0/schemas/%{appid}.gschema.xml
%{_metainfodir}/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 7.1.1-1
- Package the Notifications indicator for Fedora 44.
