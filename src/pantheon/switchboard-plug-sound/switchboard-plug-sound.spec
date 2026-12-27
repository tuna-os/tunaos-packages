Name:           switchboard-plug-sound
Version:        8.0.3
Release:        1%{?dist}
Summary:        Switchboard Sound plug
License:        GPL-3.0-or-later AND LGPL-3.0-or-later AND LGPL-2.0-or-later
URL:            https://github.com/elementary/settings-sound
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 564c0448a25e16aa0977ebfd4216c3a4f2cbe5efba789fd8ff3e6ad646461acb

# Reference packaging: openSUSE Factory 8.0.3
#   https://src.opensuse.org/pool/switchboard-plug-sound
#   commit 3136eb189422b8423c6412548678208f2bd892d2414461acd306bb275b6eb27a
# Fedora 44 changes:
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
BuildRequires:  pkgconfig(gtk4-x11)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(libcanberra)
BuildRequires:  pkgconfig(libpulse)
BuildRequires:  pkgconfig(libpulse-mainloop-glib)
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       gnome-settings-daemon
Requires:       gsettings-desktop-schemas

%description
Configures the audio devices, the volume and the event sounds.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-sound-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.sound

%files -f io.elementary.settings.sound.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/system/libio.elementary.settings.sound.so
%{_metainfodir}/io.elementary.settings.sound.metainfo.xml
%{_datadir}/glib-2.0/schemas/sound.gschema.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.3-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
