# Based on openSUSE:Factory switchboard-plug-mouse-touchpad 8.1.0:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-mouse-touchpad/switchboard-plug-mouse-touchpad.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use Fedora build and runtime providers for the upstream plug.
%global appid io.elementary.settings.mouse-touchpad
%global source_sha256 bda2a806eef4e071e1dd2070ddd98850ac86ddca1d1ef3280d4018505b1339d2

Name:           switchboard-plug-mouse-touchpad
Version:        8.1.0
Release:        1%{?dist}
Summary:        Switchboard Mouse and Touchpad Plug for Pantheon
License:        GPL-2.0-or-later
URL:            https://github.com/elementary/settings-mouse-touchpad
Source0:        https://codeload.github.com/elementary/settings-mouse-touchpad/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(granite-7) >= 7.7.0
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libxml-2.0)
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       gala
Requires:       gsettings-desktop-schemas

%description
Configure mice, touchpads and gestures.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-mouse-touchpad-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libmouse-touchpad.so
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.1.0-1
- Package the Mouse & Touchpad plug for Fedora 44.
