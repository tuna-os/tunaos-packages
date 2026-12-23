Name:           switchboard-plug-datetime
Version:        8.1.0
Release:        1%{?dist}
Summary:        Switchboard Date & Time plug
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/settings-datetime
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 18f9fc3f0921cade781a3d08625b7df6217ec74006b214ef6fc0a744d43273c2

# Reference packaging: openSUSE Factory 8.1.0
#   https://src.opensuse.org/pool/switchboard-plug-datetime
#   commit 343cfd5112c5cabc5383063a9b558f0f504873f502c7b33695fcce0c72d87e5b
# Fedora 44 changes:
#   - The last 8.x release: 9.0.0 follows gala 9, and Fedora 44 has gala 8.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(libical-glib)
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       gsettings-desktop-schemas

%description
Configures the date, the time and the time zone.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-datetime-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.datetime

%files -f io.elementary.settings.datetime.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/system/libdatetime.so
%{_metainfodir}/io.elementary.settings.datetime.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.1.0-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
