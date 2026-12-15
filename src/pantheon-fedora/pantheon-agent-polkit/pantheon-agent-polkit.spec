# Packaging reference: https://src.opensuse.org/pool/pantheon-agent-polkit (8.1.0, 3dc9001).
# Fedora: let Pantheon start its agent without a system-wide preset, and stop
# the unit with the graphical session even when the user manager lingers.
%global appid io.elementary.desktop.agent-polkit
%global source_sha256 367cddbdccd3ba45ee22b375c21a2f5010f25a72dfe7ec051956618ce81ea601

Name:           pantheon-agent-polkit
Version:        8.1.0
Release:        1%{?dist}
Summary:        Polkit authentication agent for Pantheon
License:        LGPL-2.1-or-later
URL:            https://github.com/elementary/pantheon-agent-polkit
Source0:        %{url}/archive/refs/tags/%{version}.tar.gz#/%{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  systemd-rpm-macros
BuildRequires:  vala
BuildRequires:  pkgconfig(gcr-4)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(granite-7) >= 7.7.0
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(pantheon-wayland-1) >= 1.1.0
BuildRequires:  pkgconfig(polkit-agent-1)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(systemd)
Requires:       polkit

%description
Provides Pantheon's graphical authorization prompt for polkit actions.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum -c -
%autosetup
sed -i '/^After=gnome-session-initialized.target$/a PartOf=graphical-session.target' \
    data/agent-polkit-daemon.service.in

%build
%meson -Dsystemduserunitdir=%{_userunitdir}
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license COPYING
%doc README.md
%dir %{_libexecdir}/policykit-1-pantheon
%{_libexecdir}/policykit-1-pantheon/%{appid}
%{_datadir}/applications/%{appid}.desktop
%{_datadir}/metainfo/%{appid}.metainfo.xml
%{_userunitdir}/%{appid}.service

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.1.0-1
- Package the Pantheon polkit agent for Fedora 44.
