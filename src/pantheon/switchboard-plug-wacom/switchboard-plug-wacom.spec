Name:           switchboard-plug-wacom
Version:        8.0.2
Release:        1%{?dist}
Summary:        Switchboard Wacom plug
License:        GPL-3.0-or-later AND GPL-2.0-or-later
URL:            https://github.com/elementary/settings-wacom
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 f1dde0f746103bd1c2665ef2ef779b332c530e8cb897fd20d045ea8e473d5248

# Reference packaging: openSUSE Factory 8.0.2
#   https://src.opensuse.org/pool/switchboard-plug-wacom
#   commit 636b581074709c85916896f30229b55da096576a9d8b11fad7fb2e148ba8c503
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
BuildRequires:  pkgconfig(gtk4-wayland)
BuildRequires:  pkgconfig(gtk4-x11)
BuildRequires:  pkgconfig(gudev-1.0)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(libwacom)
BuildRequires:  pkgconfig(switchboard-3)
BuildRequires:  pkgconfig(x11)
BuildRequires:  pkgconfig(xi)

Requires:       switchboard%{?_isa}
Requires:       gsettings-desktop-schemas

%description
Configures graphics tablets.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-wacom-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.wacom

%files -f io.elementary.settings.wacom.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libwacom.so
%{_metainfodir}/io.elementary.settings.wacom.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
