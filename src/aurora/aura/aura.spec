%global debug_package %{nil}
%global commit c4de841f0bb7688824ddddbe892be85ed1edf91e
# Stage 2 is b23.2 plus Patch0. aura commit 831207e2 (branch pkg/1.0.0b23.2-j614s-isp,
# b23.2 + a cherry-pick of b63959a9) is that exact tree, so use its describe label.
# Installed update-aura versions can order it; they cannot order a +suffix.
%global release_tag v1.0.0b23.2-1-g831207e2
# Isolate the Stage 1 build and its tools even when the release pins match.
%global stage1_commit 11f47bfdc777da4dbbc44524ffe83883099c4c5e
# 1 once the pinned source has no monitor (aura#77); %%prep checks it. Such an aura
# moves the kernel into the CTXR window, so it requires a kernel built with
# CONFIG_ARM64_CTXR_EXECMEM, which kernel-aurora-core provides as aurora-ctxr-execmem.
%global monitor_free 1
Name: aura
Version: 1.0.0~b23.2
Release: 1%{?dist}
Summary: Aurora bootloader for Apple Silicon
License: MIT AND GPL-2.0-only
URL: https://github.com/aurora-silicon/aura
Source0: https://codeload.github.com/aurora-silicon/aura/tar.gz/c4de841f0bb7688824ddddbe892be85ed1edf91e#/aura-c4de841f0bb7688824ddddbe892be85ed1edf91e.tar.gz
Source1: https://codeload.github.com/aurora-silicon/aura/tar.gz/11f47bfdc777da4dbbc44524ffe83883099c4c5e#/aura-stage1-11f47bfdc777da4dbbc44524ffe83883099c4c5e.tar.gz
Source2: https://github.com/aurora-silicon/aura/releases/download/v1.0.0b23/aura-1.0.0b23-stage1.zip#/aura-1.0.0b23-stage1.zip
Patch0: 0001-kboot-j614s-isp-handoff.patch
%global stage1_raw_sha256 c127a22605d6e6d1173fbab5f17e7006d8ec7c826216a6377c8ec5753204b5fe
%global stage1_macho_sha256 ee6b7a511ab14384f2b03c2991da1f6f3c57c4d46b5c857f2237e2e49d679cf3
%global stage1_boot_macho_sha256 ba4e99ca191dae351fb81d3ac30743b3e04edc9e4bc032575d2ed1de9a03b7d2
ExclusiveArch: aarch64
BuildRequires: clang llvm lld rust rust-src cargo make python3
BuildRequires: gcc dtc python3-pytest
Provides: m1n1 = 1.6.1
Conflicts: m1n1
# A Mach-O Mac needs the update-aura that leaves boot.bin alone.
Requires: update-aura >= 20261107
Requires: aurora-stage2-ctxr-slot
# 2026.07-33 is the first build of e03891d1. A U-Boot from before the MTP live
# handoff leaves the J516s without its built-in keyboard and trackpad.
# UBOOT_MINIMUMS in update-aura's bootchain.py is the same minimum.
Requires: uboot-aurora >= 2026.07-33
%if %{monitor_free}
Requires: aurora-ctxr-execmem
%endif

# Crates of the Cargo.lock files in packaging/aurora/upstream.yaml.
BuildRequires:  cargo
Source900:     cargo-vendor.sh
Source901:     crates.list
Source902:     https://static.crates.io/crates/bitflags/bitflags-2.13.0.crate
Source903:     https://static.crates.io/crates/block-buffer/block-buffer-0.10.4.crate
Source904:     https://static.crates.io/crates/cfg-if/cfg-if-1.0.5.crate
Source905:     https://static.crates.io/crates/cpufeatures/cpufeatures-0.2.17.crate
Source906:     https://static.crates.io/crates/crypto-common/crypto-common-0.1.7.crate
Source907:     https://static.crates.io/crates/digest/digest-0.10.7.crate
Source908:     https://static.crates.io/crates/ed25519-compact/ed25519-compact-2.6.1.crate
Source909:     https://codeload.github.com/aurora-silicon/fatfs/tar.gz/7d505fbfa37a945af5549517f47c1d2e87a8333e#/fatfs-7d505fbfa37a945af5549517f47c1d2e87a8333e.tar.gz
Source910:     https://static.crates.io/crates/generic-array/generic-array-0.14.7.crate
Source911:     https://static.crates.io/crates/libc/libc-0.2.191.crate
Source912:     https://static.crates.io/crates/log/log-0.4.33.crate
Source913:     https://static.crates.io/crates/sha1_smol/sha1_smol-1.0.1.crate
Source914:     https://static.crates.io/crates/sha2/sha2-0.10.9.crate
Source915:     https://static.crates.io/crates/typenum/typenum-1.20.1.crate
Source916:     https://static.crates.io/crates/uuid/uuid-1.23.4.crate
Source917:     https://static.crates.io/crates/version_check/version_check-0.9.5.crate

