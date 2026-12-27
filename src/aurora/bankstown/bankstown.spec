# EL10: the release profile leaves no DWARF, so debugsource would be empty.
%global debug_package %{nil}
%global commit 8e6f96f06d0e51c2a1dc513cf2fdf57ab32a2a64
Name: bankstown
Version: 1.1.0
Release: 3%{?dist}
Summary: LV2 bass enhancement plugin used by Apple Silicon audio profiles
License: MIT
URL: https://github.com/chadmed/bankstown
Source0: https://codeload.github.com/chadmed/bankstown/tar.gz/8e6f96f06d0e51c2a1dc513cf2fdf57ab32a2a64#/bankstown-8e6f96f06d0e51c2a1dc513cf2fdf57ab32a2a64.tar.gz
ExclusiveArch: aarch64
BuildRequires: rust cargo make
# Fedora packages the same plugin as lv2-bankstown, with the same files.
Provides: lv2-bankstown = %{version}-%{release}
Conflicts: lv2-bankstown

# Crates of the Cargo.lock files in packaging/aurora/upstream.yaml.
BuildRequires:  cargo
Source900:     cargo-vendor.sh
Source901:     crates.list
Source902:     https://static.crates.io/crates/biquad/biquad-0.4.2.crate
Source903:     https://static.crates.io/crates/libm/libm-0.1.4.crate
Source904:     https://static.crates.io/crates/lv2/lv2-0.6.0.crate
Source905:     https://static.crates.io/crates/lv2-atom/lv2-atom-2.0.0.crate
Source906:     https://static.crates.io/crates/lv2-core/lv2-core-3.0.0.crate
Source907:     https://static.crates.io/crates/lv2-core-derive/lv2-core-derive-2.1.1.crate
Source908:     https://static.crates.io/crates/lv2-midi/lv2-midi-1.2.0.crate
Source909:     https://static.crates.io/crates/lv2-sys/lv2-sys-2.0.0.crate
Source910:     https://static.crates.io/crates/lv2-units/lv2-units-0.1.3.crate
Source911:     https://static.crates.io/crates/lv2-urid/lv2-urid-2.1.0.crate
Source912:     https://static.crates.io/crates/proc-macro2/proc-macro2-1.0.69.crate
Source913:     https://static.crates.io/crates/quote/quote-1.0.33.crate
Source914:     https://static.crates.io/crates/syn/syn-1.0.109.crate
Source915:     https://static.crates.io/crates/unicode-ident/unicode-ident-1.0.12.crate
Source916:     https://static.crates.io/crates/urid/urid-0.1.0.crate
Source917:     https://static.crates.io/crates/urid-derive/urid-derive-0.1.1.crate
Source918:     https://static.crates.io/crates/wmidi/wmidi-3.1.0.crate

%description
Bankstown LV2 bass enhancement used by the Aurora audio graphs.

%prep
%autosetup -n bankstown-%{commit}
%build
export CARGO_HOME="%{_builddir}/aurora-cargo-home" CARGO_NET_OFFLINE=true
bash %{SOURCE900} %{SOURCE901} "%{_sourcedir}" "$CARGO_HOME"
cargo build --locked --release
%check
export CARGO_HOME="%{_builddir}/aurora-cargo-home" CARGO_NET_OFFLINE=true
cargo test --locked
%install
make install DESTDIR=%{buildroot} LIBDIR=%{_libdir}
%files
%license LICENSE
%{_libdir}/lv2/bankstown.lv2/
%changelog
* Mon Dec 21 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 1.1.0-3
- Rebuild with no functional change, so the repository also carries the source
  package for this build.

* Sat Oct 24 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.1.0-2
- Provide and conflict with Fedora's lv2-bankstown, which installs the same
  plugin files, so a Fedora Asahi install can move to this package.

* Sun Oct 18 2026 Aurora Silicon <hey@djdev.me> - 1.1.0-1
- Initial Fedora Aurora package.
