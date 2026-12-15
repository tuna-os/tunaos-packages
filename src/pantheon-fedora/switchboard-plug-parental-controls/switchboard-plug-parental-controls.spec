# Based on X11:Pantheon switchboard-plug-parental-controls 8.0.1:
# https://api.opensuse.org/public/source/X11:Pantheon/switchboard-plug-parental-controls/switchboard-plug-parental-controls.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use 8.0.2's user unit for GNOME Session 49+ instead of its old XDG client.
# https://github.com/elementary/settings-screentime-limits/compare/8.0.1...8.0.2
%global appid io.elementary.settings.screentime-limits
%global source_sha256 8b93b6ef194d17b535ef5ef0df44714937206338997ecfb0dce0ecacb12c00bf

Name:           switchboard-plug-parental-controls
Version:        8.0.2
Release:        1%{?dist}
Summary:        Switchboard Parental Controls Plug for Pantheon
License:        LGPL-3.0-or-later
URL:            https://github.com/elementary/settings-screentime-limits
Source0:        https://codeload.github.com/elementary/settings-screentime-limits/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  systemd-rpm-macros
BuildRequires:  vala
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(dbus-1)
BuildRequires:  pkgconfig(flatpak)
BuildRequires:  pkgconfig(granite-7) >= 7.4.0
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(malcontent-0)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(switchboard-3)
BuildRequires:  pkgconfig(systemd)
Requires:       switchboard%{?_isa}
Requires:       accountsservice
Requires:       flatpak
Requires:       hicolor-icon-theme
Requires:       malcontent
Requires:       polkit
%{?systemd_requires}

%description
Manage screen time limits and parental controls.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-screentime-limits-%{version}

%build
%meson -Dsystemdsystemunitdir=%{_unitdir} -Dsystemduserunitdir=%{_userunitdir}
%meson_build

%install
%meson_install
%find_lang %{appid}

%post
%systemd_post pantheon-parental-controls.service

%preun
%systemd_preun pantheon-parental-controls.service

%postun
%systemd_postun_with_restart pantheon-parental-controls.service

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_bindir}/pantheon-parental-controls-daemon
%{_datadir}/pantheon-parental-controls/
%{_libdir}/switchboard-3/system/libscreentime-limits.so
%{_unitdir}/pantheon-parental-controls.service
%{_userunitdir}/pantheon-parental-controls-client.service
%{_libexecdir}/pantheon-parental-controls-client
%{_datadir}/dbus-1/system-services/org.pantheon.ParentalControls.service
%{_datadir}/dbus-1/system.d/org.pantheon.ParentalControls.conf
%{_datadir}/polkit-1/actions/%{appid}.policy
%{_datadir}/metainfo/%{appid}.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/%{appid}.svg

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Package Screen Time & Limits with its GNOME session user service.
