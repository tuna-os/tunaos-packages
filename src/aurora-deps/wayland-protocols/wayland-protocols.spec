# mesa-aurora needs wayland-protocols >= 1.50 and EL10 ships 1.49. Data files
# only; 1.50 is the release Mesa's own wrap file names.
Name:           wayland-protocols
Version:        1.50
Release:        1%{?dist}
Summary:        Wayland protocols that adds functionality not available in the core protocol

License:        MIT
URL:            https://wayland.freedesktop.org/
Source0:        https://gitlab.freedesktop.org/wayland/wayland-protocols/-/releases/%{version}/downloads/%{name}-%{version}.tar.xz

BuildArch:      noarch
BuildRequires:  gcc
BuildRequires:  meson
BuildRequires:  wayland-devel

%description
Wayland protocols that add functionality not available in the core protocol.

%package devel
Summary:        Wayland protocol definitions

%description devel
The XML definitions of the Wayland protocols that are not part of the core one.

%prep
%autosetup

%build
%meson -Dtests=false
%meson_build

%install
%meson_install

%files devel
%license COPYING
%doc README.md
%{_datadir}/pkgconfig/wayland-protocols.pc
%{_datadir}/wayland-protocols/
%{_includedir}/wayland-protocols/

%changelog
* Thu Dec 24 2026 TunaOS <noreply@tunaos.org> - 1.50-1
- EL10 build for mesa-aurora
