# Packaging reference: https://src.opensuse.org/pool/wingpanel-indicator-sound/src/commit/41791a3
# Fedora 44: keep the GTK3 plugin, use the Wingpanel-owned plugin directory,
# bundle translations, and support either Fedora PulseAudio server provider.
%global __provides_exclude_from ^%{_libdir}/wingpanel/.*\\.so$
%global appid io.elementary.wingpanel.sound
%global source_sha256 57dff1c721971ca356f81d4344e568b3dda35fecd80f6efed1f2dca5dc2f1317

Name:           wingpanel-indicator-sound
Version:        8.0.1
Release:        1%{?dist}
Summary:        Sound indicator for Wingpanel
License:        GPL-3.0-or-later AND GPL-2.0-or-later AND LGPL-2.0-or-later AND LGPL-2.1-or-later
URL:            https://github.com/elementary/panel-sound
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz

BuildRequires:  coreutils
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  libappstream-glib
BuildRequires:  meson >= 0.57.0
BuildRequires:  vala
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(gio-unix-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gmodule-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite) >= 6.0.0
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libcanberra)
BuildRequires:  pkgconfig(libcanberra-gtk3)
BuildRequires:  pkgconfig(libnotify)
BuildRequires:  pkgconfig(libpulse)
BuildRequires:  pkgconfig(libpulse-mainloop-glib)
BuildRequires:  pkgconfig(wingpanel) >= 8.0.4

Requires:       gnome-settings-daemon
Requires:       gsettings-desktop-schemas
Requires:       pulseaudio-daemon
Requires:       wingpanel%{?_isa}

%description
A Wingpanel indicator for audio devices, volume and media playback.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum --check --strict
%autosetup -n panel-sound-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang sound-indicator
# Fedora's AppStream validator rejects stock icons on addons.
sed -i '/icon type="stock"/d' %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml

%check
appstream-util validate-relax --nonet %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml

%files -f sound-indicator.lang
%license COPYING
%doc README.md
%{_libdir}/wingpanel/libsound.so
%{_datadir}/glib-2.0/schemas/io.elementary.desktop.wingpanel.sound.gschema.xml
%{_metainfodir}/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.1-1
- Package the Sound indicator for Fedora 44.
