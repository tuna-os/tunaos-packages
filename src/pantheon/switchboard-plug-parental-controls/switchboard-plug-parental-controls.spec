Name:           switchboard-plug-parental-controls
Version:        8.0.2
Release:        1%{?dist}
Summary:        Switchboard Screen Time & Limits plug
License:        GPL-3.0-or-later AND LGPL-3.0-or-later
URL:            https://github.com/elementary/switchboard-plug-parental-controls
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 8b93b6ef194d17b535ef5ef0df44714937206338997ecfb0dce0ecacb12c00bf

# Reference packaging: Arch Linux 8.0.1-3
#   https://gitlab.archlinux.org/archlinux/packaging/packages/switchboard-plug-parental-controls
#   commit 0b7d74b99578920cf022e126e8b0e75ac67ee16d
# Fedora 44 changes:
#   - 8.0.2, one release after the reference.
#   - Requires acl: the daemon runs setfacl.
#   - The system service has the standard Fedora scriptlets, so the presets
#     decide if it is enabled.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  systemd-rpm-macros
BuildRequires:  vala
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(dbus-1)
BuildRequires:  pkgconfig(flatpak)
BuildRequires:  pkgconfig(gee-0.8)
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(gio-unix-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(malcontent-0)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(switchboard-3)
BuildRequires:  pkgconfig(systemd)

Requires:       switchboard%{?_isa}
Requires:       accountsservice
Requires:       acl
Requires:       hicolor-icon-theme
Requires:       polkit

%description
Limits the screen time, the web sites and the applications of a user account.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-screentime-limits-%{version}

%build
%meson \
  -Dsystemdsystemunitdir=%{_unitdir} -Dsystemduserunitdir=%{_userunitdir}
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.screentime-limits

%post
%systemd_post pantheon-parental-controls.service
%systemd_user_post pantheon-parental-controls-client.service

%preun
%systemd_preun pantheon-parental-controls.service
%systemd_user_preun pantheon-parental-controls-client.service

%postun
%systemd_postun_with_restart pantheon-parental-controls.service
%systemd_user_postun pantheon-parental-controls-client.service

%files -f io.elementary.settings.screentime-limits.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/system/libscreentime-limits.so
%{_metainfodir}/io.elementary.settings.screentime-limits.metainfo.xml
%{_bindir}/pantheon-parental-controls-daemon
%{_libexecdir}/pantheon-parental-controls-client
%{_unitdir}/pantheon-parental-controls.service
%{_userunitdir}/pantheon-parental-controls-client.service
%{_datadir}/dbus-1/system-services/org.pantheon.ParentalControls.service
%{_datadir}/dbus-1/system.d/org.pantheon.ParentalControls.conf
%{_datadir}/icons/hicolor/*/apps/io.elementary.settings.screentime-limits.svg
%{_datadir}/pantheon-parental-controls/
%{_datadir}/polkit-1/actions/io.elementary.settings.screentime-limits.policy

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
