Name:           xfdesktop
Version:        4.21.1
Release:        2%{?dist}
Summary:        Desktop manager for the Xfce desktop environment (Wayland)

License:        GPL-2.0-or-later
URL:            https://gitlab.xfce.org/xfce/xfdesktop
Source0: https://archive.xfce.org/src/xfce/xfdesktop/4.21/xfdesktop-%{version}.tar.xz

BuildRequires: gcc
BuildRequires:  gtk3-devel
BuildRequires:  libxfce4ui-devel >= 4.21.0
BuildRequires:  libxfce4util-devel
# libxfce4session-client-1 >= 4.21.2
BuildRequires:  xfce4-session-devel >= 4.21.2
BuildRequires:  libxfce4windowing-devel >= 4.20.6
BuildRequires:  garcon-devel
BuildRequires:  xfconf-devel
BuildRequires:  pkgconfig(thunarx-3)
BuildRequires:  intltool
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  ninja-build
BuildRequires:  libnotify-devel
BuildRequires:  libyaml-devel
BuildRequires:  gtk-layer-shell-devel

Requires:       libxfce4windowing

%description
Xfdesktop is the desktop manager for the Xfce desktop environment.
It handles drawing the desktop background, managing desktop icons,
and providing a right-click application menu. This build targets
Wayland compositors for use in TunaOS EL10.

%prep
%autosetup -n xfdesktop-%{version}

%build
# Wayland-only build (matches this stack's convention elsewhere).
# video-backdrop is a plain boolean defaulting true (not gated by
# --auto-features=enabled) and needs gstreamer; disable it rather than
# add that whole dependency chain for an animated-wallpaper nice-to-have.
%meson -Dx11=disabled -Dvideo-backdrop=false
%meson_build

%install
%meson_install
%find_lang %{name}

%files -f %{name}.lang
%license COPYING
%{_bindir}/xfdesktop
%{_bindir}/xfdesktop-settings
%{_datadir}/applications/*.desktop
# 4.21 adds a session-autostart entry under the Xfce-only applications dir.
%{_datadir}/xfce4/applications/xfdesktop.desktop
%{_datadir}/backgrounds/xfce/
%{_datadir}/icons/hicolor/*/apps/org.xfce.xfdesktop.*
%{_datadir}/pixmaps/xfce4_xicon*.png
%{_datadir}/pixmaps/xfdesktop/
%{_datadir}/man/man1/xfdesktop.1*

%changelog
* Wed Dec 23 2026 TunaOS Bot <bot@tunaos.org> - 4.21.1-2
- BuildRequire pkgconfig(thunarx-3): Fedora's package is Thunar-devel (#1308)
- Declare the meson.build minimums of our XFCE libraries, so dnf picks builds that meet them (#1308)

* Fri Nov 20 2026 James Reilly <jreilly1821@gmail.com> - 4.21.1-1
- Update to the 4.21.1 release tarball (XFCE 4.21 tag set shared with tuna-os/brussels)

* Thu Jul 03 2026 TunaOS Bot <bot@tunaos.org> - 4.21.0-1
- Initial XFCE Wayland package for TunaOS EL10
