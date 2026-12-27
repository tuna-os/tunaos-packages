Name:           pantheon-agent-polkit
Version:        8.1.0
Release:        1%{?dist}
Summary:        Pantheon Polkit Agent
License:        LGPL-2.1-or-later AND GPL-3.0-or-later
URL:            https://github.com/elementary/pantheon-agent-polkit
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 367cddbdccd3ba45ee22b375c21a2f5010f25a72dfe7ec051956618ce81ea601

# Reference packaging: openSUSE Factory 8.1.0
#   https://src.opensuse.org/pool/pantheon-agent-polkit
#   commit 3dc90011e9fe4f7e44906e47c576ae949b585a23727d4596613714afe3938d8a
# Fedora 44 changes:
#   - The systemd user unit is wanted by pantheon-session, so the scriptlets
#     only apply the Fedora presets.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  systemd-rpm-macros
BuildRequires:  vala
BuildRequires:  pkgconfig(gcr-4)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite-7)
BuildRequires:  pkgconfig(gtk4)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(pantheon-wayland-1)
BuildRequires:  pkgconfig(polkit-agent-1)
BuildRequires:  pkgconfig(polkit-gobject-1)
BuildRequires:  pkgconfig(systemd)

Requires:       polkit

%description
The dialog that asks for a password when an application needs administrator
permissions in the Pantheon session.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n pantheon-agent-polkit-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.desktop.agent-polkit

%post
%systemd_user_post io.elementary.desktop.agent-polkit.service

%preun
%systemd_user_preun io.elementary.desktop.agent-polkit.service

%postun
%systemd_user_postun io.elementary.desktop.agent-polkit.service

%files -f io.elementary.desktop.agent-polkit.lang
%license COPYING
%doc README.md
%dir %{_libexecdir}/policykit-1-pantheon
%{_libexecdir}/policykit-1-pantheon/io.elementary.desktop.agent-polkit
%{_userunitdir}/io.elementary.desktop.agent-polkit.service
%{_datadir}/applications/io.elementary.desktop.agent-polkit.desktop
%{_metainfodir}/io.elementary.desktop.agent-polkit.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.1.0-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
