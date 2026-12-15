# Based on X11:Pantheon switchboard-plug-power 8.1.0:
# https://api.opensuse.org/public/source/X11:Pantheon/switchboard-plug-power/switchboard-plug-power.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use the Fedora D-Bus paths and require the indicator that provides the battery schema.
%global appid io.elementary.settings.power
%global source_sha256 9c5eb60889006bf053bce4503c9ac17a388ac72f364d2d38356813e7f40b9cdc

Name:           switchboard-plug-power
Version:        8.1.0
Release:        1%{?dist}
Summary:        Switchboard Power Plug for Pantheon
License:        GPL-2.0-or-later
URL:            https://github.com/elementary/settings-power
Source0:        https://codeload.github.com/elementary/settings-power/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(dbus-1)
BuildRequires:  pkgconfig(gio-2.0) >= 2.74
BuildRequires:  pkgconfig(granite-7) >= 7.7.0
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       accountsservice
Requires:       elementary-settings-daemon
Requires:       gnome-settings-daemon
Requires:       gsettings-desktop-schemas
Requires:       polkit
Requires:       systemd
Requires:       upower
Requires:       wingpanel-indicator-power

%description
Configure power behavior and view battery status.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-power-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libpower.so
%{_libexecdir}/io.elementary.logind.helper
%{_datadir}/dbus-1/system-services/io.elementary.logind.helper.service
%{_datadir}/dbus-1/system.d/io.elementary.logind.helper.conf
%{_datadir}/metainfo/%{appid}.metainfo.xml
%{_datadir}/polkit-1/actions/%{appid}.policy

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.1.0-1
- Package the Power plug for Fedora 44.
