# Based on X11:Pantheon switchboard-plug-security-privacy 8.0.2:
# https://api.opensuse.org/public/source/X11:Pantheon/switchboard-plug-security-privacy/switchboard-plug-security-privacy.spec
# Fedora owns the shared ABI directories in switchboard and uses RPM file triggers.
# Use Fedora build and runtime providers for the upstream plug.
%global appid io.elementary.settings.security-privacy
%global source_sha256 a0af3241fc089a3fc9fad5b7ede8811da0d41953c71a63be021b61fe153f76a3

Name:           switchboard-plug-security-privacy
Version:        8.0.2
Release:        1%{?dist}
Summary:        Switchboard Security and Privacy Plug for Pantheon
License:        LGPL-2.0-or-later AND LGPL-3.0-or-later
URL:            https://github.com/elementary/settings-security-privacy
Source0:        https://codeload.github.com/elementary/settings-security-privacy/tar.gz/refs/tags/%{version}#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  pkgconf-pkg-config
BuildRequires:  vala
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4) >= 4.10
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(switchboard-3)
BuildRequires:  pkgconfig(zeitgeist-2.0)
Requires:       switchboard%{?_isa}
Requires:       elementary-settings-daemon
Requires:       gala
Requires:       gsettings-desktop-schemas
Requires:       polkit
Requires:       xdg-desktop-portal
Requires:       zeitgeist

%description
Configure the screen lock, privacy and activity history.

%prep
printf '%%s  %%s\n' '%{source_sha256}' '%{SOURCE0}' | sha256sum -c -
%autosetup -n settings-security-privacy-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/personal/{libsecurity-privacy.so,security-privacy-plug-helper}
%{_datadir}/glib-2.0/schemas/%{appid}.gschema.xml
%{_datadir}/metainfo/%{appid}.metainfo.xml
%{_datadir}/polkit-1/actions/%{appid}.policy

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Package the Security & Privacy plug for Fedora 44.
