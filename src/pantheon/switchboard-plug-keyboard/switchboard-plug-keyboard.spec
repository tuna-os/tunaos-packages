Name:           switchboard-plug-keyboard
Version:        8.1.1
Release:        1%{?dist}
Summary:        Switchboard Keyboard plug
License:        GPL-3.0-or-later AND GPL-2.0-or-later
URL:            https://github.com/elementary/settings-keyboard
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 4b321c99b2f078f8cb6cf34c07edb7225416455a650b4046a5ecdb9bcc996741

# Reference packaging: openSUSE Factory 8.1.1
#   https://src.opensuse.org/pool/switchboard-plug-keyboard
#   commit 1128df523fc3a717f43bbcd3fc222464810c97f90de1aac3ff091a8e785ed70d
# Fedora 44 changes:
#   - The last 8.x release: 9.0.0 follows gala 9, and Fedora 44 has gala 8.
#   - Requires the packages that own the schemas it opens: GLib aborts
#     Switchboard when one is missing.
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
BuildRequires:  pkgconfig(ibus-1.0)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(libxml-2.0)
BuildRequires:  pkgconfig(switchboard-3)
BuildRequires:  pkgconfig(xkeyboard-config)

Requires:       switchboard%{?_isa}
Requires:       elementary-settings-daemon
Requires:       gala
Requires:       gnome-settings-daemon
Requires:       gsettings-desktop-schemas
Requires:       ibus
Requires:       wingpanel-indicator-sound

%description
Configures the keyboard layouts, the input methods and the shortcuts.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-keyboard-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.keyboard

%files -f io.elementary.settings.keyboard.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libkeyboard.so
%{_metainfodir}/io.elementary.settings.keyboard.metainfo.xml
%{_datadir}/glib-2.0/schemas/io.elementary.settings.keyboard.gschema.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.1.1-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
