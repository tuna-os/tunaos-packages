# Packaging references:
# https://src.opensuse.org/pool/pantheon-quick-settings/src/commit/e6a5b00 (1.2.0)
# https://gitlab.archlinux.org/archlinux/packaging/packages/pantheon-quick-settings/-/blob/e2f6690/PKGBUILD (1.4.0)
# Fedora 44: use 1.4.0 without Arch's GTK4 cherry-picks to match Wingpanel,
# bundle translations, and use Fedora's service and schema package names.
%global __provides_exclude_from ^%{_libdir}/wingpanel/.*\\.so$
%global appid io.elementary.quick-settings
%global source_sha256 863f9457b6d6013a7d171ccb6fc99cb0ce5835d07f4aaa9bb72541ea31700e52

Name:           pantheon-quick-settings
Version:        1.4.0
Release:        1%{?dist}
Summary:        Quick Settings indicator for Wingpanel
# The Wayland protocol used to generate the client code is LGPL-2.1-or-later.
License:        GPL-3.0-or-later AND GPL-2.0-or-later AND LGPL-2.1-or-later
URL:            https://github.com/elementary/quick-settings
Source0:        %{url}/archive/%{version}/quick-settings-%{version}.tar.gz

BuildRequires:  coreutils
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  libappstream-glib
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(gdk-wayland-3.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gmodule-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite) >= 6.0.0
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libhandy-1) >= 1.0
BuildRequires:  pkgconfig(libportal)
BuildRequires:  pkgconfig(packagekit-glib2)
BuildRequires:  pkgconfig(wayland-client)
BuildRequires:  pkgconfig(wayland-scanner)
BuildRequires:  pkgconfig(wingpanel) >= 8.0.4

Requires:       accountsservice
Requires:       dconf
Requires:       elementary-settings-daemon
Requires:       gnome-settings-daemon
Requires:       gsettings-desktop-schemas
Requires:       PackageKit
Requires:       wingpanel%{?_isa}
Recommends:     iio-sensor-proxy

%description
Access frequently used settings, accessibility controls and session actions
from Wingpanel and the Pantheon greeter.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum --check --strict
%autosetup -n quick-settings-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}
# Fedora's AppStream validator rejects stock icons on addons.
sed -i '/icon type="stock"/d' %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml

%check
appstream-util validate-relax --nonet %{buildroot}%{_metainfodir}/%{appid}.metainfo.xml

%files -f %{appid}.lang
%license LICENSE
%doc README.md
%{_libdir}/wingpanel/libquick-settings.so
%{_datadir}/glib-2.0/schemas/quick-settings.gschema.xml
%{_metainfodir}/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 1.4.0-1
- Package Quick Settings for Fedora 44.
