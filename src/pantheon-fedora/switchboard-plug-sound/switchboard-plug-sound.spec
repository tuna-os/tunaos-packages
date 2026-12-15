# Based on openSUSE:Factory switchboard-plug-sound 8.0.3:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-sound/switchboard-plug-sound.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use Fedora build and runtime providers for the upstream plug.
%global appid io.elementary.settings.sound
%global source_sha256 564c0448a25e16aa0977ebfd4216c3a4f2cbe5efba789fd8ff3e6ad646461acb

Name:           switchboard-plug-sound
Version:        8.0.3
Release:        1%{?dist}
Summary:        Sound plug for Switchboard
License:        GPL-3.0-or-later AND LGPL-2.0-or-later AND LGPL-2.1-or-later AND LGPL-3.0-or-later
URL:            https://github.com/elementary/settings-sound
Source0:        https://codeload.github.com/elementary/settings-sound/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(gtk4-x11)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(libcanberra)
BuildRequires:  pkgconfig(libpulse)
BuildRequires:  pkgconfig(libpulse-mainloop-glib)
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       gnome-settings-daemon
Requires:       gsettings-desktop-schemas
Recommends:     (pipewire-pulseaudio or pulseaudio)

%description
Configure audio devices, volume and sound effects.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-sound-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/system/lib%{appid}.so
%{_datadir}/glib-2.0/schemas/sound.gschema.xml
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.3-1
- Package the Sound plug for Fedora 44.
