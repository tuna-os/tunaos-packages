# Based on X11:Pantheon switchboard-plug-locale 8.0.3:
# https://api.opensuse.org/public/source/X11:Pantheon/switchboard-plug-locale/switchboard-plug-locale.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use installed glibc locales and the native systemd-localed and AccountsService
# interfaces; do not invoke Ubuntu's aptdaemon or language-selector tools.
%global appid io.elementary.settings.locale
%global source_sha256 9c6441a3da67e581f984505d6375d2ad59d86e49c1e01c9b77cec6e9f61e1c37

Name:           switchboard-plug-locale
Version:        8.0.3
Release:        1%{?dist}
Summary:        Switchboard Locale Plug for Pantheon
License:        LGPL-3.0-or-later
URL:            https://github.com/elementary/settings-locale
Source0:        https://codeload.github.com/elementary/settings-locale/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz
Patch0:         installed-locales.patch

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(gio-2.0) >= 2.74
BuildRequires:  pkgconfig(gnome-desktop-4)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(ibus-1.0)
BuildRequires:  pkgconfig(libadwaita-1) >= 1.4
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       accountsservice
Requires:       gsettings-desktop-schemas
Requires:       polkit
Requires:       systemd

%description
Manage the system and user language and regional formats.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -p1 -n settings-locale-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/personal/lib%{appid}.so
%{_datadir}/glib-2.0/schemas/%{appid}.gschema.xml
%{_datadir}/polkit-1/actions/%{appid}.policy
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.3-1
- Package the Language & Region plug with installed Fedora locales.
