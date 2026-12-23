Name:           switchboard-plug-power
Version:        8.1.0
Release:        1%{?dist}
Summary:        Switchboard Power plug
License:        GPL-2.0-or-later
URL:            https://github.com/elementary/settings-power
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 9c5eb60889006bf053bce4503c9ac17a388ac72f364d2d38356813e7f40b9cdc

# Reference packaging: Arch Linux 8.1.0-2
#   https://gitlab.archlinux.org/archlinux/packaging/packages/switchboard-plug-power
#   commit 955c05c12c75c89e7ecefcfabe8431b6d522ebcb
# Fedora 44 changes:
#   - The last 8.x release: 9.0.0 follows gala 9, and Fedora 44 has gala 8.
#   - Requires the packages that own the schemas it opens: GLib aborts
#     Switchboard when one is missing.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(dbus-1)
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       gnome-settings-daemon
Requires:       gsettings-desktop-schemas
Requires:       polkit
Requires:       upower
Requires:       wingpanel-indicator-power

%description
Configures the brightness, the power profile and what the power button does.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-power-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.power

%files -f io.elementary.settings.power.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libpower.so
%{_metainfodir}/io.elementary.settings.power.metainfo.xml
%{_libexecdir}/io.elementary.logind.helper
%{_datadir}/dbus-1/system-services/io.elementary.logind.helper.service
%{_datadir}/dbus-1/system.d/io.elementary.logind.helper.conf
%{_datadir}/polkit-1/actions/io.elementary.settings.power.policy

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.1.0-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