%description
Aurora bootloader for Apple Silicon. Built from the recorded Aurora source revision.

%prep
%autosetup -p1 -n aura-c4de841f0bb7688824ddddbe892be85ed1edf91e
mkdir -p ../stage1-src
tar -xzf %{SOURCE1} --strip-components=1 -C ../stage1-src
rm -rf ../stage1-release
python3 -m zipfile -e %{SOURCE2} ../stage1-release
found=0
if [ -f src/ctxr_exec.c ] || [ ! -f src/monitor.c ]; then found=1; fi
if [ "$found" != %{monitor_free} ]; then
  echo "aura.spec: set monitor_free to $found, which the pinned source is" >&2
  exit 1
fi

%build
export CARGO_HOME="%{_builddir}/aurora-cargo-home" CARGO_NET_OFFLINE=true
bash %{SOURCE900} %{SOURCE901} "%{_sourcedir}" "$CARGO_HOME"
export RUSTC_BOOTSTRAP=1
# Vendor the canonical published Stage 1 binaries verbatim so packaged digests
# match the signed release manifest and SEP attestation (coih). Keep building
# the secure-flavour Stage 1, ESP Stage 2, and tools from the pinned source.
mkdir -p ../aurora-stage1
cp ../stage1-release/aura.bin ../aurora-stage1/aura-raw.bin
cp ../stage1-release/aura.macho ../aurora-stage1/aura.macho
cp ../stage1-release/aura-boot.macho ../aurora-stage1/aura-boot.macho
cd ../stage1-src
make clean
# The secure-flavour Stage 1 that aurora-secboot stage1 build fills with the
# owner's key. Its built-in key, used only while the key block is unfilled, is a
# fresh one whose private half is never written down, so an unfilled image
# verifies nothing.
python3 -c 'import os, sys; sys.path.insert(0, "tools"); import secboot_sign; sys.stdout.buffer.write(secboot_sign.pubkey(os.urandom(32)))' > ../aurora-stage1/nobody.pub
make %{?_smp_mflags} BUILDSTD=1 RELEASE=1 CHAINLOADING=1 USE_CLANG=1 BUILTIN_LOGO=aurora SECBOOT=audit SECBOOT_FLAVOUR=secure SECBOOT_PUBKEY=../aurora-stage1/nobody.pub
cp build/aura.bin ../aurora-stage1/aura-secure-raw.bin
cp build/aura-boot.macho ../aurora-stage1/aura-secure-boot.macho
make clean
cd ../aura-%{commit}
make %{?_smp_mflags} BUILDSTD=1 RELEASE=1 CHAINLOADING=1 ESP_STAGE2=1 USE_CLANG=1 BUILTIN_LOGO=aurora %{?release_tag:AURA_VERSION_TAG=%{release_tag}}

%check
export CARGO_HOME="%{_builddir}/aurora-cargo-home" CARGO_NET_OFFLINE=true
python3 -m pytest -q tests/python/test_t6041_isp_handoff.py

