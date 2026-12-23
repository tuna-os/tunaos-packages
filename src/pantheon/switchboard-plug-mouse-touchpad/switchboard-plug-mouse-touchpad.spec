Name:           switchboard-plug-mouse-touchpad
Version:        8.1.0
Release:        1%{?dist}
Summary:        Switchboard Mouse & Touchpad plug
License:        GPL-3.0-or-later AND GPL-2.0-or-later
URL:            https://github.com/elementary/settings-mouse-touchpad
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 bda2a806eef4e071e1dd2070ddd98850ac86ddca1d1ef3280d4018505b1339d2

# Reference packaging: openSUSE Factory 8.1.0
#   https://src.opensuse.org/pool/switchboard-plug-mouse-touchpad
#   commit db15884b969834fe05aec165a356d973ac800d2200db4271fd151ad1c706c5fe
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
BuildRequires:  pkgconfig(libxml-2.0)
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       gsettings-desktop-schemas

%description
Configures the mouse, the touchpad and the gestures.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-mouse-touchpad-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.mouse-touchpad

%files -f io.elementary.settings.mouse-touchpad.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libmouse-touchpad.so
%{_metainfodir}/io.elementary.settings.mouse-touchpad.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.1.0-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
