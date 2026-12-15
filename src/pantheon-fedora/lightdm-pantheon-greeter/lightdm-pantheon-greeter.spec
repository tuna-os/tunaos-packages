# Packaging references: https://src.opensuse.org/pool/lightdm-pantheon-greeter (8.0.1, 9433e27)
# and https://gitlab.archlinux.org/archlinux/packaging/packages/lightdm-pantheon-greeter/-/blob/main/PKGBUILD (8.1.2-3).
# Fedora: use the Mutter 50 port before the greeter stopped shipping its own
# compositor. Arch's newer snapshot expects a Gala greeter mode absent in F44.
# Register the xgreeter, but let the administrator or image select it in LightDM.
%global appid io.elementary.greeter
%global commit 5678e1c826c81ed6b7cd58daa79300f3e38dcc2c
%global source_sha256 02e6e093abde9657db474dc0da1628795e52ab2288f777a6c3d6e87ee329d4ed

Name:           lightdm-pantheon-greeter
Version:        8.1.2
Release:        1.git5678e1c%{?dist}
Summary:        Pantheon greeter for LightDM
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/greeter
Source0:        %{url}/archive/%{commit}.tar.gz#/greeter-%{commit}.tar.gz

BuildRequires:  desktop-file-utils
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gdk-wayland-3.0)
BuildRequires:  pkgconfig(gdk-x11-3.0)
BuildRequires:  pkgconfig(gee-0.8)
BuildRequires:  pkgconfig(gio-unix-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gnome-desktop-3.0)
BuildRequires:  pkgconfig(granite) >= 5.5.0
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libhandy-1) >= 1.1.90
BuildRequires:  pkgconfig(liblightdm-gobject-1) >= 1.30.0
BuildRequires:  pkgconfig(libmutter-18)
BuildRequires:  pkgconfig(mutter-clutter-18)
BuildRequires:  pkgconfig(mutter-cogl-18)
BuildRequires:  pkgconfig(mutter-mtk-18)
BuildRequires:  pkgconfig(wayland-client)
BuildRequires:  pkgconfig(wayland-scanner)
BuildRequires:  pkgconfig(x11)

Provides:       lightdm-greeter = 1.2
Requires:       elementary-settings-daemon
Requires:       gnome-settings-daemon
Requires:       hicolor-icon-theme
Requires:       lightdm
Requires:       pantheon-initial-setup
Requires:       pantheon-session

%description
Pantheon's graphical login screen for the LightDM display manager.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum -c -
%autosetup -n greeter-%{commit}

%build
%meson -Dgsd-dir=%{_libexecdir}/
%meson_build

%install
%meson_install
# Do not select a greeter or desktop session for every LightDM seat.
rm %{buildroot}%{_datadir}/lightdm/lightdm.conf.d/40-%{appid}.conf
%find_lang %{appid}

%files -f %{appid}.lang
%license LICENSE
%doc README.md
%config(noreplace) %{_sysconfdir}/lightdm/%{appid}.conf
%{_bindir}/%{appid}-compositor
%{_sbindir}/%{appid}
%{_sbindir}/%{appid}-session-manager
%{_datadir}/applications/%{appid}.desktop
%{_datadir}/glib-2.0/schemas/%{appid}-compositor.gschema.xml
%{_datadir}/icons/hicolor/*/apps/%{appid}.settings.svg
%{_datadir}/metainfo/%{appid}.metainfo.xml
%{_datadir}/xgreeters/%{appid}.desktop

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.1.2-1.git5678e1c
- Package the Pantheon LightDM greeter for Fedora 44.
