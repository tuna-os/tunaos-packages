Name:           pantheon-quick-settings
Version:        1.4.0
Release:        1%{?dist}
Summary:        Quick Settings Indicator for wingpanel
License:        GPL-3.0-or-later AND GPL-2.0-or-later
URL:            https://github.com/elementary/quick-settings
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 863f9457b6d6013a7d171ccb6fc99cb0ce5835d07f4aaa9bb72541ea31700e52

# Reference packaging: openSUSE Factory 1.2.0
#   https://src.opensuse.org/pool/pantheon-quick-settings
#   commit e6a5b0098cfbda2e65cac21da594b72b188ad5e0bcc6d7ac0a43d8a6e2d92917
# Fedora 44 changes:
#   - The 1.4.0 tag, the last release for the GTK 3 wingpanel 8 that Fedora 44
#     has.
#   - Requires the packages that own the schemas it opens (GLib aborts
#     wingpanel when one is missing), and accountsservice for the user list.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(gdk-wayland-3.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite)
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libhandy-1)
BuildRequires:  pkgconfig(libportal)
BuildRequires:  pkgconfig(packagekit-glib2)
BuildRequires:  pkgconfig(wayland-client)
BuildRequires:  pkgconfig(wayland-scanner)
BuildRequires:  pkgconfig(wingpanel)

Requires:       wingpanel%{?_isa}
Requires:       accountsservice
Requires:       elementary-settings-daemon
Requires:       gnome-settings-daemon
Requires:       gsettings-desktop-schemas

%description
The wingpanel menu with the common toggles, the user list, and the session
actions: lock, log out, suspend and shut down.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n quick-settings-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.quick-settings

%files -f io.elementary.quick-settings.lang
%license LICENSE
%doc README.md
%{_libdir}/wingpanel/libquick-settings.so
%{_datadir}/glib-2.0/schemas/quick-settings.gschema.xml
%{_metainfodir}/io.elementary.quick-settings.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 1.4.0-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
