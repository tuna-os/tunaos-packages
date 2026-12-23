Name:           switchboard-plug-user-accounts
Version:        8.0.1
Release:        1%{?dist}
Summary:        Switchboard User Accounts plug
License:        GPL-3.0-or-later AND LGPL-3.0-or-later
URL:            https://github.com/elementary/settings-useraccounts
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 cd22e0cd5649fe3842b81d4d364f1f7cb7eb3d194d76775f7ef56099bb2df9b2

# Reference packaging: Arch Linux 8.0.1-4
#   https://gitlab.archlinux.org/archlinux/packaging/packages/switchboard-plug-user-accounts
#   commit ca85aad73191e9b47cbd561248816b3161038a8b
# Fedora 44 changes:
#   - The last 8.x release: 9.0.0 follows gala 9, and Fedora 44 has gala 8.
#   - Requires accountsservice, which changes the accounts.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(gee-0.8)
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gnome-desktop-4)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(pwquality)
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       accountsservice
Requires:       polkit

%description
Adds, changes and removes local user accounts.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-useraccounts-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.useraccounts

%files -f io.elementary.settings.useraccounts.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/system/libuseraccounts.so
%{_metainfodir}/io.elementary.settings.useraccounts.metainfo.xml
%dir %{_libdir}/switchboard-3/system/useraccounts
%{_libdir}/switchboard-3/system/useraccounts/guest-session-toggle
%{_datadir}/polkit-1/actions/io.elementary.settings.useraccounts.policy

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.1-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
