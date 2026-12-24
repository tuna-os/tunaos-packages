%global glib_version 2.81.1
%global gobject_introspection_version 1.41.4
%global gtk3_version 3.19.8
%global gtk4_version 4.14.0
%global gsettings_desktop_schemas_version 47~beta
%global libdrm_version 2.4.118
%global libinput_version 1.27.0
%global pixman_version 0.42
%global pipewire_version 1.2.7
%global lcms2_version 2.6
%global colord_version 1.4.5
%global libei_version 1.3.901
# 51, not 18: mutter 51.beta's own meson.build hardcodes
# libmutter_api_version = '51' (verified against gitlab.gnome.org/GNOME/mutter
# at tag 51.beta). This spec's %%files then names a %%{_libdir}/mutter-18/
# directory the build never creates -- `error: Directory not found:
# .../usr/lib64/mutter-18` on an actual build. mutter-51 is what dnf resolves
# for anything BuildRequiring the private library too, so a stale number
# here does not merely miss files: gnome-shell and any other same-cycle
# consumer would not find pkgconfig(libmutter-51) if this stayed wrong.
%global mutter_api_version 51
%global wayland_protocols_version 1.45
%global wayland_server_version 1.24

%global major_version %%(echo %{version} | cut -d '.' -f1 | cut -d '~' -f 1)
%global tarball_version %%(echo %{version} | tr '~' '.')

Name:          mutter
Version:       51.0
Release:       1%{?dist}
Summary:       Window and compositing manager based on Clutter

# Automatically converted from old format: GPLv2+ - review is highly recommended.
License:       GPL-2.0-or-later
URL:           http://www.gnome.org
Source0:        https://download.gnome.org/sources/%{name}/%{major_version}/%{name}-%{tarball_version}.tar.xz
# el10 ships libinput 1.30; mutter 51 only needs 1.31 for the
# disable-while-typing timeout setter. The patch lowers the meson floor and
# no-ops that one setter, so the el10 build proceeds with the libinput it
# has. Fedora-family chroots (%%{?rhel} unset) build unpatched with 1.31.
# Declared unconditionally, applied conditionally: the SRPM is built on Fedora,
# so a declaration under an rhel conditional leaves the file out of it (#1522).
# pango 1.58 (src/deps/pango) defines the PangoRenderer autoptr; clutter's
# own definition then collides. Guarded by PANGO_VERSION_CHECK in-source.
Patch99: mutter-51-pango-158-autoptr.patch
Patch100: mutter-el10-libinput-1.30.patch
# el10 ships wayland 1.25; mutter 51 raised its floor to 1.26 but uses none of
# the API or protocol versions added there (#1527). Lowers the meson floor only.
Patch101: mutter-el10-wayland-1.25.patch

BuildRequires: gcc
BuildRequires: gcc-c++
BuildRequires: cvt
BuildRequires: desktop-file-utils
BuildRequires: mesa-libEGL-devel
BuildRequires: mesa-libGLES-devel
BuildRequires: mesa-libGL-devel
BuildRequires: mesa-libgbm-devel
BuildRequires: pam-devel
BuildRequires: pkgconfig(bash-completion)
BuildRequires: pkgconfig(colord) >= %{colord_version}
BuildRequires: pkgconfig(glib-2.0) >= %{glib_version}
BuildRequires: pkgconfig(gobject-introspection-1.0) >= %{gobject_introspection_version}
BuildRequires: pkgconfig(sm)
BuildRequires: pkgconfig(lcms2) >= %{lcms2_version}
BuildRequires: pkgconfig(libadwaita-1)
BuildRequires: pkgconfig(libwacom)
BuildRequires: pkgconfig(xkbcommon)
BuildRequires: pkgconfig(glesv2)
BuildRequires: pkgconfig(graphene-gobject-1.0)
BuildRequires: pkgconfig(libdisplay-info)
BuildRequires: pkgconfig(libpipewire-0.3) >= %{pipewire_version}
BuildRequires: pkgconfig(sysprof-capture-4)
BuildRequires: pkgconfig(libsystemd)
BuildRequires: pkgconfig(umockdev-1.0)
BuildRequires: python3-argcomplete
BuildRequires: python3-docutils
# Bootstrap requirements
BuildRequires: gettext-devel git-core
# libcanberra-devel on EL10 pulls in libcanberra-gtk3 which requires gtk3 (removed)
BuildRequires: pkgconfig(libcanberra)
BuildRequires: pkgconfig(gsettings-desktop-schemas) >= %{gsettings_desktop_schemas_version}
BuildRequires: pkgconfig(gtk4) >= %{gtk4_version}
BuildRequires: pkgconfig(gnome-settings-daemon)
BuildRequires: meson
BuildRequires: pkgconfig(gbm)
BuildRequires: pkgconfig(glycin-2)
BuildRequires: pkgconfig(gnome-desktop-4)
BuildRequires: pkgconfig(gudev-1.0)
BuildRequires: pkgconfig(libdrm) >= %{libdrm_version}
BuildRequires: pkgconfig(libei-1.0) >= %{libei_version}
BuildRequires: pkgconfig(libeis-1.0) >= %{libei_version}
BuildRequires: pkgconfig(libstartup-notification-1.0)
BuildRequires: pkgconfig(wayland-protocols) >= %{wayland_protocols_version}
BuildRequires: pkgconfig(wayland-server) >= %{wayland_server_version}
BuildRequires: sysprof-devel

