%global commit 08235bfbb5cd15c6835e56bcca2e6aa7de1ae23e

Name:           lightdm-pantheon-greeter
Version:        8.1.2^20260618.git08235bf
Release:        1%{?dist}
Summary:        Pantheon's LightDM Login Screen
License:        GPL-3.0-or-later AND GPL-2.0-or-later
URL:            https://github.com/elementary/greeter
Source0:        %{url}/archive/%{commit}/%{name}-%{commit}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 5df9c74c2425ef24465c438ce8bea08db70fcd9aa3908f12550501ef705d36f0

# Reference packaging: openSUSE Factory 8.0.1
#   https://src.opensuse.org/pool/lightdm-pantheon-greeter
#   commit 9433e2769e9f17b82f9f2d9fa4bdad57086e2b042cd93531be6a5d01174c529c
# Fedora 44 changes:
#   - A snapshot, because the 8.1.2 tag supports mutter 49 at most and Fedora
#     44 has mutter 50. This commit has the mutter 50 support (5678e1c) and
#     starts the greeter as a Wayland session (b7d4eab), which mutter 50
#     needs. The next commits replace the compositor with gala 9; Fedora 44
#     has gala 8.
#   - Provides lightdm-greeter = 1.2, the capability that Fedora's lightdm
#     requires.
#   - Fedora merges sbin into bin, so all three programs are in the bin
#     directory.
#   - Requires the helpers and schemas that the greeter starts and opens,
#     pantheon-initial-setup, which it runs when there is no user, and
#     pantheon-session, the default session in its LightDM drop-in.
#   - The translations stay in the main package.

BuildRequires:  desktop-file-utils
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gdk-wayland-3.0)
BuildRequires:  pkgconfig(gdk-x11-3.0)
BuildRequires:  pkgconfig(gee-0.8)
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(gio-unix-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gmodule-2.0)
BuildRequires:  pkgconfig(gnome-desktop-3.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite)
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libhandy-1)
BuildRequires:  pkgconfig(liblightdm-gobject-1)
BuildRequires:  pkgconfig(libmutter-18)
BuildRequires:  pkgconfig(mutter-clutter-18)
BuildRequires:  pkgconfig(mutter-cogl-18)
BuildRequires:  pkgconfig(mutter-mtk-18)
BuildRequires:  pkgconfig(wayland-client)
BuildRequires:  pkgconfig(wayland-scanner)
BuildRequires:  pkgconfig(wayland-server)
BuildRequires:  pkgconfig(x11)

Requires:       accountsservice
Requires:       elementary-notifications
Requires:       elementary-settings-daemon
Requires:       gnome-settings-daemon
Requires:       gsettings-desktop-schemas
Requires:       hicolor-icon-theme
Requires:       lightdm
Requires:       pantheon-initial-setup
Requires:       pantheon-session
Provides:       lightdm-greeter = 1.2

%description
The Pantheon login screen for LightDM (io.elementary.greeter), with its own
Wayland compositor.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n greeter-%{commit}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.greeter

%files -f io.elementary.greeter.lang
%license LICENSE
%doc README.md
%{_bindir}/io.elementary.greeter
%{_bindir}/io.elementary.greeter-compositor
%{_bindir}/io.elementary.greeter-session-manager
%config(noreplace) %{_sysconfdir}/lightdm/io.elementary.greeter.conf
%{_datadir}/applications/io.elementary.greeter.desktop
%{_datadir}/glib-2.0/schemas/io.elementary.greeter-compositor.gschema.xml
%{_datadir}/icons/hicolor/*/apps/io.elementary.greeter.settings.svg
%{_datadir}/lightdm/lightdm.conf.d/40-io.elementary.greeter.conf
%{_metainfodir}/io.elementary.greeter.metainfo.xml
%{_datadir}/xgreeters/io.elementary.greeter.desktop

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.1.2^20260618.git08235bf-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
