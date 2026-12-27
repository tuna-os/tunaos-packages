Name:           wingpanel-indicator-notifications
Version:        7.1.1
Release:        1%{?dist}
Summary:        Notifications Indicator for wingpanel
License:        LGPL-2.1-or-later AND GPL-2.0-or-later
URL:            https://github.com/elementary/wingpanel-indicator-notifications
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 be67c607bc2cba244c7fdb2be617b6a1dc12498a5e4615f50cedb7a801b17640

# Reference packaging: openSUSE Factory 7.1.1
#   https://src.opensuse.org/pool/wingpanel-indicator-notifications
#   commit 7f9c51b87576f9750ae65d7601fc4fe14cae282c7198bb0f7370ffb6f38dbd46
# Fedora 44 changes:
#   - The wingpanel 8 release: Fedora 44 has the GTK 3 wingpanel 8 API, and
#     upstream main needs wingpanel 9.
#   - Requires elementary-notifications, the name Fedora gives the
#     notification server. It owns a schema that the indicator opens, and GLib
#     aborts wingpanel when a schema is missing.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite)
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libhandy-1)
BuildRequires:  pkgconfig(wingpanel)

Requires:       wingpanel%{?_isa}
Requires:       elementary-notifications

%description
Lists the notifications in wingpanel and controls "Do Not Disturb".

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n panel-notifications-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang notifications-indicator

%files -f notifications-indicator.lang
%license COPYING
%doc README.md
%{_libdir}/wingpanel/libnotifications.so
%{_metainfodir}/io.elementary.wingpanel.notifications.metainfo.xml
%{_datadir}/glib-2.0/schemas/io.elementary.wingpanel.notifications.gschema.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 7.1.1-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
