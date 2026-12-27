Name:           switchboard-plug-display
Version:        8.0.3
Release:        1%{?dist}
Summary:        Switchboard Displays plug
License:        GPL-3.0-or-later AND GPL-2.0-or-later AND LGPL-2.0-or-later
URL:            https://github.com/elementary/settings-display
Source0:        %{url}/archive/%{version}/%{name}-%{version}.tar.gz
# GitHub archives are not signed: this binds the bytes that were reviewed.
%global sha256 729af62fe62d9b8ca1786be251874ce4d1905d7f98263a5635487c985ecf9e6f

# Reference packaging: openSUSE Factory 8.0.3
#   https://src.opensuse.org/pool/switchboard-plug-display
#   commit 1df8f7e7e956e1b43e4b2664a982dc790d018a26be5b81bb9649f3b17548b4b3
# Fedora 44 changes:
#   - Requires the packages that own the schemas it opens: GLib aborts
#     Switchboard when one is missing.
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
BuildRequires:  pkgconfig(libadwaita-1)
BuildRequires:  pkgconfig(switchboard-3)

Requires:       switchboard%{?_isa}
Requires:       gnome-settings-daemon

%description
Configures the displays, the night light and the color filters.

%prep
echo "%{sha256}  %{SOURCE0}" | sha256sum --check
%autosetup -n settings-display-%{version}

%build
%meson
%meson_build

%install
%meson_install
%find_lang io.elementary.settings.display

%files -f io.elementary.settings.display.lang
%license COPYING
%doc README.md
%{_libdir}/switchboard-3/hardware/libdisplay.so
%{_metainfodir}/io.elementary.settings.display.metainfo.xml

%changelog
* Wed Dec 23 2026 TunaOS Packages <packages@tunaos.org> - 8.0.3-1
- Initial Fedora 44 package for bonito (tunaos-packages#1262)