%install
install -Dm644 build/aura.bin %{buildroot}/usr/lib/aurora-boot/aura.bin
# LEGACY-ASAHI(2027-02-28): keep legacy Stage 2 payload paths while updaters migrate.
install -d %{buildroot}%{_libdir}/m1n1 %{buildroot}/usr/lib/asahi-boot
ln -s ../../lib/aurora-boot/aura.bin %{buildroot}%{_libdir}/m1n1/m1n1.bin
ln -s ../aurora-boot/aura.bin %{buildroot}/usr/lib/asahi-boot/m1n1.bin
# An aura without the monitor: update-aura then stops writing boot.bin on Mach-O Macs.
%if %{monitor_free}
install -Dm644 /dev/null %{buildroot}%{_datadir}/aura/monitor-free
%endif
install -Dm644 ../aurora-stage1/aura-raw.bin %{buildroot}%{_datadir}/aura/stage1/aura-raw.bin
install -Dm644 ../aurora-stage1/aura-boot.macho %{buildroot}%{_datadir}/aura/stage1/aura-boot.macho
install -Dm644 ../aurora-stage1/aura.macho %{buildroot}%{_datadir}/aura/stage1/aura.macho
# Fail the package build if any packaged Stage 1 binary differs from the published release.
sha256sum -c - <<EOF
%{stage1_raw_sha256}  %{buildroot}%{_datadir}/aura/stage1/aura-raw.bin
%{stage1_macho_sha256}  %{buildroot}%{_datadir}/aura/stage1/aura.macho
%{stage1_boot_macho_sha256}  %{buildroot}%{_datadir}/aura/stage1/aura-boot.macho
EOF
install -Dm644 ../aurora-stage1/aura-secure-raw.bin %{buildroot}%{_datadir}/aura/stage1/aura-secure-raw.bin
# Its Mach-O boot object: the installer enrolls it when the owner chooses their own key.
install -Dm644 ../aurora-stage1/aura-secure-boot.macho %{buildroot}%{_datadir}/aura/stage1/aura-secure-boot.macho
# aura's own Stage 1 and signing tools, for aurora-secboot stage1 build and stage2 sign.
for t in fill_stage1_config.py secboot_sign.py macho_boot_object.py; do
  install -Dm644 ../stage1-src/tools/$t %{buildroot}%{_datadir}/aura/tools/$t
done
install -Dm644 ../stage1-src/tools/recovery/enroll-stage1.sh %{buildroot}%{_datadir}/aura/tools/enroll-stage1.sh

