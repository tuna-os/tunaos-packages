Name:           switchboard-plug-security-privacy
Version:        8.0.3
Release:        1%{?dist}
Summary:        Switchboard Security & Privacy plug
License:        LGPL-3.0-or-later AND GPL-2.0-or-later
URL:            https://github.com/elementary/settings-security-privacy
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 64159bb1397e785b69f24ced3d7cb8c5544b5b78cf1fe08c78876ef7def0ba15

# Reference packaging: Arch Linux 8.0.2-2
#   https://gitlab.archlinux.org/archlinux/packaging/packages/switchboard-plug-security-privacy
#   commit 06b7201c1bf9d64cc9bc604dc66c03823881ba5c
# Fedora 44 changes:
#   - 8.0.3, one release after the reference.
#   - Requires the packages that own the schemas it opens: GLib aborts
#     Switchboard when one is missing.
#   - The firewall page configures ufw. Fedora uses firewalld, so ufw is not a
#     dependency.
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
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(switchboard-3)
BuildRequires:  pkgconfig(zeitgeist-2.0)

Requires:       switchboard%{?_isa}
Requires:       elementary-settings-daemon
Requires:       gala
Requires:       gsettings-desktop-schemas
Requires:       polkit
Requires:       zeitgeist

%description
Configures the history, the screen lock, the location services and the
housekeeping.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-security-privacy-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.security-privacy

%files -f io.elementary.settings.security-privacy.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/personal/libsecurity-privacy.so
%{_metainfodir}/io.elementary.settings.security-privacy.metainfo.xml
%{_libdir}/switchboard-3/personal/security-privacy-plug-helper
%{_datadir}/glib-2.0/schemas/io.elementary.settings.security-privacy.gschema.xml
%{_datadir}/polkit-1/actions/io.elementary.settings.security-privacy.policy

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.3-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
