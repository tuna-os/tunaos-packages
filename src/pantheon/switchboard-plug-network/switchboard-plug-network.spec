Name:           switchboard-plug-network
Version:        8.2.0
Release:        1%{?dist}
Summary:        Switchboard Network plug
License:        LGPL-2.1-or-later AND GPL-3.0-or-later
URL:            https://github.com/elementary/settings-network
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 580bf82039f60689db711c46d87cc9d858791d44333450e773f9d3ae474e8ef2

# Reference packaging: openSUSE Factory 8.2.0
#   https://src.opensuse.org/pool/switchboard-plug-network
#   commit 69186dec40de7afa02465d0ce1fc6406b2d4bb028659e444bac3709fdd65ee16
# Fedora 44 changes:
#   - Requires nm-connection-editor, which the plug opens for the advanced
#     settings. Fedora has it in its own package.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(gobject-introspection-1.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(libnm)
BuildRequires:  pkgconfig(libnma-gtk4)
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       gsettings-desktop-schemas
Requires:       NetworkManager
Requires:       nm-connection-editor

%description
Configures wired, wireless, VPN and proxy connections.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-network-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.network

%files -f io.elementary.settings.network.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/network/libnetwork.so
%{_metainfodir}/io.elementary.settings.network.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.2.0-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
