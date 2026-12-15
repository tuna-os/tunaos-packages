# Based on X11:Pantheon switchboard-plug-desktop 8.3.0:
# https://api.opensuse.org/public/source/X11:Pantheon/switchboard-plug-desktop/switchboard-plug-desktop.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use the Fedora GExiv2 0.14 compatibility SDK for this release.
%global appid io.elementary.settings.desktop
%global source_sha256 84b5ebef666fcd4cf4262ebd38118df031f83bc84300806fbb79f680d4c65dca

Name:           switchboard-plug-desktop
Version:        8.3.0
Release:        1%{?dist}
Summary:        Switchboard Desktop Plug for Pantheon
License:        GPL-2.0-or-later AND GPL-3.0-or-later
URL:            https://github.com/elementary/settings-desktop
Source0:        https://codeload.github.com/elementary/settings-desktop/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(gexiv2)
BuildRequires:  pkgconfig(granite-7) >= 7.7.0
BuildRequires:  pkgconfig(gtk4) >= 4.10
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       accountsservice
Requires:       elementary-settings-daemon
Requires:       gala
Requires:       gsettings-desktop-schemas
Requires:       pantheon-dock
Requires:       pantheon-quick-settings
Requires:       wingpanel
Requires:       wingpanel-indicator-keyboard
Recommends:     tumbler

%description
Manage wallpapers, appearance, the dock and multitasking.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-desktop-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/personal/libdesktop.so
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.3.0-1
- Package the Desktop plug for Fedora 44.