BuildRequires: pkgconfig(libinput) >= %{libinput_version}
BuildRequires: pkgconfig(pixman-1) >= %{pixman_version}
BuildRequires: pkgconfig(xwayland)
BuildRequires: pkgconfig(libdecor-0)
BuildRequires: pkgconfig(atk)

BuildRequires: python3-dbusmock

Requires: gnome-control-center-filesystem
Requires: glib2%{?_isa} >= %{glib_version}
Requires: gsettings-desktop-schemas%{?_isa} >= %{gsettings_desktop_schemas_version}
Requires: gnome-settings-daemon
Requires: gtk4%{?_isa} >= %{gtk4_version}
Requires: libeis%{?_isa} >= %{libei_version}
Requires: libinput%{?_isa} >= %{libinput_version}
Requires: pipewire%{_isa} >= %{pipewire_version}
Requires: startup-notification
Requires: dbus
Requires: python3-argcomplete

# Need common
Requires: %{name}-common = %{version}-%{release}

Recommends: mesa-dri-drivers%{?_isa}

Provides: firstboot(windowmanager) = mutter

# Cogl and Clutter were forked at these versions, but have diverged
# significantly since then.
Provides: bundled(cogl) = 1.22.0
Provides: bundled(clutter) = 1.26.0

Conflicts: mutter < 45~beta.1-2

# Make sure dnf updates gnome-shell together with this package; otherwise we
# might end up with broken gnome-shell installations due to mutter ABI changes.
Conflicts: gnome-shell < 45~rc

%description
Mutter is a window and compositing manager that displays and manages
your desktop via OpenGL. Mutter combines a sophisticated display engine
using the Clutter toolkit with solid window-management logic inherited
from the Metacity window manager.

While Mutter can be used stand-alone, it is primarily intended to be
used as the display core of a larger system such as GNOME Shell. For
this reason, Mutter is very extensible via plugins, which are used both
to add fancy visual effects and to rework the window management
behaviors to meet the needs of the environment.

%package common
Summary: Common files used by %{name} and forks of %{name}
BuildArch: noarch
Conflicts: mutter < 45~beta.1-2

%description common
Common files used by Mutter and soft forks of Mutter

%package devel
Summary: Development package for %{name}
Requires: %{name}%{?_isa} = %{version}-%{release}
Requires: libei%{?_isa} >= %{libei_version}
# for EGL/eglmesaext.h that's included from public cogl-egl-defines.h header
Requires: mesa-libEGL-devel

%description devel
Header files and libraries for developing Mutter plugins. Also includes
utilities for testing Metacity/Mutter themes.

%package  tests
Summary:  Tests for the %{name} package
Requires: %{name}-devel%{?_isa} = %{version}-%{release}
Requires: %{name}%{?_isa} = %{version}-%{release}
Requires: gtk3%{?_isa} >= %{gtk3_version}
Requires: libei%{?_isa} >= %{libei_version}

%description tests
The %{name}-tests package contains tests that can be used to verify
the functionality of the installed %{name} package.

