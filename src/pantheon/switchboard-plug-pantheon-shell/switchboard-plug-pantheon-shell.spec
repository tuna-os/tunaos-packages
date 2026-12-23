Name:           switchboard-plug-pantheon-shell
Version:        8.3.0
Release:        1%{?dist}
Summary:        Switchboard Desktop plug
License:        GPL-3.0-or-later AND GPL-2.0-or-later
URL:            https://github.com/elementary/settings-desktop
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 84b5ebef666fcd4cf4262ebd38118df031f83bc84300806fbb79f680d4c65dca

# Reference packaging: openSUSE Factory 8.1.0
#   https://src.opensuse.org/pool/switchboard-plug-pantheon-shell
#   commit f5c4afbeb164d1d52eb5d3a8143af27cd1f3f2989f9a3b680d9001647a168069
# Fedora 44 changes:
#   - The last 8.x release: 9.0.0 follows gala 9, and Fedora 44 has gala 8.
#   - Requires the packages that own the schemas it opens: GLib aborts
#     Switchboard when one is missing.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gexiv2)
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       elementary-settings-daemon
Requires:       gala
Requires:       gsettings-desktop-schemas
Requires:       wingpanel

%description
Configures the wallpaper, the appearance, the panel and the hot corners.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-desktop-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.desktop

%files -f io.elementary.settings.desktop.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/personal/libdesktop.so
%{_metainfodir}/io.elementary.settings.desktop.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.3.0-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
