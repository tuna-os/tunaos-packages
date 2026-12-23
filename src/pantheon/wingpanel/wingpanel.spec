%global commit cd4852e3a28fa5b14dc2ea88810a4754d7e1d226

Name:           wingpanel
Version:        8.0.4^20260127.gitcd4852e
# Fedora's own build is release 1. The suffix sorts above it and below a
# release 2 from Fedora.
Release:        1%{?dist}.1
Summary:        Stylish top panel
License:        GPL-3.0-or-later AND GPL-2.0-or-later AND LGPL-2.1-or-later
URL:            https://github.com/elementary/wingpanel
Source0:        %{url}/archive/%{commit}/%{name}-%{commit}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 cdbca41480c7a10c87aff2cdc3ff8c8e1d00b6ad139ddb9c592a56e71ddeeb36
# Upstream 8bc5eeb (#679), the mutter 50 support, on top of the last commits for
# GTK 3. Upstream made it after the GTK 4 port, which breaks the plugin API.
Patch0:         0001-Update-vapi-for-Mutter50.patch

# Reference packaging: Fedora dist-git f44, 8.0.4^20260127.gitcd4852e-1
#   https://src.fedoraproject.org/rpms/wingpanel
#   commit 35849246557622d2a14727925ce0050f5ac07ac3
# Changes:
#   - Not in the list of tunaos-packages#1262, but nothing in that list installs
#     without it. Fedora 44's build requires libmutter-17 (mutter 49) and Fedora 44
#     has mutter 50, so it cannot be installed. The package is orphaned there, so no
#     fix is expected. This is the same commit, built against mutter 50.
#   - The package names, the file list and the libwingpanel.so.8 soname are
#     Fedora's, so the indicators that Fedora 44 has work with it.
#   - No checks: the factory builds with --nocheck.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gala)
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
Stylish top panel that holds indicators and spawns an application launcher.

%package devel
Summary:        Stylish top panel (development files)
Requires:       %{name}%{?_isa} = %{version}-%{release}

%description devel
The files that are required to build indicators for wingpanel.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n wingpanel-%{commit} -p1

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.wingpanel
mkdir -p %{buildroot}%{_libdir}/wingpanel %{buildroot}%{_sysconfdir}/wingpanel.d

%files -f io.elementary.wingpanel.lang
%license COPYING
%doc README.md
%dir %{_sysconfdir}/wingpanel.d
%dir %{_libdir}/wingpanel
%{_bindir}/io.elementary.wingpanel
%{_libdir}/gala/plugins/libwingpanel-interface.so
%{_libdir}/libwingpanel.so.8*
%{_datadir}/applications/io.elementary.wingpanel.desktop
%{_datadir}/glib-2.0/schemas/io.elementary.desktop.wingpanel.gschema.xml
%{_datadir}/icons/hicolor/scalable/apps/io.elementary.wingpanel.svg
%{_metainfodir}/io.elementary.wingpanel.metainfo.xml

%files devel
%{_includedir}/wingpanel/
%{_libdir}/libwingpanel.so
%{_libdir}/pkgconfig/wingpanel.pc
%{_datadir}/vala/vapi/wingpanel.deps
%{_datadir}/vala/vapi/wingpanel.vapi

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.4^20260127.gitcd4852e-1.1
- Rebuild Fedora's commit against mutter 50 for bonito (tunaos-packages#1262)
