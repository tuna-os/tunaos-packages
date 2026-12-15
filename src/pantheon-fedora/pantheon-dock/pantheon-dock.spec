# Packaging reference: https://src.opensuse.org/pool/pantheon-dock (8.3.3, c70a847).
# Fedora: declare GTK backends and protocol scanner explicitly; use RPM locale
# ownership instead of SUSE's language subpackage and fdupes.
%global appid io.elementary.dock
%global source_sha256 e397d49110a91ef352e17c78b423aa966b8b12ea67c60765eea540abcd8c5cd5

Name:           pantheon-dock
Version:        8.3.3
Release:        1%{?dist}
Summary:        App launcher and window switcher for Pantheon
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/dock
Source0:        %{url}/archive/refs/tags/%{version}.tar.gz#/dock-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(gio-2.0) >= 2.74
BuildRequires:  pkgconfig(gio-unix-2.0) >= 2.74
BuildRequires:  pkgconfig(granite-7) >= 7.7.0
BuildRequires:  pkgconfig(gtk4) >= 4.14
BuildRequires:  pkgconfig(gtk4-wayland)
BuildRequires:  pkgconfig(gtk4-x11)
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(wayland-client)
BuildRequires:  pkgconfig(wayland-scanner)
BuildRequires:  pkgconfig(x11)

%description
Pantheon's dock launches applications and switches between windows and workspaces.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum -c -
%autosetup -n dock-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang %{appid}

%files -f %{appid}.lang
%license LICENSE
%doc README.md
%{_bindir}/%{appid}
%{_datadir}/glib-2.0/schemas/%{appid}.gschema.xml
%{_datadir}/metainfo/%{appid}.metainfo.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.3.3-1
- Package the Pantheon dock for Fedora 44.
