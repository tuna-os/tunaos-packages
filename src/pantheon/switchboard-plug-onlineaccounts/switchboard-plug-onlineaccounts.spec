Name:           switchboard-plug-onlineaccounts
Version:        8.0.2
Release:        1%{?dist}
Summary:        Switchboard Online Accounts plug
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/settings-onlineaccounts
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 f0389e1ed119304daa9376eefc406171262fff6e6666f5d1d1b1133377763188

# Reference packaging: openSUSE Factory 8.0.2
#   https://src.opensuse.org/pool/switchboard-plug-onlineaccounts
#   commit e0e4241aa844bd1a794f817c3c6beb6bacb63a3a1f530252b002ae28a497fe2c
# Fedora 44 changes:
#   - Requires evolution-data-server, the service that stores the accounts.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(camel-1.2)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(libedataserver-1.2)
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       evolution-data-server
Requires:       hicolor-icon-theme

%description
Adds and removes online accounts for mail, calendars and tasks.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-onlineaccounts-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.onlineaccounts

%files -f io.elementary.settings.onlineaccounts.lang
%license LICENSE
%doc README.md
%{_libdir}/switchboard-3/network/libonlineaccounts.so
%{_metainfodir}/io.elementary.settings.onlineaccounts.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/io.elementary.settings.onlineaccounts.svg

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
