%global debug_package %{nil}
%global commit e4210140203277a7bed9546da5e958fd53d15e81
Name: uboot-aurora
Version: 2026.07
Release: 35%{?dist}
Summary: Aurora U-Boot for Apple Silicon
License: GPL-2.0-or-later
URL: https://github.com/aurora-silicon/u-boot
Source0: https://codeload.github.com/aurora-silicon/u-boot/tar.gz/e4210140203277a7bed9546da5e958fd53d15e81#/uboot-aurora-e4210140203277a7bed9546da5e958fd53d15e81.tar.gz
ExclusiveArch: aarch64
Provides: uboot-images-armv8
Conflicts: uboot-images-armv8
# update-aura orders U-Boot images by the source key below.
Requires: update-aura >= 20261124-21
# Linux must retain the live MTP mappings on DART v2.4 (linux#6264).
Requires: (kernel-aurora-core >= 7.3.0-67 if kernel-aurora-core)
# EL10 has no openssl-devel-engine (RHEL 10 dropped the ENGINE headers); apple_m1
# signs nothing with an engine key.
BuildRequires: gcc make bc bison flex dtc python3 python3-pyelftools swig openssl-devel gnutls-devel perl-interpreter

%description
Aurora U-Boot for Apple Silicon. Built from the recorded Aurora source revision.

%prep
%autosetup -n u-boot-e4210140203277a7bed9546da5e958fd53d15e81

