Name:           switchboard-plug-notifications
Version:        8.0.1
Release:        1%{?dist}
Summary:        Switchboard Notifications plug
License:        GPL-2.0-or-later
URL:            https://github.com/elementary/settings-notifications
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 ad3cf69f9a55f185ec6af192790608e9c4c6b2921b248158f9bd2bc41015cedb

# Reference packaging: openSUSE Factory 8.0.1
#   https://src.opensuse.org/pool/switchboard-plug-notifications
#   commit 984e3283240230829648afcf65a693812293235afc1c8d38ac65cb5e82452a33
# Fedora 44 changes:
#   - Requires elementary-notifications. Without its schema, the plug opens a
#     gala schema that gala 8.4 does not have, and GLib aborts Switchboard.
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
Requires:       elementary-notifications

%description
Configures the notifications of each application.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-notifications-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.notifications

%files -f io.elementary.settings.notifications.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/personal/libnotifications.so
%{_metainfodir}/io.elementary.settings.notifications.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.1-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
