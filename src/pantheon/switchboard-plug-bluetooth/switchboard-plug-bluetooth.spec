Name:           switchboard-plug-bluetooth
Version:        8.0.2
Release:        1%{?dist}
Summary:        Switchboard Bluetooth plug
License:        GPL-3.0-or-later AND LGPL-3.0-or-later
URL:            https://github.com/elementary/settings-bluetooth
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 518424aea186699ad20f3a8eb032254b571d46d5989249ab6ef4abaf7a935ab9

# Reference packaging: openSUSE Factory 8.0.2
#   https://src.opensuse.org/pool/switchboard-plug-bluetooth
#   commit fc120e7d63f0118729ca104f1782d243918c9f15733d9feedb211e625f89f6a7
# Fedora 44 changes:
#   - Requires the packages that own the schemas it opens: GLib aborts
#     Switchboard when one is missing.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       bluez
Requires:       pantheon-bluetooth-daemon

%description
Configures Bluetooth and pairs devices.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-bluetooth-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.bluetooth

%files -f io.elementary.settings.bluetooth.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/network/libbluetooth.so
%{_metainfodir}/io.elementary.settings.bluetooth.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
