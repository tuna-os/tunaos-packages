# EL10: Fedora's cargo build settings are not here, so the release profile
# leaves no DWARF and the debugsource package would be empty.
%global debug_package %{nil}
%global commit d395240bc16a6ca38567036e0f5ad2829763c6e8
Name: aurora-bless
Version: 0.4.4
Release: 15%{?dist}
Summary: Apple Silicon startup volume selector with Neo NVRAM support
License: MIT
URL: https://github.com/aurora-silicon/aurora-bless
Source0: https://codeload.github.com/aurora-silicon/aurora-bless/tar.gz/d395240bc16a6ca38567036e0f5ad2829763c6e8#/aurora-bless-d395240bc16a6ca38567036e0f5ad2829763c6e8.tar.gz
ExclusiveArch: aarch64
Provides: asahi-bless
Conflicts: asahi-bless
BuildRequires: rust cargo make systemd-rpm-macros pkgconfig(dbus-1)

# Crates of the Cargo.lock files in packaging/aurora/upstream.yaml.
BuildRequires:  cargo
Source900:     cargo-vendor.sh
Source901:     crates.list
Source902:     https://static.crates.io/crates/adler32/adler32-1.2.0.crate
Source903:     https://static.crates.io/crates/anstream/anstream-0.6.18.crate
Source904:     https://static.crates.io/crates/anstyle/anstyle-1.0.10.crate
Source905:     https://static.crates.io/crates/anstyle-parse/anstyle-parse-0.2.6.crate
Source906:     https://static.crates.io/crates/anstyle-query/anstyle-query-1.1.2.crate
Source907:     https://static.crates.io/crates/anstyle-wincon/anstyle-wincon-3.0.6.crate
Source908:     https://static.crates.io/crates/bitflags/bitflags-2.6.0.crate
Source909:     https://static.crates.io/crates/cfg-if/cfg-if-1.0.0.crate
Source910:     https://static.crates.io/crates/cfg_aliases/cfg_aliases-0.2.1.crate
Source911:     https://static.crates.io/crates/clap/clap-4.5.21.crate
Source912:     https://static.crates.io/crates/clap_builder/clap_builder-4.5.21.crate
Source913:     https://static.crates.io/crates/clap_derive/clap_derive-4.5.18.crate
Source914:     https://static.crates.io/crates/clap_lex/clap_lex-0.7.3.crate
Source915:     https://static.crates.io/crates/colorchoice/colorchoice-1.0.3.crate
Source916:     https://static.crates.io/crates/crc/crc-3.2.1.crate
Source917:     https://static.crates.io/crates/crc-catalog/crc-catalog-2.4.0.crate
Source918:     https://static.crates.io/crates/crc32fast/crc32fast-1.4.2.crate
Source919:     https://static.crates.io/crates/dbus/dbus-0.9.7.crate
Source920:     https://static.crates.io/crates/getrandom/getrandom-0.2.15.crate
Source921:     https://static.crates.io/crates/gpt/gpt-3.1.0.crate
Source922:     https://static.crates.io/crates/heck/heck-0.5.0.crate
Source923:     https://static.crates.io/crates/is_terminal_polyfill/is_terminal_polyfill-1.70.1.crate
Source924:     https://static.crates.io/crates/libc/libc-0.2.164.crate
Source925:     https://static.crates.io/crates/libdbus-sys/libdbus-sys-0.2.5.crate
Source926:     https://static.crates.io/crates/log/log-0.4.22.crate
Source927:     https://static.crates.io/crates/nix/nix-0.29.0.crate
Source928:     https://static.crates.io/crates/pkg-config/pkg-config-0.3.31.crate
Source929:     https://static.crates.io/crates/proc-macro2/proc-macro2-1.0.92.crate
Source930:     https://static.crates.io/crates/quote/quote-1.0.37.crate
Source931:     https://static.crates.io/crates/strsim/strsim-0.11.1.crate
Source932:     https://static.crates.io/crates/syn/syn-2.0.89.crate
Source933:     https://static.crates.io/crates/unicode-ident/unicode-ident-1.0.14.crate
Source934:     https://static.crates.io/crates/utf8parse/utf8parse-0.2.2.crate
Source935:     https://static.crates.io/crates/uuid/uuid-1.11.0.crate
Source936:     https://static.crates.io/crates/wasi/wasi-0.11.0+wasi-snapshot-preview1.crate
Source937:     https://static.crates.io/crates/winapi/winapi-0.3.9.crate
Source938:     https://static.crates.io/crates/winapi-i686-pc-windows-gnu/winapi-i686-pc-windows-gnu-0.4.0.crate
Source939:     https://static.crates.io/crates/winapi-x86_64-pc-windows-gnu/winapi-x86_64-pc-windows-gnu-0.4.0.crate
Source940:     https://static.crates.io/crates/windows-sys/windows-sys-0.59.0.crate
Source941:     https://static.crates.io/crates/windows-targets/windows-targets-0.52.6.crate
Source942:     https://static.crates.io/crates/windows_aarch64_gnullvm/windows_aarch64_gnullvm-0.52.6.crate
Source943:     https://static.crates.io/crates/windows_aarch64_msvc/windows_aarch64_msvc-0.52.6.crate
Source944:     https://static.crates.io/crates/windows_i686_gnu/windows_i686_gnu-0.52.6.crate
Source945:     https://static.crates.io/crates/windows_i686_gnullvm/windows_i686_gnullvm-0.52.6.crate
Source946:     https://static.crates.io/crates/windows_i686_msvc/windows_i686_msvc-0.52.6.crate
Source947:     https://static.crates.io/crates/windows_x86_64_gnu/windows_x86_64_gnu-0.52.6.crate
Source948:     https://static.crates.io/crates/windows_x86_64_gnullvm/windows_x86_64_gnullvm-0.52.6.crate
Source949:     https://static.crates.io/crates/windows_x86_64_msvc/windows_x86_64_msvc-0.52.6.crate

