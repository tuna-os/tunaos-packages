# Based on openSUSE:Factory switchboard-plug-display 8.0.3:
# https://api.opensuse.org/public/source/openSUSE:Factory/switchboard-plug-display/switchboard-plug-display.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use Fedora build and runtime providers for the upstream plug.
%global appid io.elementary.settings.display
%global source_sha256 729af62fe62d9b8ca1786be251874ce4d1905d7f98263a5635487c985ecf9e6f

Name:           switchboard-plug-display
Version:        8.0.3
Release:        1%{?dist}
Summary:        Switchboard Display Plug for Pantheon
License:        GPL-2.0-or-later AND LGPL-2.0-or-later
URL:            https://github.com/elementary/settings-display
Source0:        https://codeload.github.com/elementary/settings-display/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(granite-7) >= 7.7.0
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       gala
Requires:       gnome-settings-daemon

%description
Configure displays, scaling, color filters and Night Light.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-display-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libdisplay.so
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.3-1
- Package the Displays plug for Fedora 44.
