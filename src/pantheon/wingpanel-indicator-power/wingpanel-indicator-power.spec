Name:           wingpanel-indicator-power
Version:        8.0.2
Release:        1%{?dist}
Summary:        Power Indicator for wingpanel
License:        GPL-2.0-or-later
URL:            https://github.com/elementary/wingpanel-indicator-power
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 b5ce3e2243c2efc0519c075c7a99c627f9381d9d310e1a936eb7666e6e815d00

# Reference packaging: openSUSE Factory 8.0.2
#   https://src.opensuse.org/pool/wingpanel-indicator-power
#   commit befd8974b99ca1a0bca1a6be5e44f8a7dea1060db5c6a15afdaf6b6216098bd1
# Fedora 44 changes:
#   - The wingpanel 8 release: Fedora 44 has the GTK 3 wingpanel 8 API, and
#     upstream main needs wingpanel 9.
#   - Requires upower, the battery service, and gsettings-desktop-schemas,
#     whose schemas the indicator opens.
#   - The translations stay in the main package.

BuildRequires:  gcc
BuildRequires:  gettext
BuildRequires:  meson
BuildRequires:  vala
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gobject-2.0)
BuildRequires:  pkgconfig(granite)
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  pkgconfig(libgtop-2.0)
BuildRequires:  pkgconfig(libnotify)
BuildRequires:  pkgconfig(libudev)
BuildRequires:  pkgconfig(wingpanel)

Requires:       wingpanel%{?_isa}
Requires:       gsettings-desktop-schemas
Requires:       upower

%description
Shows the battery state in wingpanel and sets the screen and keyboard
brightness.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n panel-power-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang power-indicator

%files -f power-indicator.lang
%license COPYING
%doc README.md
%{_libdir}/wingpanel/libpower.so
%{_metainfodir}/io.elementary.wingpanel.power.metainfo.xml
%{_datadir}/glib-2.0/schemas/io.elementary.desktop.wingpanel.power.gschema.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.2-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
