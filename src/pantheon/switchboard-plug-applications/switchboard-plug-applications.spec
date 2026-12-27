Name:           switchboard-plug-applications
Version:        8.3.1
Release:        1%{?dist}
Summary:        Switchboard Applications plug
License:        GPL-3.0-or-later AND LGPL-3.0-or-later
URL:            https://github.com/elementary/settings-applications
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 6052ea4616158a60d3292ea5b96ea362c85c1a851622d9bba6138c3a62a16160

# Reference packaging: openSUSE Factory 8.3.0
#   https://src.opensuse.org/pool/switchboard-plug-applications
#   commit 080c4cb3519fbe1871269f5911db2217d7b34e91ccb2f43d8d6f6e63bab00f68
# Fedora 44 changes:
#   - 8.3.1, one release after the reference.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(flatpak)
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       hicolor-icon-theme

%description
Sets the default applications, the startup applications and the permissions of
Flatpak applications.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-applications-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.applications

%files -f io.elementary.settings.applications.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/personal/libapplications.so
%{_metainfodir}/io.elementary.settings.applications.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/io.elementary.settings.applications.svg

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.3.1-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