%package devkit
Summary: Mutter Development Kit
Requires: %{name}%{?_isa} = %{version}-%{release}

%description devkit
Viewer for nested mutter instances.

%prep
%autosetup -n %{name}-%{tarball_version} -N
# Patches up to 99 apply everywhere; 100 and up are distribution-specific.
%autopatch -p1 -M 99
%if 0%{?rhel}
%patch -P 100 -p1
%patch -P 101 -p1
%endif

%build
# mutter 51 dropped the egl_device option along with EGLStream support;
# 51.beta's meson.options has no such key and meson hard-errors on it
# ("Unknown option: egl_device"). Verified against the 51.beta tarball.
meson setup --prefix=/usr --libdir=/usr/lib64 --buildtype=plain build
meson compile -C build

%install
DESTDIR=%{buildroot} meson install -C build

%find_lang %{name}

%files -f %{name}.lang
%license COPYING
%doc NEWS
%{_bindir}/gdctl
%{_bindir}/gnome-service-client
%{_bindir}/mutter
%{_datadir}/polkit-1/actions/org.gnome.mutter.*.policy
%{_libdir}/lib*.so.*
%{_libdir}/mutter-%{mutter_api_version}/
%exclude %{_libdir}/mutter-%{mutter_api_version}/*.gir
%{_libexecdir}/mutter-backlight-helper
%{_libexecdir}/mutter-x11-frames
%{_mandir}/man1/mutter.1*
%{_mandir}/man1/gdctl.1*
%{_mandir}/man1/gnome-service-client.1*
%{bash_completions_dir}/gdctl

%files common
%{_datadir}/GConf/gsettings/mutter-schemas.convert
%{_datadir}/glib-2.0/schemas/org.gnome.mutter.gschema.xml
%{_datadir}/glib-2.0/schemas/org.gnome.mutter.wayland.gschema.xml
# data/meson.build's schema_xmls installs exactly three schemas; this one
# was missing. Confirmed against gitlab.gnome.org/GNOME/mutter at tag
# 51.beta -- an actual build otherwise fails with "Installed (but
# unpackaged) file(s) found" for it.
%{_datadir}/glib-2.0/schemas/org.gnome.mutter.experimental.gschema.xml
%{_datadir}/gnome-control-center/keybindings/50-mutter-*.xml
%{_udevrulesdir}/61-mutter.rules

%files devel
%{_includedir}/mutter-%{mutter_api_version}/
%{_libdir}/lib*.so
%{_libdir}/mutter-%{mutter_api_version}/*.gir
%{_libdir}/pkgconfig/*

%files tests
%{_datadir}/installed-tests/mutter-%{mutter_api_version}
%{_datadir}/mutter-%{mutter_api_version}/tests
%{_libexecdir}/installed-tests/mutter-%{mutter_api_version}

%files devkit
%{_datadir}/applications/org.gnome.Mutter.Mdk.desktop
%{_datadir}/glib-2.0/schemas/org.gnome.mutter.devkit.gschema.xml
%{_datadir}/icons/hicolor/*/apps/org.gnome.Mutter.Mdk*
%{_libexecdir}/mutter-devkit

%changelog
* Sat Oct 03 2026 unknown <unknown@users.noreply.github.com> - 51.0-1
- Update to the GNOME 51 stable release

* Tue Aug 25 2026 James Reilly <jreilly1821@gmail.com> - 51~beta-1
- Update to 51.beta (GNOME 51 beta cycle)

* Sat Mar 28 2026 James Reilly <jreilly1821@gmail.com> - 50.0-4
- Update to 50.0 (GNOME 50 stable release)
- Track F44 branch instead of rawhide
- Fix %%autosetup -n to use %%{tarball_version} macro instead of hardcoded mutter-50.rc
- EL10: preserve explicit meson setup invocations and extra BuildRequires

* Sat Mar 14 2026 James Reilly <jreilly1821@gmail.com> - 50~rc-3
- Add missing atk and libdecor BuildRequires
- Enable libcanberra BuildRequires (now GTK3-free)
* Sat Mar 14 2026 James Reilly <jreilly1821@gmail.com> - 50~rc-2
- Fix: move meson setup/compile from %%prep to %%build
- EL10: gate libcanberra BuildRequires behind %if !0%?rhel (pulls in gtk3)
