# Based on X11:Pantheon switchboard-plug-useraccounts 8.0.1:
# https://api.opensuse.org/public/source/X11:Pantheon/switchboard-plug-useraccounts/switchboard-plug-useraccounts.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use the Arch package name with the same upstream release, and add Fedora service providers.
%global appid io.elementary.settings.useraccounts
%global source_sha256 cd22e0cd5649fe3842b81d4d364f1f7cb7eb3d194d76775f7ef56099bb2df9b2

Name:           switchboard-plug-user-accounts
Version:        8.0.1
Release:        1%{?dist}
Summary:        Manage local user accounts
License:        GPL-2.0-or-later AND GPL-3.0-only AND GPL-3.0-or-later
URL:            https://github.com/elementary/settings-useraccounts
Source0:        https://codeload.github.com/elementary/settings-useraccounts/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(gnome-desktop-4)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(pwquality)
BuildRequires:  pkgconfig(switchboard-3)
Requires:       switchboard%{?_isa}
Requires:       /usr/bin/passwd
Requires:       accountsservice
Requires:       polkit

%description
Create and modify local user accounts and passwords.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-useraccounts-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/system/libuseraccounts.so
%{_libdir}/switchboard-3/system/useraccounts/
%{_datadir}/metainfo/%{appid}.metainfo.xml
%{_datadir}/polkit-1/actions/%{appid}.policy

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.1-1
- Package the User Accounts plug for Fedora 44.