%description
Apple Silicon startup volume selector with Neo NVRAM support. Built from the recorded Aurora source revision.

%package -n aurora-panel-nits
Summary: Built-in panel brightness shared with the boot loader through NVRAM

%description -n aurora-panel-nits
The boot loader lights the built-in panel at the NVRAM backlight-nits level,
which macOS keeps at the user's level. This service starts the panel at that
level when Linux takes over, instead of a level of its own, and stores the
level the user picks back in NVRAM (after 5 s without a change, at most once
a minute, and at shutdown), so the boot loader, Linux and macOS share one
brightness.

%package -n aurora-nvram
Summary: Read and write Apple Silicon NVRAM variables
Provides: asahi-nvram = %{version}-%{release}
Obsoletes: asahi-nvram < %{version}-%{release}
Conflicts: asahi-nvram

%description -n aurora-nvram
Reads, writes and deletes NVRAM variables on Apple Silicon Macs, including
the NVRAM v3 stores of current Macs. Reads open the device read-only; writes
take the NVRAM lock and the boot NOR write window. Replaces asahi-nvram, which
is kept as a symlink.

%package -n aurora-btsync
Summary: Use the Bluetooth pairings made in macOS on Linux
Requires: bluez
# The Wi-Fi counterpart, installed with it by default (weak dependency).
Recommends: aurora-wifisync
Provides: asahi-btsync = %{version}-%{release}
Obsoletes: asahi-btsync < %{version}-%{release}
Conflicts: asahi-btsync

%description -n aurora-btsync
Copies the Bluetooth pairings macOS keeps in NVRAM into BlueZ's storage when
the NVRAM device appears, and refreshes the keys of devices macOS paired
again. Pairings made only on Linux are left alone. Replaces asahi-btsync; the
asahi-btsync command and asahi-btsync.service stay available as aliases.

%package -n aurora-wifisync
Summary: Join the Wi-Fi networks saved in macOS on Linux
Recommends: NetworkManager

%description -n aurora-wifisync
Adds the Wi-Fi networks macOS keeps in NVRAM to NetworkManager when the
NVRAM device appears, before NetworkManager starts, so a first boot joins
a network macOS knows. Profiles made on Linux are left alone.

