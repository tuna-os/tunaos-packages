Name:           pantheon-initial-setup
Version:        8.0.1
Release:        1%{?dist}
Summary:        Pantheon Initial Setup
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/initial-setup
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 c380bafb4415ff0b04b892f3a3eb74c9c4c629c650debceaae553ed2f71b458d

# Reference packaging: Arch Linux 8.0.1-2
#   https://gitlab.archlinux.org/archlinux/packaging/packages/pantheon-initial-setup
#   commit ac9580f86632ece72d0575994d340d4178436bcb
# Fedora 44 changes:
#   - Requires the packages that own the schemas it opens, and
#     accountsservice, which creates the account.
#   - The translations stay in the main package.

BuildRequires:  desktop-file-utils
BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(gee-0.8)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(gtk4-wayland)
BuildRequires:  pkgconfig(gtk4-x11)
BuildRequires:  pkgconfig(iso-codes)
BuildRequires:  pkgconfig(json-glib-1.0)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(pantheon-wayland-1)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(pwquality)
BuildRequires:  pkgconfig(x11)
BuildRequires:  pkgconfig(xkbregistry)

Requires:       accountsservice
Requires:       gnome-settings-daemon
Requires:       gsettings-desktop-schemas
Requires:       hicolor-icon-theme
Requires:       polkit

%description
Sets the language and keyboard and creates the first user account. The
Pantheon greeter starts it when there is no user.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n initial-setup-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.initial-setup

%files -f io.elementary.initial-setup.lang
%license COPYING
%doc README.md
%{_bindir}/io.elementary.initial-setup
%{_datadir}/applications/io.elementary.initial-setup.desktop
%{_datadir}/icons/hicolor/*/apps/io.elementary.initial-setup.svg
%{_datadir}/polkit-1/rules.d/io.elementary.initial-setup.rules
%{_metainfodir}/io.elementary.initial-setup.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.1-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
