Name:           pantheon-stylesheet
Version:        8.2.2
Release:        1%{?dist}
Summary:        GTK stylesheet for Pantheon
License:        GPL-3.0-or-later
URL:            https://github.com/elementary/stylesheet
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 b5f016c9e7c528d18bb1fa7a405bc294af336a9d967574a66eb22e5fffb89aa9

# Reference packaging: openSUSE Factory 8.2.2
#   https://src.opensuse.org/pool/pantheon-stylesheet
#   commit e9c4c8335c42178856c3ac90df32824be170e0ec79d3f32ac962277b7e541cf7
# Fedora 44 changes:
#   - Not in the list of tunaos-packages#1262. pantheon-default-settings
#     selects this theme and Fedora 44 does not have it.

BuildArch:      noarch

BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  sassc

%description
The GTK 3 and GTK 4 themes that Pantheon uses, one for each accent color.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n stylesheet-%{version}

%build
%meson
%meson_build

%install
%meson_install

%files
%license COPYING
%doc README.md
%{_datadir}/themes/io.elementary.stylesheet.*/
%{_metainfodir}/io.elementary.stylesheet.appdata.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.2.2-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