%prep
%autosetup -n aurora-bless-%{commit}

%build
export CARGO_HOME="%{_builddir}/aurora-cargo-home" CARGO_NET_OFFLINE=true
bash %{SOURCE900} %{SOURCE901} "%{_sourcedir}" "$CARGO_HOME"
cargo build --locked --release -p aurora-bless -p aurora-nvram -p aurora-btsync -p aurora-panel-nits -p aurora-wifisync

%check
export CARGO_HOME="%{_builddir}/aurora-cargo-home" CARGO_NET_OFFLINE=true
cargo test --locked -p aurora-bless -p apple-nvram -p aurora-nvram -p aurora-btsync -p aurora-panel-nits -p aurora-wifisync

%install
install -Dm755 target/release/aurora-bless %{buildroot}%{_bindir}/aurora-bless
ln -s aurora-bless %{buildroot}%{_bindir}/asahi-bless
install -Dm755 target/release/aurora-nvram %{buildroot}%{_bindir}/aurora-nvram
ln -s aurora-nvram %{buildroot}%{_bindir}/asahi-nvram
install -Dm755 target/release/aurora-btsync %{buildroot}%{_bindir}/aurora-btsync
ln -s aurora-btsync %{buildroot}%{_bindir}/asahi-btsync
install -Dm644 aurora-btsync/etc/systemd/system/aurora-btsync.service %{buildroot}%{_unitdir}/aurora-btsync.service
install -Dm644 aurora-btsync/etc/systemd/system/aurora-btsync-resolve.service %{buildroot}%{_unitdir}/aurora-btsync-resolve.service
install -Dm644 aurora-btsync/etc/systemd/system/aurora-btsync-connect.service %{buildroot}%{_unitdir}/aurora-btsync-connect.service
install -d %{buildroot}%{_unitdir}/suspend.target.wants
ln -s ../aurora-btsync-connect.service %{buildroot}%{_unitdir}/suspend.target.wants/aurora-btsync-connect.service
ln -s aurora-btsync.service %{buildroot}%{_unitdir}/asahi-btsync.service
install -Dm644 aurora-btsync/etc/udev/rules.d/96-aurora-btsync.rules %{buildroot}%{_udevrulesdir}/96-aurora-btsync.rules
install -Dm755 target/release/aurora-wifisync %{buildroot}%{_bindir}/aurora-wifisync
install -Dm644 aurora-wifisync/etc/systemd/system/aurora-wifisync.service %{buildroot}%{_unitdir}/aurora-wifisync.service
install -Dm644 aurora-wifisync/etc/udev/rules.d/96-aurora-wifisync.rules %{buildroot}%{_udevrulesdir}/96-aurora-wifisync.rules
%make_install -C aurora-panel-nits BINDIR=%{_bindir} UNITDIR=%{_unitdir} UDEVDIR=%{_udevrulesdir}

%files
%license LICENSE
%{_bindir}/aurora-bless
%{_bindir}/asahi-bless

%post -n aurora-btsync
%systemd_post aurora-btsync.service

%preun -n aurora-btsync
%systemd_preun aurora-btsync.service

%post -n aurora-wifisync
%systemd_post aurora-wifisync.service

%preun -n aurora-wifisync
%systemd_preun aurora-wifisync.service

%post -n aurora-panel-nits
%systemd_post aurora-panel-nits.service

%preun -n aurora-panel-nits
%systemd_preun aurora-panel-nits.service

%files -n aurora-nvram
%license LICENSE
%doc aurora-nvram/README.md NEO.md
%{_bindir}/aurora-nvram
%{_bindir}/asahi-nvram

%files -n aurora-btsync
%license LICENSE
%doc aurora-btsync/README.md
%{_bindir}/aurora-btsync
%{_bindir}/asahi-btsync
%{_unitdir}/aurora-btsync.service
%{_unitdir}/aurora-btsync-resolve.service
%{_unitdir}/aurora-btsync-connect.service
%{_unitdir}/suspend.target.wants/aurora-btsync-connect.service
%{_unitdir}/asahi-btsync.service
%{_udevrulesdir}/96-aurora-btsync.rules

