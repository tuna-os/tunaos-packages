Name:           wingpanel-indicator-nightlight
Version:        2.1.3
Release:        1%{?dist}
Summary:        Night Light Indicator for wingpanel
License:        GPL-2.0-or-later
URL:            https://github.com/elementary/wingpanel-indicator-nightlight
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 409d4f693cd86fa4bf06377ff2609df6b4c6fd07e40fc4e03af9450dcde58c57

# Reference packaging: openSUSE Factory 2.1.3
#   https://src.opensuse.org/pool/wingpanel-indicator-nightlight
#   commit 0151c7884c9078f91e6f092b5f4d1d70b8b699dc0c80976a9494ac1c79ac42d0
# Fedora 44 changes:
#   - The wingpanel 8 release: Fedora 44 has the GTK 3 wingpanel 8 API, and
#     upstream main needs wingpanel 9.
#   - Requires gnome-settings-daemon, which owns the night light service and
#     schema.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite)
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(wingpanel)

Requires:       wingpanel%{?_isa}
Requires:       gnome-settings-daemon

%description
Shows the state of the night light in wingpanel and snoozes it.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n panel-nightlight-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang nightlight-indicator

%files -f nightlight-indicator.lang
%license COPYING
%doc README.md
%{_libdir}/wingpanel/libnightlight.so
%{_metainfodir}/io.elementary.wingpanel.nightlight.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 2.1.3-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