%build
# update-aura orders U-Boot images by source, never by build time: put the
# source commit's UTC commit time and the commit in the version (.scmversion),
# and build at that time (SOURCE_DATE_EPOCH) so the banner date is the source's.
# GitHub's archive records the commit and sets every member's time to its commit time.
src_epoch=$(python3 -c 'import sys, tarfile
with tarfile.open(sys.argv[1]) as archive:
    member = archive.next()
    if archive.pax_headers.get("comment") != sys.argv[2]:
        sys.exit("Source0 is not an archive of commit " + sys.argv[2])
    print(member.mtime)' %{SOURCE0} %{commit})
test -n "$src_epoch"
printf -- '-aurora-src.%%s-g%%.12s\n' "$(date -u -d "@$src_epoch" +%%Y%%m%%d%%H%%M%%S)" %{commit} > .scmversion
export SOURCE_DATE_EPOCH=$src_epoch
make O=build-aurora apple_m1_defconfig
# Only host-tool signing needs the ENGINE headers, and kwbimage (Marvell) is what
# pulls libcrypto in. Both are host tool settings, so
# the U-Boot image does not change.
./scripts/config --file build-aurora/.config --disable TOOLS_KWBIMAGE --disable TOOLS_LIBCRYPTO
make O=build-aurora olddefconfig
make O=build-aurora %{?_smp_mflags}

%install
install -Dm644 build-aurora/u-boot-nodtb.bin %{buildroot}%{_datadir}/uboot/apple_m1/u-boot-nodtb.bin
install -Dm644 build-aurora/u-boot-nodtb.bin %{buildroot}/usr/lib/aurora-boot/u-boot-nodtb.bin
# LEGACY-ASAHI(2027-02-28): keep legacy Stage 2 payload path while updaters migrate.
install -d %{buildroot}/usr/lib/asahi-boot
ln -s ../aurora-boot/u-boot-nodtb.bin %{buildroot}/usr/lib/asahi-boot/u-boot-nodtb.bin

%files
%license Licenses/gpl-2.0.txt
%{_datadir}/uboot/apple_m1/
/usr/lib/aurora-boot/u-boot-nodtb.bin
/usr/lib/asahi-boot/u-boot-nodtb.bin

%changelog
* Thu Dec 24 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-35
- 14-inch and 16-inch MacBook Pro with M2 Max: the built-in keyboard and
  trackpad no longer stop working in Linux. They no longer work in the
  boot menu there; a USB keyboard does (U-Boot e42101402032: d1c688d19b53
  plus u-boot#163).

* Wed Dec 23 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-34
- Fix a reset on every boot of the M5 Ultra Mac Studio: map the registers of
  its second die (U-Boot d1c688d19b53: e03891d1dcb8 plus u-boot#156).

* Sun Dec 20 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-33
- Boot only this installation's ESP on every Mac; USB boots on request
  (run aurora_usb) (U-Boot e03891d1dcb8, u-boot#145, u-boot#146).

* Thu Dec 17 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-32
- Retain ASC4 MTP keyboards through Linux handoff and keep USB preboot
  when the internal keyboard is unavailable (U-Boot 2b7cca5bb0c8).

* Wed Dec 16 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-31
- Put the source key (commit time and commit) in U-Boot's version and build at
  the commit time, so update-aura orders U-Boot images by source.

* Wed Dec 16 2026 Aurora Silicon - 2026.07-30
- Update Apple MTP handoff and DART handling (1a09488a581d).

* Wed Dec 16 2026 Aurora Silicon - 2026.07-29
- Update Apple SPI FIFO and clock bounds (3d9a80e89687).

* Mon Dec 14 2026 Aurora Silicon - 2026.07-22
- Map all Apple DRAM banks and support T8152 EFI boot (870bd78147dd).

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-21
- Track aurora-silicon/u-boot aurora-wip at c34d0d8c0a92 (#84, #87).

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-20
- Refresh uboot-aurora pin to aurora-silicon/u-boot 44d2a3e624.

* Wed Dec 09 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-19
- Track U-Boot aurora-wip at 89daa88a (u-boot#86, #88): keep room in the OS
  tree for the Aurora boot record and decompress a zboot kernel only after
  the image is authenticated.
* Wed Dec 09 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-18
- Track U-Boot aurora-wip at 0eb95ea8 (u-boot#51, #82, #83): leave the
  T8142, T6020 and keep-running MTP keyboards to the OS, so Linux does not
  start the MTP a second time. Fixes the built-in keyboard and trackpad on
  the J704 MacBook Pro 14 (M5). Matches alarm-aurora#540.
- On T8142, T6020 and keep-running MTP Macs, U-Boot no longer drives the
  built-in keyboard, so it cannot be used at the U-Boot prompt or in the
  GRUB menu (use a USB keyboard to pick another entry); the default entry
  still boots on timeout.
* Wed Dec 09 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-17
- Install u-boot-nodtb.bin under /usr/lib/aurora-boot/u-boot-nodtb.bin with a
  legacy symlink at /usr/lib/asahi-boot/u-boot-nodtb.bin
  (LEGACY-ASAHI(2027-02-28)), and require update-aura instead of update-m1n1.
* Thu Dec 03 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-16
- Track U-Boot aurora-wip at 5c0d5fe1 (u-boot#81): non-blocking xHCI
  interrupt IN and clamped overdue EFI timers so GRUB does not stall with
  USB HID devices attached.

* Tue Dec 01 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-15
- Track U-Boot aurora-wip at 1ee10f7e: bypass RTKit helper allocations ignore
  an apple,dma-range that does not cover RAM (u-boot#79). With Aura 1.0.0b18
  writing the MTP DMA window on T8112, the M2 MacBook Air keyboard and
  trackpad come up again.

* Sat Nov 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-14
- Track U-Boot aurora-wip at 84382f65: adds cold MTP handoff (u-boot#69),
  blinking text cursor and ANSI line-start fix for GRUB (u-boot#74),
  faster /reserved-memory parsing (u-boot#75) and default Aura enforce
  policy support (u-boot#78), on top of 5445237:
- Track U-Boot aurora-wip at 5445237. U-Boot binds the T8140 and T8142
  NVMe controllers (u-boot#47) and picks the ESP on every Apple NVMe
  controller (u-boot#50), so an M5 MacBook Air boots from its internal
  disk instead of stopping at the prompt (aurora-installer#143). Also in
  this range: the trackpad and keyboard are handed over running where
  the device tree says so (u-boot#67), the J713 ISP address filter
  (u-boot#52), the DockChannel named data window (u-boot#59) and power
  state changes bounded in milliseconds (u-boot#64).

* Tue Nov 10 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-13
- Track U-Boot aurora-wip at 250385f. On a normal boot U-Boot stays
  quiet on screen and keeps the loader's picture, so the aura logo stays
  up until the kernel and Plymouth take over (u-boot#46).

* Tue Nov 10 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-12
- Track U-Boot aurora-wip at ece5d4c. U-Boot leaves the ESP that Stage 1
  names only when it belongs to no installation (u-boot#21), so a Mac
  with a second install's ESP keeps the one it started from.

* Tue Nov 10 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-11
- Track U-Boot aurora-wip at 6363e77. On M4 and later Macs a zboot kernel
  is decompressed into the CTXR window and boots there on all CPUs
  (u-boot#45); before, the EFI stub placed it outside the window and only
  the boot CPU came up. Also: Apple NVMe command fixes (u-boot#26), the
  J604 keyboard MTP left to Linux (#44) and the J613 MTP live handoff (#30).

* Mon Nov 09 2026 Diljit Singh <hey@djdev.me> - 2026.07-10
- Track U-Boot aurora-wip at 48c6b2c (u-boot#42). The M4 Max (T6041)
  boots like the M4 Pro (u-boot#42), and the T6050 (M5 Max, J714c) boots
  from NVMe by adopting the ANS session an m1n1 Stage 2 hands over
  (u-boot#41); without /chosen/asahi,nvme-adopt nothing changes.

* Sat Nov 07 2026 Aurora Silicon <hey@djdev.me> - 2026.07-9
- Track U-Boot aurora-wip at e1ef8b6. On M4 and later Macs it loads the
  kernel and the EFI runtime code into the CTXR window, and keeps
  device-tree reservations out of it (u-boot#32, #36). Also the J713
  external DCP handoff, speaker amps and ISP handoff (u-boot#31, #34, #35).

* Sat Nov 07 2026 Ryan Murray <ryan@aurorasilicon.org> - 2026.07-8
- Require the trial-aware Stage 2 updater for packaged boot updates.

* Thu Nov 05 2026 Michal S. <michal_stopyra@icloud.com> - 2026.07-7
- Include the merged J614s retained MTP input handoff (u-boot#29).

* Sun Nov 01 2026 Aurora Silicon <hey@djdev.me> - 2026.07-6
- Track U-Boot aurora-wip at d30213e (u-boot PR 28 merged: boot speed,
  boot timings, SMBIOS identity, quiet boot), the U-Boot all four Aurora
  Macs run. Release 5 was rebuilt from an older pin by mistake.

* Sun Nov 01 2026 Aurora Silicon <hey@djdev.me> - 2026.07-5
- Track U-Boot aurora-wip at 01f255b: DRAM ranges in one device-tree pass,
  USB-C left to the OS on machines with a built-in keyboard (M1 Pro dock),
  and the J713 FDT size limit.

* Fri Oct 30 2026 Aurora Silicon <hey@djdev.me> - 2026.07-4
- Track U-Boot aurora-wip at 2409ad5, the U-Boot that ships with
  aura 1.0.0b1.
- MacBook Pro M4 Pro (J616s, T6040) boot support, NVMe included.
- Boot from the ESP that holds the EFI boot loader, without a serial
  console or a countdown on the Aurora EFI path.
- Name the SPI keyboard spikbd in stdin, and start the MacBook Neo
  keyboard before autoboot.
- MacBook Air M4 (J713): carry the SEP boot manifests and AOP
  reservations into the OS tree.

* Fri Oct 23 2026 Aurora Silicon <hey@djdev.me> - 2026.07-3
- Track U-Boot aurora-wip at 7680260.
- MacBook Neo: answer the firmware of the adopted NVMe session, expose only
  the main namespace, and reset the controller when a command never
  completes, so that GRUB searching every disk no longer wedges the queue.
- Start the console with the 16x32 font on HiDPI panels, for U-Boot and
  GRUB's text menu.
- MacBook Air M4 (J713) boot support; other Macs keep booting if its
  handoff step fails.

* Sun Oct 18 2026 Aurora Silicon <hey@djdev.me> - 1
- Initial Fedora Aurora package.