%files -n aurora-wifisync
%license LICENSE
%doc aurora-wifisync/README.md
%{_bindir}/aurora-wifisync
%{_unitdir}/aurora-wifisync.service
%{_udevrulesdir}/96-aurora-wifisync.rules

%files -n aurora-panel-nits
%license LICENSE
%doc aurora-panel-nits/README.md
%{_bindir}/aurora-panel-nits
%{_unitdir}/aurora-panel-nits.service
%dir %{_unitdir}/systemd-backlight@backlight:apple-panel-bl.service.d
%{_unitdir}/systemd-backlight@backlight:apple-panel-bl.service.d/50-aurora-panel-nits.conf
%{_udevrulesdir}/90-aurora-panel-nits.rules

%changelog
* Mon Dec 21 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.4.4-15
- Update to d395240b. Set missing priorities on previously imported
  Wi-Fi profiles once and preserve later user changes.

* Thu Dec 17 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.4.4-14
- Update to 811207d8: aurora-wifisync gives the networks imported from macOS
  a lower autoconnect priority than the networks set up on Linux (-10, and
  -5 for the network macOS was last on), including profiles written before.

* Wed Dec 16 2026 DjDeveloperr <hey@djdev.me> - 0.4.4-13
- Pin aurora-bless to b9b9d159792c for RTB-1.

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.4.4-8
- Refresh aurora-bless pin to aurora-silicon/aurora-bless 11536fecd3.

* Wed Nov 25 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.4.4-7
- Pin aurora-bless 8cbf3528: the new aurora-btsync-connect.service connects the
  keyboards, mice and trackpads paired in macOS at boot and after a resume,
  so they work at the login screen without a key press first.
- New aurora-wifisync subpackage (recommended by aurora-btsync): adds the
  Wi-Fi networks saved in macOS to NetworkManager before it starts.
- Build the aurora-bless crate under its new name (was asahi-bless).

* Wed Nov 25 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.4.4-6
- Pin aurora-bless 65a82f97: preserve non-zero dark-room NVRAM backlight-nits
  levels verbatim on restore while keeping the 5% safety floor for zero entries.
- Add systemd post/preun scriptlets for aurora-panel-nits so upgrades reload
  the service unit cleanly.

* Wed Nov 25 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.4.4-5
- Pin aurora-bless 7205ea0a: aurora-btsync gives keyboards, mice and
  trackpads paired in macOS the HID service, so bluetoothd no longer refuses
  them and sends them a virtual cable unplug, and the new
  aurora-btsync-resolve.service reads their SDP records over the device's
  own link the first time it connects. They then work in Linux with the
  macOS pairing, without pairing again.

* Wed Nov 11 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.4.4-4
- Pin aurora-bless 9b47a178 and ship aurora-nvram and aurora-btsync, which
  replace asahi-nvram (0.2.3 panics on current NVRAM v3 stores) and
  asahi-btsync, with asahi-nvram and asahi-btsync symlinks and an
  asahi-btsync.service alias.
- aurora-btsync refreshes the keys of devices macOS paired again, writes
  [LongTermKey] for LE devices, parses the appearance tag, restarts
  bluetoothd through systemd and ignores connect timeouts; fixes for the
  problems reported and diagnosed by Ashwin Sawant (asahi-nvram issue 48).

* Wed Nov 11 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.4.4-3
- Pin aurora-bless 2707f610 and ship aurora-panel-nits: the built-in panel
  starts at the boot loader's NVRAM backlight-nits level, and the user's level
  is stored there (rate limited) instead of in systemd-backlight's file.

* Tue Nov 03 2026 Aurora Silicon <hey@djdev.me> - 0.4.4-2
- Pin aurora-bless 903a6304 (asahi-bless 0.4.4-neo.2, apple-nvram 0.4.0): Neo
  NVRAM writes work on GigaDevice flash and take the scoped write
  opt-in, so bless works on fresh installs.

* Sun Oct 18 2026 Aurora Silicon <hey@djdev.me> - 1
- Initial Fedora Aurora package.
