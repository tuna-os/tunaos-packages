Name:           wingpanel-indicator-sound
Version:        8.0.3
Release:        1%{?dist}
Summary:        Sound Indicator for wingpanel
License:        GPL-2.0-or-later AND GPL-3.0-or-later AND LGPL-2.0-or-later
URL:            https://github.com/elementary/wingpanel-indicator-sound
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 bd9ba28dc0f35fb44a69998f6a8bf18be099f409a32ac8941ee9e6307699348f

# Reference packaging: openSUSE Factory 8.0.1
#   https://src.opensuse.org/pool/wingpanel-indicator-sound
#   commit 41791a33fdca93bedd3d7747483ba3d2777fcb314b84ade8a8ac8820082e964c
# Fedora 44 changes:
#   - The wingpanel 8 release: Fedora 44 has the GTK 3 wingpanel 8 API, and
#     upstream main needs wingpanel 9.
#   - Requires gnome-settings-daemon and gsettings-desktop-schemas, whose
#     schemas the indicator opens.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite)
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libcanberra)
BuildRequires:  pkgconfig(libcanberra-gtk3)
BuildRequires:  pkgconfig(libnotify)
BuildRequires:  pkgconfig(libpulse)
BuildRequires:  pkgconfig(libpulse-mainloop-glib)
BuildRequires:  pkgconfig(wingpanel)

Requires:       wingpanel%{?_isa}
Requires:       gnome-settings-daemon
Requires:       gsettings-desktop-schemas

%description
Controls the volume, the audio devices and the media players from wingpanel.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n panel-sound-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang sound-indicator

%files -f sound-indicator.lang
%license COPYING
%doc README.md
%{_libdir}/wingpanel/libsound.so
%{_metainfodir}/io.elementary.wingpanel.sound.metainfo.xml
%{_datadir}/glib-2.0/schemas/io.elementary.desktop.wingpanel.sound.gschema.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.3-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
