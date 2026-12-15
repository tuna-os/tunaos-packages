# Packaging reference: https://gitlab.archlinux.org/archlinux/packaging/packages/pantheon-applications-menu/-/blob/main/PKGBUILD (8.0.4-2).
# Fedora: build the GTK 3 release without Arch's GTK 4 port so it loads in
# Wingpanel 8; retain Arch's disabled Zeitgeist integration.
%global appid io.elementary.wingpanel.applications-menu
%global source_sha256 ccda2067e1e3445c6eb844776cb796387ac1bcba7ca3c6a2deb9b5ffb48f5622
%global __provides_exclude_from ^%{_libdir}/wingpanel/.*\\.so$

Name:           pantheon-applications-menu
Version:        8.0.4
Release:        1%{?dist}
Summary:        Applications menu for Pantheon
License:        GPL-3.0-only
URL:            https://github.com/elementary/applications-menu
Source0:        %{url}/archive/refs/tags/%{version}.tar.gz#/applications-menu-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gee-0.8)
BuildRequires:  pkgconfig(gio-unix-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(granite) >= 6.1.0
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(json-glib-1.0)
BuildRequires:  pkgconfig(libhandy-1) >= 0.83.0
BuildRequires:  pkgconfig(switchboard-3)
BuildRequires:  (pkgconfig(wingpanel) >= 8 with pkgconfig(wingpanel) < 9)
Requires:       wingpanel%{?_isa}

%description
Pantheon's searchable applications launcher, loaded as a Wingpanel module.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum -c -
%autosetup -n applications-menu-%{version}

%build
%meson -Dwith-zeitgeist=false
%meson_build

%install
%meson_install
%find_lang slingshot

%files -f slingshot.lang
%license COPYING
%doc README.md
%{_libdir}/wingpanel/libslingshot.so
%dir %{_libdir}/%{appid}
%{_libdir}/%{appid}/switchboard-plugin
%{_datadir}/glib-2.0/schemas/io.elementary.desktop.wingpanel.applications-menu.gschema.xml
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.4-1
- Package the Pantheon applications menu for Fedora 44.
