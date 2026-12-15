# Packaging reference: https://gitlab.archlinux.org/archlinux/packaging/packages/pantheon-default-settings/-/blob/main/PKGBUILD (8.1.1-5, 9519a8a).
# Fedora: install only the Pantheon-scoped GSettings and portal defaults and
# the AccountsService extension used by the greeter and initial setup. Use
# Fedora 44's wallpaper and leave GTK, sudo, CUPS and other OS defaults alone.
%global source_sha256 cdfc8f21bd30544853f4af48ccf68f56b1271efcba8f34ea103665c8b593192e
%global accounts_iface io.elementary.pantheon.AccountsService
%global wallpaper %{_datadir}/backgrounds/f44/default/f44-01

Name:           pantheon-default-settings
Version:        8.1.1
Release:        1%{?dist}
Summary:        Default settings for Pantheon
License:        GPL-3.0-only
URL:            https://github.com/elementary/default-settings
Source0:        %{url}/archive/refs/tags/%{version}.tar.gz#/default-settings-%{version}.tar.gz
BuildArch:      noarch

BuildRequires:  meson >= 1.3.0
BuildRequires:  pkgconfig(accountsservice)
BuildRequires:  pkgconfig(dbus-1)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(polkit-gobject-1)
Requires:       accountsservice
Requires:       dconf
Requires:       elementary-files-portal
Requires:       elementary-icon-theme
Requires:       f44-backgrounds-base
Requires:       google-roboto-mono-fonts
Requires:       gsettings-desktop-schemas
Requires:       jxl-pixbuf-loader
Requires:       open-sans-fonts
Requires:       pantheon-stylesheet
Requires:       polkit
Requires:       rsms-inter-fonts
Requires:       xdg-desktop-portal-gtk
Requires:       xdg-desktop-portal-pantheon

%description
Pantheon desktop preferences and its AccountsService integration.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum -c -
%autosetup -n default-settings-%{version}
# Fedora 44 has no Pantheon Terminal, elementary sound theme or Onboard policy.
sed -i -e '/^terminal=/d' -e '/^cursor-theme=/d' \
    -e '/^\[org.gnome.desktop.sound:Pantheon\]/,+1d' \
    -e '/^\[org.onboard:Pantheon\]/,+1d' overrides/default-settings.gschema.override.in

%build
%meson -Dapparmor-profiles=false -Dappcenter-flatpak=false -Dgeoclue=false \
    -Ddefault-wallpaper=%{wallpaper}-day.jxl \
    -Ddefault-wallpaper-dark=%{wallpaper}-night.jxl
%meson_build

%install
%meson_install
rm -r %{buildroot}%{_sysconfdir} %{buildroot}%{_datadir}/{applications,cups}
mv %{buildroot}%{_datadir}/glib-2.0/schemas/{default-settings,00_io.elementary.pantheon}.gschema.override

%files
%license LICENSE
%doc README.md
%{_datadir}/accountsservice/interfaces/%{accounts_iface}.xml
%{_datadir}/dbus-1/interfaces/%{accounts_iface}.xml
%{_datadir}/glib-2.0/schemas/00_io.elementary.pantheon.gschema.override
%{_datadir}/polkit-1/actions/%{accounts_iface}.policy
%{_datadir}/xdg-desktop-portal/pantheon-portals.conf

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.1.1-1
- Package Pantheon defaults without changing host-wide settings.
