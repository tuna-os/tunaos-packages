Name:           switchboard-plug-printers
Version:        8.0.2
Release:        1%{?dist}
Summary:        Switchboard Printers plug
License:        LGPL-3.0-or-later
URL:            https://github.com/elementary/settings-printers
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 248c08451f533d6492fce7297de44ccff2bb7bfe4566546c87393a865bffc3e3

# Reference packaging: openSUSE Factory 8.0.2
#   https://src.opensuse.org/pool/switchboard-plug-printers
#   commit 48cd1d692717ccc1e68fafb802c6b826d71d1ebf6490656e8308f090fbf4f804
# Fedora 44 changes:
#   - Requires cups, the service that the plug configures.
#   - The translations stay in the main package.

BuildRequires:  cups-devel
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
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       cups

%description
Adds and configures printers.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-printers-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.printers

%files -f io.elementary.settings.printers.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libio.elementary.settings.printers.so
%{_metainfodir}/io.elementary.settings.printers.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
