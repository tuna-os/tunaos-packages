# Packaging: https://src.fedoraproject.org/rpms/wingpanel/blob/3584924/f/wingpanel.spec
# Keep the Fedora 44 GTK 3 indicator ABI and snapshot. Fedora's build needs
# libmutter-17, but only libmutter-18 is available. Backport the upstream
# Mutter 50 support from elementary/wingpanel#679 without the GTK 4 port.
%global appname io.elementary.wingpanel
%global commit cd4852e3a28fa5b14dc2ea88810a4754d7e1d226
%global mutter50 8bc5eeb8f97c436494f744211046992d83a5e0b4

Name:           wingpanel
Version:        8.0.4^20260127.gitcd4852e
Release:        2%{?dist}
Summary:        Pantheon top panel
License:        GPL-3.0-or-later AND GPL-2.0-or-later AND LGPL-2.1-or-later
URL:            https://github.com/elementary/wingpanel
Source0:        %{url}/archive/%{commit}/wingpanel-cd4852e.tar.gz
Source1:        %{url}/commit/%{mutter50}.patch

BuildRequires:  desktop-file-utils
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  git-core
BuildRequires:  libappstream-glib
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gala) >= 8.3.0
BuildRequires:  pkgconfig(gdk-wayland-3.0)
BuildRequires:  pkgconfig(gdk-x11-3.0)
BuildRequires:  pkgconfig(gee-0.8)
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(gio-unix-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gmodule-2.0)
BuildRequires:  pkgconfig(granite)
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libmutter-18)
BuildRequires:  pkgconfig(mutter-clutter-18)
BuildRequires:  pkgconfig(mutter-cogl-18)
BuildRequires:  pkgconfig(mutter-mtk-18)
BuildRequires:  pkgconfig(wayland-client)
BuildRequires:  pkgconfig(wayland-scanner)
BuildRequires:  pkgconfig(x11)
Requires:       hicolor-icon-theme

%description
Wingpanel displays status indicators and launches applications in Pantheon.

%package devel
Summary:        Development files for Wingpanel indicators
Requires:       %{name}%{?_isa} = %{version}-%{release}

%description devel
Headers, Vala bindings, and pkg-config files for building Wingpanel indicators.

%prep
echo "cdbca41480c7a10c87aff2cdc3ff8c8e1d00b6ad139ddb9c592a56e71ddeeb36  %{SOURCE0}" | sha256sum -c
echo "b4a3d3f7daa33f741ca76b1748fc38d8442ef2ec2ee2c0ecb17a6ef6e1f41937  %{SOURCE1}" | sha256sum -c
%autosetup -N -n wingpanel-%{commit}
# git apply preserves the symlinks in the Vala bindings.
git apply %{SOURCE1}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appname}
mkdir -p %{buildroot}%{_libdir}/wingpanel %{buildroot}%{_sysconfdir}/wingpanel.d

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/%{appname}.desktop
appstream-util validate-relax --nonet %{buildroot}%{_datadir}/metainfo/%{appname}.metainfo.xml

%files -f %{appname}.lang
%license COPYING
%doc README.md
%dir %{_libdir}/wingpanel
%dir %{_sysconfdir}/wingpanel.d
%{_bindir}/%{appname}
%{_libdir}/libwingpanel.so.8*
%{_libdir}/gala/plugins/libwingpanel-interface.so
%{_datadir}/applications/%{appname}.desktop
%{_datadir}/glib-2.0/schemas/io.elementary.desktop.wingpanel.gschema.xml
%{_datadir}/icons/hicolor/scalable/apps/%{appname}.svg
%{_datadir}/metainfo/%{appname}.metainfo.xml

%files devel
%{_includedir}/wingpanel/
%{_libdir}/libwingpanel.so
%{_libdir}/pkgconfig/wingpanel.pc
%{_datadir}/vala/vapi/wingpanel.deps
%{_datadir}/vala/vapi/wingpanel.vapi

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.4^20260127.gitcd4852e-2
- Backport Mutter 50 support without changing the Fedora indicator ABI.
