Name:           switchboard-plug-sharing
Version:        8.0.3
Release:        1%{?dist}
Summary:        Switchboard Sharing plug
License:        GPL-3.0-or-later AND GPL-2.0-or-later
URL:            https://github.com/elementary/settings-sharing
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 39b0f6773844f531577e0dfdf6d47466136bf4eb9e9ce2ed5338874fb1b5ecbf

# Reference packaging: openSUSE Factory 8.0.3
#   https://src.opensuse.org/pool/switchboard-plug-sharing
#   commit ef7e0a0e1b18400285bb63ff4bce71588da2e3f8f56aff6c19d352b6f6a21083
# Fedora 44 changes:
#   - Requires the packages that own the schemas it opens: GLib aborts
#     Switchboard when one is missing.
#   - rygel, the media server, is a weak dependency.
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
Requires:       pantheon-bluetooth-daemon
Recommends:     rygel

%description
Shares media on the local network and receives files with Bluetooth.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-sharing-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.sharing

%files -f io.elementary.settings.sharing.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/network/libio.elementary.settings.sharing.so
%{_metainfodir}/io.elementary.settings.sharing.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.3-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
