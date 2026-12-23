Name:           pantheon-default-settings
Version:        8.1.1
Release:        1%{?dist}
Summary:        Default settings for Pantheon
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/default-settings
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 cdfc8f21bd30544853f4af48ccf68f56b1271efcba8f34ea103665c8b593192e

# Reference packaging: Arch Linux 8.1.1-5
#   https://gitlab.archlinux.org/archlinux/packaging/packages/pantheon-default-settings
#   commit 9519a8ab3b782339b327fdcf08bc0ba875a1ffc5
# Fedora 44 changes:
#   - Like Arch, do not ship the files that change other desktops or the whole
#     system: /etc (sudoers, netplan, NetworkManager, GTK 4 settings and the
#     skeleton), the session installer entry and the CUPS test page.
#     libcupsfilters owns the test page path on Fedora.
#   - Like Arch, drop the media-keys "terminal" default, a key that
#     gnome-settings-daemon does not have, and install the overrides under a
#     unique name.
#   - The wallpaper is the Fedora default (desktop-backgrounds-compat),
#     because the elementary wallpapers are not packaged.
#   - Drop the "elementary" sound theme default: Fedora 44 does not have that
#     theme.
#   - Requires the themes and fonts that the defaults name, with their Fedora
#     package names.

BuildArch:      noarch

BuildRequires:  glib2-devel
BuildRequires:  meson
# Meson reads the install directories of the AccountsService files from these.
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(dbus-1)
BuildRequires:  pkgconfig(polkit-gobject-1)

Requires:       accountsservice
Requires:       desktop-backgrounds-compat
Requires:       elementary-icon-theme
Requires:       google-roboto-mono-fonts
Requires:       open-sans-fonts
Requires:       pantheon-stylesheet
Requires:       polkit
Requires:       rsms-inter-fonts
Recommends:     elementary-files-portal
Recommends:     xdg-desktop-portal-gtk

%description
The GSettings defaults of the Pantheon session, its portal configuration and
the AccountsService extension for its greeter.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n default-settings-%{version}
sed -i -e '/^terminal=/d' -e '/^\[org.gnome.desktop.sound:Pantheon\]$/,/^$/d' \
  overrides/default-settings.gschema.override.in

%build
%meson \
  -Dapparmor-profiles=false -Dappcenter-flatpak=false -Dgeoclue=false \
  -Ddefault-wallpaper=%{_datadir}/backgrounds/default.jxl \
  -Ddefault-wallpaper-dark=%{_datadir}/backgrounds/default-dark.jxl
%meson_build

%install
%meson_install
rm -r %{buildroot}%{_sysconfdir}
rm -r %{buildroot}%{_datadir}/applications %{buildroot}%{_datadir}/cups
mv %{buildroot}%{_datadir}/glib-2.0/schemas/{default-settings,00_io.elementary.pantheon}.gschema.override

%files
%license LICENSE
%doc README.md
%{_datadir}/accountsservice/interfaces/io.elementary.pantheon.AccountsService.xml
%{_datadir}/dbus-1/interfaces/io.elementary.pantheon.AccountsService.xml
%{_datadir}/glib-2.0/schemas/00_io.elementary.pantheon.gschema.override
%{_datadir}/polkit-1/actions/io.elementary.pantheon.AccountsService.policy
%dir %{_datadir}/xdg-desktop-portal
%{_datadir}/xdg-desktop-portal/pantheon-portals.conf

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.1.1-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
