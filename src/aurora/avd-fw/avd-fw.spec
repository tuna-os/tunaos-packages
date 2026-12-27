%global commit 23240ad07345073ae6e12a0323a23418e0664fe2
%global debug_package %{nil}
# These are bare-metal ARM firmware and retained linked symbols, not host code.
%global __strip /usr/bin/true
Name: avd-fw
Version: 0.1
Release: 7%{?dist}.aurora
Summary: Open Apple Video Decoder firmware from Aurora
License: MIT
URL: https://github.com/aurora-silicon/avd-fw
Source0: https://codeload.github.com/aurora-silicon/avd-fw/tar.gz/23240ad07345073ae6e12a0323a23418e0664fe2#/avd-fw-23240ad07345073ae6e12a0323a23418e0664fe2.tar.gz
Source1: check-firmware.py
# EL10: its clang has no 32-bit ARM target, so these images cannot be built
# here. They are taken byte for byte from Aurora's Fedora 45 build of the same
# commit, and %%check holds them to the digests that recipe enforces.
Source2: https://github.com/aurora-silicon/fedora-aurora/releases/download/testing-f45-20261224.6/avd-fw-0.1-7.fc45.aurora.aarch64.rpm
ExclusiveArch: aarch64
BuildRequires: cpio python3

%description
Open replacement firmware for Apple Video Decoder generations v2 through v5,
including the MacBook Neo transport, built from the pinned Aurora source.

%prep
%autosetup -n avd-fw-%{commit}

%build
mkdir build
cd build
rpm2cpio %{SOURCE2} | cpio -idm --quiet
mv usr/lib/firmware/apple/avd-fw-*.bin usr/lib/debug/firmware/apple/avd-fw-*.elf .

%check
python3 %{SOURCE1} build

%install
mkdir -p %{buildroot}%{_prefix}/lib/firmware/apple %{buildroot}%{_prefix}/lib/debug/firmware/apple
install -m644 build/avd-fw-*.bin %{buildroot}%{_prefix}/lib/firmware/apple/
install -m644 build/avd-fw-*.elf %{buildroot}%{_prefix}/lib/debug/firmware/apple/

%files
%license LICENSE
%{_prefix}/lib/firmware/apple/avd-fw-*.bin
%{_prefix}/lib/debug/firmware/apple/avd-fw-*.elf

%changelog
* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-6
- Refresh avd-fw pin to aurora-silicon/avd-fw 23240ad073.

* Tue Dec 01 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-5
- Track avd-fw main at c5c9d7a7.

* Sat Nov 21 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-4
- Update to ea8ae7c8: the v4 (T8122, M3) image is laid out for the CM3 SRAM
  at +0x90000 (aperture 0x01090000, 64 KiB), where the firmware actually
  writes its queue info block. With the matching device tree the M3 decoder
  uses the queue transport (M2-level speed); with the current device tree it
  keeps the legacy transport. The other seven images are unchanged.

* Sun Nov 01 2026 Aurora Silicon <hey@djdev.me> - 0.1-3
- Update to 6062e851 for per-image codec VP pools and multi-VP decoding.
- Ship all eight images including v3-t2; enforce the clang 22 image hashes.

* Sun Nov 01 2026 Aurora Silicon <hey@djdev.me> - 0.1-2
- Update to 66c3911b: queue ABI 2, SRAM ring and VP DONE events.
- Ship all seven images including v5-t2; verify reproducible image hashes.
- Use upstream Meson defaults without host optimization flags.

* Mon Oct 19 2026 Aurora Silicon <hey@djdev.me> - 0.1-1
- Package the pinned Aurora firmware including both v5 variants.
