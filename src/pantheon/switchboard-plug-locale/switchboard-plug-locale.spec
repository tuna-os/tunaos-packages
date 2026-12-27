Name:           switchboard-plug-locale
Version:        8.0.4
Release:        1%{?dist}
Summary:        Switchboard Language & Region plug
License:        LGPL-3.0-or-later AND GPL-3.0-or-later
URL:            https://github.com/elementary/settings-locale
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 4b8bee073ef1ddd0081fcaf474a12f9000ba5a91336e1590d08739402f4e601c

# Reference packaging: Arch Linux 8.0.3-1
#   https://gitlab.archlinux.org/archlinux/packaging/packages/switchboard-plug-locale
#   commit 0fb1fec4707da9cb4c0444384c887b8f14b39f83
# Fedora 44 changes:
#   - 8.0.4, one release after the reference.
#   - Upstream installs language packs with aptdaemon, which Fedora does not
#     have. The plug still lists and sets the installed locales.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gnome-desktop-4)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(ibus-1.0)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       accountsservice
Requires:       gsettings-desktop-schemas
Requires:       polkit

%description
Configures the language, the formats and the temperature unit.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-locale-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.locale

%files -f io.elementary.settings.locale.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/personal/libio.elementary.settings.locale.so
%{_metainfodir}/io.elementary.settings.locale.metainfo.xml
%dir %{_libdir}/switchboard-3/personal/pantheon-locale
%{_libdir}/switchboard-3/personal/pantheon-locale/languagelist
%{_libdir}/switchboard-3/personal/pantheon-locale/packages_blocklist
%{_datadir}/glib-2.0/schemas/io.elementary.settings.locale.gschema.xml
%{_datadir}/polkit-1/actions/io.elementary.settings.locale.policy

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.4-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
