# Based on openSUSE:Factory switchboard-plug-keyboard 8.1.1:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-keyboard/switchboard-plug-keyboard.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Keep selection of installed IBus engines; Fedora has no Ubuntu aptdaemon.
%global appid io.elementary.settings.keyboard
%global source_sha256 4b321c99b2f078f8cb6cf34c07edb7225416455a650b4046a5ecdb9bcc996741

Name:           switchboard-plug-keyboard
Version:        8.1.1
Release:        1%{?dist}
Summary:        Switchboard Keyboard Plug for Pantheon
License:        GPL-2.0-or-later AND GPL-3.0-or-later
URL:            https://github.com/elementary/settings-keyboard
Source0:        https://codeload.github.com/elementary/settings-keyboard/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz
Patch0:         installed-ibus-engines.patch

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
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
Requires:       xkeyboard-config

%description
Manage keyboard layouts, shortcuts and input methods.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -p1 -n settings-keyboard-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libkeyboard.so
%{_datadir}/metainfo/%{appid}.metainfo.xml
%{_datadir}/glib-2.0/schemas/%{appid}.gschema.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.1.1-1
- Package the Keyboard plug with installed IBus engine selection.
