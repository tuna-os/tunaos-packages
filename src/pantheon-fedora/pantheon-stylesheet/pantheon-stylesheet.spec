# Packaging reference: https://src.opensuse.org/pool/pantheon-stylesheet (8.2.2, e9c4c83).
# Fedora: no elementary-theme replacement/obsoletion; keep the theme selectable
# rather than setting a global GTK theme.
%global appid io.elementary.stylesheet
%global source_sha256 b5f016c9e7c528d18bb1fa7a405bc294af336a9d967574a66eb22e5fffb89aa9

Name:           pantheon-stylesheet
Version:        8.2.2
Release:        1%{?dist}
Summary:        GTK theme for Pantheon
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/stylesheet
Source0:        %{url}/archive/refs/tags/%{version}.tar.gz#/stylesheet-%{version}.tar.gz
BuildArch:      noarch

BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  python3
BuildRequires:  sassc

%description
The upstream elementary GTK theme with light and dark accent variants.

%prep
echo '%{source_sha256}  %{SOURCE0}' | sha256sum -c -
%autosetup -n stylesheet-%{version}

%build
%meson
%meson_build

%install
%meson_install

%files
%license COPYING
%doc README.md
%{_datadir}/themes/%{appid}.*
%{_datadir}/metainfo/%{appid}.appdata.xml

%changelog
* Tue Dec 15 2026 TunaOS Packages <packages@tunaos.org> - 8.2.2-1
- Package the Pantheon stylesheet for Fedora 44.