%files
%license LICENSE 3rdparty_licenses/*
/usr/lib/aurora-boot/aura.bin
%{_libdir}/m1n1/
/usr/lib/asahi-boot/m1n1.bin
%{_datadir}/aura/

%changelog
* Wed Dec 23 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b23.2-1
- Build Stage 2 from v1.0.0b23.2 (c4de841f): v1.0.0b23.1 plus two changes
  that keep Linux out of the GPU firmware memory on Macs with M3 Max or
  Ultra while their GPU is not in use. Patch0 (J614s ISP handoff) still
  applies; label Stage 2 1.0.0b23.2-1-g831207e2, the aura commit of b23.2
  plus that patch. Stage 1, its tools and the published Stage 1 binaries
  stay at v1.0.0b23 (11f47bfd).

* Tue Dec 22 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b23.1-1
- Build Stage 2 from v1.0.0b23.1 (0941b164): v1.0.0b23 plus the ASCWrap-v8 SEP
  mailbox nodes (aura#944, #945) and a bounded proxy wait after a failed T8152
  trial (aura#993). Patch0 (J614s ISP handoff) still applies; label Stage 2
  1.0.0b23.1-1-g839d6986, the aura commit of b23.1 plus that patch. Stage 1, its tools
  and the published Stage 1 binaries stay at v1.0.0b23 (11f47bfd).

* Mon Dec 21 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b23-4
- Label Stage 2 1.0.0b23-1-gb63959a9 instead of 1.0.0b23-dirty. It is b23 plus
  the J614s camera patch (#948); the code is unchanged.

* Mon Dec 21 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b23-3
- Require uboot-aurora >= 2026.07-33 (e03891d1), so a partial upgrade cannot pair
  this aura with a U-Boot from before the MTP live handoff.

* Sat Dec 19 2026 DjDeveloperr <43033058+DjDeveloperr@users.noreply.github.com> - 1.0.0~b23-2
- Enable the validated J614s ISP handoff on the 27.2 stub in Stage 2 (#895).

* Fri Dec 18 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b23-1
- Update Aura Stage 1 (common + secure) and Stage 2 to v1.0.0b23 (11f47bfd).

* Thu Dec 17 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b21-5
- Build Stage 2 from the v1.0.0b21.3 tag (a50b4a4c0409, the aura#894 merge;
  same tree as the tested 0efe389f): the 27.2 GPU handoff for
  M1/M2/M3 Pro, Max and Ultra (aura#808, #831, #832, #833, #834, #837, #844).
  Label it 1.0.0b21.3 (release_tag), so it orders above the b21.2 build
  (1.0.0b21-gf05476d7). Stage 1, its tools and the published Stage 1 binaries
  stay at v1.0.0b21.

* Wed Dec 16 2026 Aurora Silicon - 1.0.0~b21-4
- Build Stage 2 from v1.0.0b21.2 (f05476d78a58): T8152 S2R secondary wake and
  generic GPU handoff properties with ADT-derived T6050 spans; Stage 1, its tools
  and the published Stage 1 binaries stay at v1.0.0b21.

* Tue Dec 15 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b21-2
- Vendor the canonical published v1.0.0b21 Stage 1 binaries (aura-1.0.0b21-stage1.zip)
  and verify their SHA-256 digests during packaging; keep building secure Stage 1,
  ESP Stage 2, and Stage 1 tools from source.

* Mon Dec 14 2026 Aurora Silicon - 1.0.0~b21-1
- Build both stages and the matching tools from the b21 release.

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b20-5
- Refresh ESP Stage 2 to b8c198bdd3c1 (#797, #825) and retain Stage 1 at faaeed17.

* Sat Dec 12 2026 Aurora Silicon <hey@djdev.me> - 1.0.0~b20-4
- Refresh ESP Stage 2 to 92bd56f8a310 and retain the Stage 1 sources.

* Sat Dec 12 2026 Aurora Silicon <hey@djdev.me> - 1.0.0~b20-3
- Refresh ESP Stage 2 only. Keep both Stage 1 builds and tools at faaeed17.

* Wed Dec 09 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b20-2
- Install aura.bin under /usr/lib/aurora-boot/aura.bin with legacy symlinks
  at %{_libdir}/m1n1/m1n1.bin and /usr/lib/asahi-boot/m1n1.bin
  (LEGACY-ASAHI(2027-02-28)), and require update-aura instead of update-m1n1.
* Sun Dec 06 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b20-1
- Pin Aura 1.0.0b20 (faaeed17, aura#705 = main 2cac96b1). It brings up
  T8152 boards beyond the M6 Mac mini in Stage 1 (aura#677, J804 installs
  looped in Stage 1) and admits the macOS 27.2 G17S GPU firmware on M5 Pro
  and M5 Max (aura#668, the GPU was disabled). Pairs with kernel-aurora
  7.3.0-55 (Linux f5f6446c).

* Thu Dec 03 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b19-1
- Pin Aura 1.0.0b19 (b226aae1, aura#652) for the Aurora Nightly 2026-12-03
  trio, including aura#650 (J713 ANS cold-start fix).

* Tue Dec 01 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b18-1
- Pin published Aura 1.0.0b18 (16648d69, aura#629). On the J473 it runs HDMI
  from the primary display processor (aura#544), which the device trees of
  kernel-aurora 7.3.0-48 (linux#3405) need; its DCP handoff carries a
  byte-sized OSLog buffer that only kernels with linux#3689 accept.

* Fri Nov 27 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b17-2
- Ship the secure-flavour Stage 1's Mach-O boot object as
  aura/stage1/aura-secure-boot.macho. Images put it on the ESP, and the
  installer enrolls it when the owner chooses their own startup keys: the
  common Stage 1 has no key block, so that choice always failed.

* Wed Nov 25 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b17-1
- Pin published Aura 1.0.0b17 for the SIO boot table handoff.

* Wed Nov 25 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b16-1
- Pin the published Aura 1.0.0b16 release at da8bc83b.

* Mon Nov 23 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b15-1
- Update to aura 1.0.0b15 (tag v1.0.0b15, merge commit 56299352 of
  aura#459), labelled 1.0.0b15-g56299352 from the archive directory.
- Every M2 (T8112) on a 27.2 stub boots again: a GPU firmware with no
  initdata layout leaves the GPU disabled and the boot continues
  (aura#381). With 1.0.0b14.1 the Stage 2 stops at 'Failed to prepare
  FDT' and drops to the proxy.
- The M3 (T8122) and M4 (T8132) GPU on 27.2 (aura#448, #379), the M4
  internal DCP on 27.2 (#404) and the M3 Air external DCP by default
  (#437); the full list is in aura's docs/releases/1.0.0b15.md.
- The Stage 1 links under rpmbuild again: the exported RUSTFLAGS no longer
  reach aura's Rust build (aura#454). With them, aura main past 1.0.0b14.1
  ran past the DCP log buffer.

* Sat Nov 21 2026 Diljit Singh <hey@djdev.me> - 1.0.0~b14.1-1
- Update to aura 1.0.0b14.1 (release commit 3ff77894 on release/1.0.0b14):
  1.0.0b14 plus aura#421, labelled 1.0.0b14-g3ff77894 from the archive
  directory. aura keeps VERSION 1.0.0b14, as 1.0.0b13.1 kept 1.0.0b13,
  because update-m1n1 parses the Stage 1 version as <x.y.z>b<N>.
- aura#421: the firmware-cache MCC (mcc,t8140, mcc,t6041) is taken from the
  ADT: AMCC count, enable masks, planes, stride and windows, reading only
  the enabled AMCCs, and an ADT that leaves something out or contradicts
  itself leaves the MCC alone instead of failing. Since aura#320 every M4
  Max (T6041), whose ADT describes eight AMCCs, reset at boot, including
  with 1.0.0~b13.1-3.
- 1.0.0b14 (aura#406): T8142 powers ANS off through its storage gates
  (aura#250, #255), so a b14 Stage 1 starts a Stage 2 on the MacBook Air
  M5. ANS handoff (aura#410, #412): T8132 hands ANS on powered off with
  nvme.sart=; T6040 and T6041 hand on live only a session that came running,
  and never report a live session off.
- Since 2f487f26: the T6040/T6041 live handoff and its adoption (#305), T8132
  external displays by default (#299), the J873g's spare DCPEXT0/1 (#300),
  the hyphenated usb4-N-pcie alias (#302), AOP motion calibration (#306),
  the J713 ISP firmware window on 27.2 (#397), the T8122 GPU on 27.2 (#393,
  #396), the mcc,t6041 layout by geometry (#253), the CTXR_D read before a
  secondary probe (#280), the M5 Ultra displays and CPUs (#264, #262), a
  J613 __OS_LOG description (#151), HV hooks (#223, #224) and the BRINGUP
  refusal message (#385).

* Fri Nov 20 2026 Diljit Singh <hey@djdev.me> - 1.0.0~b13.1-3
- Pin aura 2f487f26 (branch djdev/mcc-count-width-on-82ee5d6f), labelled
  1.0.0b13-g2f487f26 from the archive directory as it is not a release
  tag: aura main 82ee5d6f plus aura#384 (4f44e1f6) and the aura#392 MCC
  fix, which differ from 82ee5d6f only in the MCC code. Main already
  carries b13.1's one fix (aura#213, as 21325c85), so nothing of 5dcf62d0
  is dropped.
- aura#392: the MCC counts are read at 4 or 8 bytes, and an ADT that does
  not describe the MCC leaves it undriven instead of failing. 82ee5d6f
  alone (aura#320) resets every M4 base Mac (T8132) about 44 ms into
  Stage 2, so Release 2, the unmerged 82ee5d6f draft, is skipped and that
  release never names a build of this package.
- For the M5 Pro (J714s) deep sleep: the T6050 SIO tables, and the sleep
  controller's wake sources (apple,wake-enable) and skipped pins
  (apple,pinctrl-skip-pins) from the ADT (aura#214, 76f6d953). Every
  M5 deep-sleep gate ran a Stage 2 with it.
- Also since b13: T6050 J714c USB, PMP DART and G17C handoff (#193), GPU
  firmware release (#230), K116s panel, camera and 26B8125 GPU firmware on
  27.2 (#226, #188, #187), K114c ISP (#206), auto-PM storage (#203), M5
  Ultra GPU (#261), two-die pmgr (#263); T8142 ANS gates, ANE and encoder
  preloads and sleep APCIe tables (#250, #251, #215, #272); kboot keeps MTE
  off on the J813 instead of a fixed arm64.nomte (#194); T6041 J616c ISP,
  DCP and GPU on 27.2 (#304, #373, #265), dcpext3 (#212), T6040 USB2
  device tunables (#340), M4 ANE preload (#260); RVBAR lock fixes (#312,
  #217); the SPTM virtualization tools (#70, #257, #277, #181).
- The 11-20 fail-closed sweep for every chip: CPU handoff, carve-out,
  display device and SEPFW bounds checks refuse instead of continuing
  (#317, #320, #330, #331), and an MCC that the ADT does not describe is
  left undriven (#384, #392); a device-tree margin (#332); iBoot's
  failed-boot count cleared (#321); the speaker safety profile, the radio
  and ISP17a chosen from the ADT or compatible (#328, #314, #329); one
  cpufreq cluster path (#319); USB, CDC, NVMe, SIO, watchdog and AIC
  routing fixes (#336, #325, #326, #323, #322, #316, #337, #327).

* Fri Nov 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b13.1-1
- Update to aura 1.0.0b13.1 (v1.0.0b13.1, 5dcf62d0): 1.0.0b13 plus
  aura#213. The ESP Stage 2 starts a post-M4 ANS that the previous stage
  powered off (nvme.sart=) and hands it on running, so the embedded U-Boot
  finds NVMe after a 1.0.0b11 or later Stage 1.

* Fri Nov 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b13-1
- Update to aura 1.0.0b13 (v1.0.0b13, f0f180af): ADT DART tunables on
  every enabled DART (aura#208), T8140 gpu-fw-data (#204), MTE tag storage
  (#184), DWC3 shutdown retires transfers first (#196), Stage 1 .text right
  after .init (#202), T8132 encoder firmware handoff (#152), T6041 dcpext2
  (#166), T8142/T8152 macOS 27.2 GPU firmware (#192, #189) and the Mac mini
  debug-port warning (#176).

* Fri Nov 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b12.1-1
- Update to aura 1.0.0b12.1 (v1.0.0b12.1, 54678354): 1.0.0b12 plus
  tools/macho_boot_object.py --execute-window (aura#195), secboot_sign.py
  sign-image for aura Stage 2 images (#197) and a secure-flavour Stage 1
  that links with this toolchain (#200). The default Stage 1 and the ESP
  Stage 2 are 1.0.0b12's code.
- Ship the secure-flavour Stage 1 as aura/stage1/aura-secure-raw.bin, for
  aurora-secboot stage1 build. Its built-in key is a throwaway one, so an
  image whose key block is not filled verifies nothing.

* Fri Nov 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b12-2
- Ship aura's Stage 1 and signing tools under /usr/share/aura/tools, for
  aurora-secboot stage1 build and stage2 sign on an existing install. No
  secure-flavour Stage 1 image yet: with this toolchain a 1.0.0b12
  SECBOOT=audit Stage 1 reaches the DCP log buffer at 0x120000.

* Thu Nov 12 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b12-1
- Update to 1.0.0b12 (ea20cedb). The T8140 encoder handoff now enables the
  encoder's whole power-domain chain (aura#190): with the fabric power states
  in linux#1298 the chain to venc0_me1 is seven deep, and 1.0.0b11 left the
  MacBook Neo's encoder 0 disabled. Also the J604 AOP handoff (#149), J616s
  hibernation and S2R windows at EL2 (#148), J813 arm64.nomte (#183) and the
  26.7.x iBoot train mapped to 26.6.2 component handoffs.

* Thu Nov 12 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b11-1
- Update to aura 1.0.0b11 (v1.0.0b11, eca16db0). Since bd9f3e82: memory a device may
  still reach stays allocated after a DART or NVMe failure (aura#175), DART
  Gen3 invalidation timeouts and dart_free_l2() roots (#180), a watchdog
  reset for faults before wdt_disable() (#138), the M1 Pro and M2 encoder
  firmware handoff (#161), the T8140 encoder chosen from the ADT (#167),
  the T8140 SIO tables for DisplayPort audio (#122), M4 Max laptop USB 3
  (#147), and M5 Pro handoffs (#158, #159, #169, #171, #173, #179).
  Secure boot (#133) stays off in this build.

* Wed Nov 11 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b10-5
- Pin aura main bd9f3e82, labelled 1.0.0b10-gbd9f3e82 from the archive
  directory as it is not a release tag.
  Since 014a758b: an opt-in DT entry (apple,adt-dvfs) gets the PMP media
  performance request levels from the ADT, so the M1 Pro and M2 encoder vote
  with this Mac's own values (aura#150); the T8140 APCIe tables are published
  for an OS that powers ANS's PCIe block back (#112).

* Wed Nov 11 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b10-4
- Pin aura main 014a758b, labelled 1.0.0b10-g014a758b from the archive
  directory as it is not a release tag.
  Since 2296392f: Stage 1 keeps a 178 s watchdog over the boot until a host
  attaches or Stage 2 starts, so a Stage 1 that stops before Stage 2 resets
  instead of staying dark (aura#127); the high-speed USB proxy recovers from
  a bus reset or disconnect (#130) and starts every no-data status stage on
  XferNotReady (#139); T6000/T8112 get their PMP boot data on a node without
  the pmp alias (#88); aura-try one-shot trials for the boot= kernel (#82);
  the J604/J715 radio port and J604 MTP DAPF hand-off (#141, #137); the M5
  Pro (T6050) Linux boot and the shared ANS hand-off (#144), which also moves
  kboot and the remaining hypervisor code into the .init slot so Stage 1
  links with clang 22.

* Tue Nov 10 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b10-3
- Pin aura main 2296392f, labelled 1.0.0b10-g2296392f from the archive
  directory as it is not a release tag.
  Since dab56f2f: Stage 1's payload scan ends at a Mach-O boot object's
  __PRELINK_INFO, so an unpadded Mach-O Stage 1 no longer hands
  m1n1.config-lost=1 to Stage 2, which made M3 boards drop all graphics
  (aura#134); the J613 native external display path behind its own
  opt-in (#86); T8142 secondaries keep their writable state out of CTRR_D
  and the GPU firmware's data is reserved (#100, #143).

* Tue Nov 10 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b10-2
- Pin aura main dab56f2f. It is not a release tag, so the build is labelled
  1.0.0b10-gdab56f2f from the archive directory. Since 21a70e6e: the
  T6040 boot core power-gates too (aura#119), the T8142 ISP accepts the
  macOS 27.0 firmware (#99), and a Recovery script enrolls a hand-built
  Stage 1 (#131). The source still has no monitor, so monitor_free stays 1.

* Mon Nov 09 2026 Diljit Singh <hey@djdev.me> - 1.0.0~b10-1
- Pin aura main 21a70e6e (aura#135), labelled 1.0.0b10 as its VERSION
  file is. Since b8: the M4 GPU and DCP handoffs on 26.6.2 firmware for
  every M4 Mac (b9: aura#106, #110), M4 PIODMA gated on firmware (#116),
  ACIO v2 USB4 routers kept with their tuning (#103), T6041 SIO tables
  (#120), the speaker assembly ID for the kernel (#121), the T8140 DCP
  power chain (#125), AOP motion calibration on T6000 and T8112 (#124),
  J713 external displays (#108), the T6041 display on J614C (#132), and
  aura-try trials that reboot when they cannot start their payload and
  keep U-Boot off the watchdog (#128, #129, #135). The source still has
  no monitor, so monitor_free stays 1.

* Sun Nov 08 2026 Diljit Singh <hey@djdev.me> - 1.0.0~b8-1
- Pin aura v1.0.0b8 (30e93e89, aura#105): 1.0.0b7 plus aura#104, which runs
  the T8132 storage and memory steps on every T8132 board, not only the
  J713, so the J604, J623, J624, J715 and J773g can read their internal
  disk. The source still has no monitor, so monitor_free stays 1.

* Sat Nov 07 2026 Diljit Singh <hey@djdev.me> - 1.0.0~b7-1
- Pin aura v1.0.0b7 (78bac92d, aura#102). It has no monitor and runs Linux
  at EL2 in the CTXR window on M4 and later Macs (aura#77), so monitor_free
  is 1: ship /usr/share/aura/monitor-free and require aurora-ctxr-execmem.

* Sat Nov 07 2026 Ryan Murray <ryan@aurorasilicon.org> - 1.0.0~b5-3
- Require trial-aware Stage 2 updates while retaining the CTXR slot contract.

* Fri Nov 06 2026 Diljit Singh <hey@djdev.me> - 1.0.0~b5-2
- Require the update-m1n1 that can write m1n1/boot-ctxr.bin on Mach-O Macs and
  leave m1n1/boot.bin as it is.
- Ship /usr/share/aura/monitor-free when the pinned source has no monitor. That
  is what turns those two behaviours on. monitor_free declares it, and %%prep
  refuses a source that disagrees.
- With monitor_free, require aurora-ctxr-execmem: a kernel that keeps its code
  inside the CTXR window this aura moves it into.

* Thu Nov 05 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 1.0.0~b5-1
- Pin aura v1.0.0b5 (9a173ff5): each SN012776 speaker amp gets its brownout,
  DC blocker, speaker-config and amp-tx-zd-config from the ADT (aura #75).
  Kernels with aurora-silicon/linux #981 need it for the speakers.

* Tue Nov 03 2026 Aurora Silicon <hey@djdev.me> - 1.0.0~b4-1
- Pin aura v1.0.0b4 (8b150963): the monitor decides by the probe on every
  chip, so Mach-O mode runs it on every M4-and-later Mac.

* Mon Nov 02 2026 Aurora Silicon <hey@djdev.me> - 1.0.0~b3-1
- Pin aura v1.0.0b3 (1b4d11cb): opt-in FEAT_NV2 virtualization and PSCI on
  the MacBook Neo, the ANE firmware preload hand-off on the M4 Pro and
  A18 Pro, and a quiet console once the monitor runs the OS.
- Ship the Stage 1 Mach-O boot object as aura/stage1/aura-boot.macho, the
  form the installer boots on M4 and later Macs.

* Mon Nov 02 2026 Aurora Silicon <hey@djdev.me> - 1.0.0~b2-1
- Pin aura v1.0.0b2 (241540a6), a VERSION-only bump over a9cad94e.

* Sun Nov 01 2026 Aurora Silicon <hey@djdev.me> - 1.0.0~b1-3
- Track aurora-silicon/aura main at a9cad94 (SMBIOS name without date,
  firmware updatable flag), the aura the J616s and Neo run.

* Sun Nov 01 2026 Aurora Silicon <hey@djdev.me> - 1.0.0~b1-2
- Track aurora-silicon/aura main at 32dccf0 (1.0.0b1-g32dccf02): the
  1.6 MB Stage 1 that M1 Pro iBoot accepts, ANS sleep before hand-off
  (NVMe after a warm reboot on M1/M2), board-matched Stage 2 trees, AVE
  firmware hand-off on the M4 Pro, motion calibration and SMBIOS identity.

* Fri Oct 30 2026 Aurora Silicon <hey@djdev.me> - 1.0.0~b1-1
- Update to aura 1.0.0b1 (tag v1.0.0b1, 0ca7bf8).
- aura is the shipping Stage 1 and Stage 2. Its version marker is
  ##aura_ver##; it still accepts payload records made for m1n1.

* Mon Oct 26 2026 Aurora Silicon <hey@djdev.me> - 0.1.0-6
- Track aurora-silicon/aura main at ec4a6ab.
- Upstream head: Merge pull request #8 from AxxzyWasTaken/t6041-ans-reserve

* Fri Oct 23 2026 Aurora Silicon <hey@djdev.me> - 0.1.0-5
- Track aura main at 553b566.
- Keep the load header's relocation inside the relocation padding, so
  Stage 1 and Stage 2 no longer grow by a stray 64 KiB.

* Thu Oct 22 2026 Aurora Silicon <hey@djdev.me> - 0.1.0-4
- Track aura main at b9ad403.
- Include all of omacom m1n1 integration/aurora, integration/neo included.
- Chainload a combined MacBook Neo Stage 2 that reaches firmware RO.

* Thu Oct 22 2026 Aurora Silicon <hey@djdev.me> - 0.1.0-3
- Track aura main at 22bab60.
- Start the display on the 13-inch M1 MacBook Pro instead of timing out.
- Accept empty successful replies to display power, mode and surface requests.
- Keep display firmware memory mapped when the firmware does not stop.

* Thu Oct 22 2026 Aurora Silicon <hey@djdev.me> - 0.1.0-2
- Track aura main at 8f4ee88.
- Keep booting when the power table names a parent it does not list.
- Hand the M3 MacBook Air internal display over to the kernel when requested.
- Run an M1-M3 Stage 2 from above the chainloaded image.
- Restore secondary CPU start on older CPUs with locked reset vectors.

* Sun Oct 18 2026 Aurora Silicon <hey@djdev.me> - 1
- Initial Fedora Aurora package.
