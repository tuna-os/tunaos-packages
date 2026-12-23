Name:           switchboard-plug-about
Version:        8.2.3
Release:        1%{?dist}
Summary:        Switchboard System Information plug
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/settings-system
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 cb89517e7e00b42ccbe42df0b4122438e5751b5bfdfe155c84c2c2fb51528c3f

# Reference packaging: openSUSE Factory 8.2.3
#   https://src.opensuse.org/pool/switchboard-plug-about
#   commit 57d73464a51f085904e8ab0a5b3f3914cafd9fd20cba07c927afeb5304064f51
# Fedora 44 changes:
#   - Requires the packages that own the schemas it opens: GLib aborts
#     Switchboard when one is missing.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(appstream)
BuildRequires:  pkgconfig(fwupd)
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(gudev-1.0)
BuildRequires:  pkgconfig(json-glib-1.0)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(libgtop-2.0)
BuildRequires:  pkgconfig(libsoup-3.0)
BuildRequires:  pkgconfig(packagekit-glib2)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(switchboard-3)
BuildRequires:  pkgconfig(udisks2)

Requires:       switchboard%{?_isa}
Requires:       elementary-settings-daemon
Requires:       switcheroo-control

%description
Shows the operating system, the hardware and the firmware, and installs
updates.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-system-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.system

%files -f io.elementary.settings.system.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libsystem.so
%{_metainfodir}/io.elementary.settings.system.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.2.3-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
