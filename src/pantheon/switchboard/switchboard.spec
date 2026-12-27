Name:           switchboard
Version:        8.0.3
Release:        1%{?dist}
Summary:        Modular settings hub for Pantheon
License:        LGPL-2.1-or-later AND GPL-3.0-or-later
URL:            https://github.com/elementary/switchboard
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 cc41024b918cfcd0bd89b3c72e079ff12804cebefbaf34d5adb84191531ee7d1

# Reference packaging: openSUSE Factory 8.0.3
#   https://src.opensuse.org/pool/switchboard
#   commit d2f8dfd78bae19b08a0a44ac8d7bd1a2575384a7d2069c4137ac70cb17a26408
# Fedora 44 changes:
#   - The library is in the libs package, as in Fedora's last switchboard
#     package, not in a package that is named after its soname. It owns the
#     plug directories.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  sassc
BuildRequires:  vala
BuildRequires:  pkgconfig(gee-0.8)
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gmodule-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)

Requires:       %{name}-libs%{?_isa} = %{version}-%{release}
Requires:       hicolor-icon-theme

%description
Switchboard (io.elementary.settings) is the settings application of the Pantheon
desktop. Each settings page is a plug in its own package.

%package libs
Summary:        Library for Switchboard plugs

%description libs
libswitchboard-3, the library that Switchboard and its plugs share.

%package devel
Summary:        Development files for Switchboard plugs
Requires:       %{name}-libs%{?_isa} = %{version}-%{release}

%description devel
The headers, the pkg-config file and the Vala bindings that are required to build
plugs for Switchboard.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings
mkdir -p %{buildroot}%{_libdir}/switchboard-3/{hardware,network,personal,system}

%files -f io.elementary.settings.lang
%doc README.md
%{_bindir}/io.elementary.settings
%{_datadir}/applications/io.elementary.settings.desktop
%{_datadir}/dbus-1/services/io.elementary.settings.service
%{_datadir}/glib-2.0/schemas/io.elementary.settings.gschema.xml
%{_datadir}/icons/hicolor/*/apps/io.elementary.settings.svg
%{_metainfodir}/io.elementary.settings.appdata.xml

%files libs
%license COPYING
%{_libdir}/libswitchboard-3.so.0
%{_libdir}/libswitchboard-3.so.2.0
%{_libdir}/switchboard-3/

%files devel
%{_includedir}/switchboard-3/
%{_libdir}/libswitchboard-3.so
%{_libdir}/pkgconfig/switchboard-3.pc
%{_datadir}/vala/vapi/switchboard-3.deps
%{_datadir}/vala/vapi/switchboard-3.vapi

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.3-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
