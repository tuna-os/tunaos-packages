%global commit ecd83d78d58a70bf88fe002b3defbcd6675d9f55
# APFS (aurora-silicon/apfs kmod/) is built with this kernel and installed
# with its modules, so modules_install signs it with this build's key and
# 'modprobe apfs' works on a stock install. Pinned in sources.json.
%global apfs_commit ceffd9e0f3ac4c07498fd773531749d392705839
%global krel %{version}-%{release}.aarch64
%global debug_package %{nil}
# modules_install signs every module (CONFIG_MODULE_SIG_ALL) after
# INSTALL_MOD_STRIP has stripped it. rpm's strip passes would rewrite each .ko
# and drop the appended signature, so they are off; %%check verifies them.
%global __brp_strip %{nil}
%global __brp_strip_comment_note %{nil}
%global __brp_strip_lto %{nil}
# 1 with a kernel pin whose configuration resolves CONFIG_ARM64_CTXR_EXECMEM=y
# (aurora-silicon/linux#985), which keeps every kernel code page inside the CTXR
# window an aura without the monitor moves the kernel into. kernel-aurora-core
# then provides aurora-ctxr-execmem, which that aura requires. %%build checks it.
%global ctxr_execmem 1
Name: kernel-aurora
Version: 7.3.0
Release: 95%{?dist}.aurora
Summary: Aurora kernel for Apple Silicon Macs
License: GPL-2.0-only
URL: https://github.com/aurora-silicon/linux
Source0: https://codeload.github.com/aurora-silicon/linux/tar.gz/ecd83d78d58a70bf88fe002b3defbcd6675d9f55#/kernel-aurora-ecd83d78d58a70bf88fe002b3defbcd6675d9f55.tar.gz
Source1: config
Source4: fedora.config
Source5: validate-config.py
Source6: dtb-abi
Source7: https://codeload.github.com/aurora-silicon/apfs/tar.gz/ceffd9e0f3ac4c07498fd773531749d392705839#/apfs-ceffd9e0f3ac4c07498fd773531749d392705839.tar.gz
# EL10: the build root has no network, so the bindgen that %%build builds comes
# in as a Source (tools/aurora-bindgen/sources.json pins the same archive).
Source8: https://codeload.github.com/rust-lang/rust-bindgen/tar.gz/refs/tags/v0.73.2#/rust-bindgen-0.73.2.tar.gz
ExclusiveArch: aarch64
BuildRequires: make gcc gcc-c++ clang llvm lld rust rust-src rustfmt cargo bindgen-cli ccache
BuildRequires: bc bison flex dtc kmod openssl openssl-devel elfutils-libelf-devel dwarves cpio perl python3 patch
Requires: kernel-aurora-core = %{version}-%{release}
Requires: kernel-aurora-modules-extra = %{version}-%{release}
# Not versioned: older installed kernels must not hold back its updates.
Requires: aurora-userpages
Provides: kernel-16k = %{version}-%{release}
Provides: installonlypkg(kernel)

# Crates of the Cargo.lock files in packaging/aurora/upstream.yaml.
BuildRequires:  cargo
Source900:     cargo-vendor.sh
Source901:     crates.list
Source902:     https://static.crates.io/crates/aho-corasick/aho-corasick-1.1.5.crate
Source903:     https://static.crates.io/crates/annotate-snippets/annotate-snippets-0.11.5.crate
Source904:     https://static.crates.io/crates/anstream/anstream-0.6.21.crate
Source905:     https://static.crates.io/crates/anstyle/anstyle-1.0.14.crate
Source906:     https://static.crates.io/crates/anstyle-parse/anstyle-parse-0.2.7.crate
Source907:     https://static.crates.io/crates/anstyle-query/anstyle-query-1.1.5.crate
Source908:     https://static.crates.io/crates/anstyle-wincon/anstyle-wincon-3.0.11.crate
Source909:     https://static.crates.io/crates/bitflags/bitflags-2.13.1.crate
Source910:     https://static.crates.io/crates/block/block-0.1.6.crate
Source911:     https://static.crates.io/crates/cc/cc-1.4.5.crate
Source912:     https://static.crates.io/crates/cexpr/cexpr-0.6.0.crate
Source913:     https://static.crates.io/crates/cfg-if/cfg-if-1.0.4.crate
Source914:     https://static.crates.io/crates/clang-sys/clang-sys-1.9.1.crate
Source915:     https://static.crates.io/crates/clap/clap-4.4.18.crate
Source916:     https://static.crates.io/crates/clap_builder/clap_builder-4.4.18.crate
Source917:     https://static.crates.io/crates/clap_complete/clap_complete-4.4.10.crate
Source918:     https://static.crates.io/crates/clap_derive/clap_derive-4.4.7.crate
Source919:     https://static.crates.io/crates/clap_lex/clap_lex-0.6.0.crate
Source920:     https://static.crates.io/crates/colorchoice/colorchoice-1.0.5.crate
Source921:     https://static.crates.io/crates/env_logger/env_logger-0.10.2.crate
Source922:     https://static.crates.io/crates/env_logger/env_logger-0.8.4.crate
Source923:     https://static.crates.io/crates/errno/errno-0.3.14.crate
Source924:     https://static.crates.io/crates/fastrand/fastrand-2.5.0.crate
Source925:     https://static.crates.io/crates/find-msvc-tools/find-msvc-tools-0.1.12.crate
Source926:     https://static.crates.io/crates/foldhash/foldhash-0.1.5.crate
Source927:     https://static.crates.io/crates/getrandom/getrandom-0.2.17.crate
Source928:     https://static.crates.io/crates/getrandom/getrandom-0.3.4.crate
Source929:     https://static.crates.io/crates/glob/glob-0.3.4.crate
Source930:     https://static.crates.io/crates/hashbrown/hashbrown-0.15.5.crate
Source931:     https://static.crates.io/crates/heck/heck-0.4.1.crate
Source932:     https://static.crates.io/crates/hermit-abi/hermit-abi-0.5.3.crate
Source933:     https://static.crates.io/crates/humantime/humantime-2.4.0.crate
Source934:     https://static.crates.io/crates/is-terminal/is-terminal-0.4.17.crate
Source935:     https://static.crates.io/crates/is_terminal_polyfill/is_terminal_polyfill-1.70.2.crate
Source936:     https://static.crates.io/crates/libc/libc-0.2.189.crate
Source937:     https://static.crates.io/crates/libloading/libloading-0.8.9.crate
Source938:     https://static.crates.io/crates/linux-raw-sys/linux-raw-sys-0.12.1.crate
Source939:     https://static.crates.io/crates/log/log-0.4.34.crate
Source940:     https://static.crates.io/crates/malloc_buf/malloc_buf-0.0.6.crate
Source941:     https://static.crates.io/crates/memchr/memchr-2.8.3.crate
Source942:     https://static.crates.io/crates/minimal-lexical/minimal-lexical-0.2.1.crate
Source943:     https://static.crates.io/crates/nom/nom-7.1.3.crate
Source944:     https://static.crates.io/crates/objc/objc-0.2.7.crate
Source945:     https://static.crates.io/crates/once_cell/once_cell-1.21.4.crate
Source946:     https://static.crates.io/crates/once_cell_polyfill/once_cell_polyfill-1.70.2.crate
Source947:     https://static.crates.io/crates/owo-colors/owo-colors-4.2.3.crate
Source948:     https://static.crates.io/crates/prettyplease/prettyplease-0.2.37.crate
Source949:     https://static.crates.io/crates/proc-macro2/proc-macro2-1.0.107.crate
Source950:     https://static.crates.io/crates/quickcheck/quickcheck-1.0.3.crate
Source951:     https://static.crates.io/crates/quote/quote-1.0.47.crate
Source952:     https://static.crates.io/crates/r-efi/r-efi-5.3.0.crate
Source953:     https://static.crates.io/crates/rand/rand-0.8.8.crate
Source954:     https://static.crates.io/crates/rand_core/rand_core-0.6.4.crate
Source955:     https://static.crates.io/crates/regex/regex-1.13.1.crate
Source956:     https://static.crates.io/crates/regex-automata/regex-automata-0.4.18.crate
Source957:     https://static.crates.io/crates/regex-syntax/regex-syntax-0.8.11.crate
Source958:     https://static.crates.io/crates/rustc-hash/rustc-hash-2.1.1.crate
Source959:     https://static.crates.io/crates/rustix/rustix-1.1.4.crate
Source960:     https://static.crates.io/crates/shlex/shlex-2.0.1.crate
Source961:     https://static.crates.io/crates/similar/similar-2.7.0.crate
Source962:     https://static.crates.io/crates/spin/spin-0.9.9.crate
Source963:     https://static.crates.io/crates/strsim/strsim-0.10.0.crate
Source964:     https://static.crates.io/crates/syn/syn-2.0.119.crate
Source965:     https://static.crates.io/crates/tempfile/tempfile-3.27.0.crate
Source966:     https://static.crates.io/crates/termcolor/termcolor-1.4.1.crate
Source967:     https://static.crates.io/crates/unicode-ident/unicode-ident-1.0.24.crate
Source968:     https://static.crates.io/crates/unicode-width/unicode-width-0.2.2.crate
Source969:     https://static.crates.io/crates/utf8parse/utf8parse-0.2.2.crate
Source970:     https://static.crates.io/crates/wasi/wasi-0.11.1+wasi-snapshot-preview1.crate
Source971:     https://static.crates.io/crates/wasip2/wasip2-1.0.4+wasi-0.2.12.crate
Source972:     https://static.crates.io/crates/winapi-util/winapi-util-0.1.11.crate
Source973:     https://static.crates.io/crates/windows-link/windows-link-0.2.1.crate
Source974:     https://static.crates.io/crates/windows-sys/windows-sys-0.61.2.crate
Source975:     https://static.crates.io/crates/wit-bindgen/wit-bindgen-0.57.1.crate

%description
The Aurora kernel source and shared configuration for supported Apple Silicon
Macs, including MacBook Neo. Matching DTBs and modules are built together.

%package core
Summary: Aurora kernel image and device trees
Requires: coreutils kmod dracut grubby
# A kernel-only upgrade must also restore the legacy speaker graphs.
# EL10: conditional, because tunaOS does not build aurora-audio yet (it needs
# Aurora's PipeWire). Without a speaker daemon the kernel holds the speakers at
# their floor.
Requires: (aurora-audio >= 4.1-12 if aurora-audio)
Requires: (aurora-platform-core >= 44-23 if aurora-platform-core)
# 20261107-6 counts a kernel without a dtb-abi marker as generation 1. An older
# update-m1n1 refuses it, and kernel-install then stops before this kernel's
# initramfs and boot entry (#319).
Requires: update-m1n1 >= 20261107-6
# sep-key interfaces 3 and 4 (linux#1506, #1544): aurora-fido before 0.2.0-2
# speaks only 1 and 2 and crash-loops against this kernel.
Conflicts: aurora-fido < 0.2.0-2
# linux#3212 refuses the first speaker grant after another file wrote the mux.
# The self-check of speakerguardd-v2 before 0.69 (without speakerguardd#269)
# writes it that way and fails, and the speakers stay at the kernel's floor.
Conflicts: speakerguardd-v2 < 1.0.0~alpha.2-0.69
# SN012776 amp settings come from the DT that aura 1.0.0b5 fills in
# (https://github.com/aurora-silicon/linux/pull/981,
# https://github.com/aurora-silicon/aura/pull/75); under an older Stage 2
# the speakers stay off. This pin's J473 device tree runs HDMI from the
# primary display processor (linux#3405), which needs aura 1.0.0b18
# (aura#544), so require it.
Requires: aura >= 1.0.0~b18
# apple-avd loads apple/avd-fw-v*.bin from /usr/lib/firmware; without the
# images the decoder does not probe. Its queued transport needs queue ABI 2
# with per-image codec VP pools (avd-fw 6756ca99), and the T8122 (M3) device
# tree maps the CM3 SRAM at +0x90000 (linux#2586), which only the 64 KiB v4
# image of avd-fw ea8ae7c8 fits: the older 0x12000-byte image fails the probe
# with -EINVAL. ea8ae7c8 is 0.1-4 on Fedora 44 but 0.1-5 on Fedora 45, whose
# 0.1-4 is the older firmware rebuilt with LLVM 22.
%if 0%{?fedora} >= 45
Requires: avd-fw >= 0.1-5
%else
Requires: avd-fw >= 0.1-4
%endif
Provides: kernel-uname-r = %{krel}
%if %{ctxr_execmem}
Provides: aurora-ctxr-execmem
%endif
Provides: installonlypkg(kernel)
Provides: kernel-16k-core = %{version}-%{release}

%description core
Aurora kernel image and device trees for Fedora's kernel-install boot pipeline.

%package modules-extra
Summary: Matching Aurora kernel modules
Requires: kernel-aurora-core = %{version}-%{release}
Provides: kernel-modules-uname-r = %{krel}
Provides: installonlypkg(kernel)
Provides: kernel-16k-modules-extra = %{version}-%{release}

%description modules-extra
Matching modules for the Aurora kernel.

%package -n aurora-userpages
Summary: Run programs with 4K userspace pages on the Aurora kernel
Requires: grubby

%description -n aurora-userpages
The userpages launcher runs a program and its descendants with another
userspace page size, such as 4K pages on the 16K Aurora kernel:
userpages 4k COMMAND. It is built from the kernel source, whose private
prctl interface it uses. The kernel offers 4K userspace pages by default;
user4k=off on the kernel command line turns them off.

%prep
%autosetup -p1 -n linux-%{commit}
tar -xzf %{SOURCE7}
cp %{SOURCE1} .config
scripts/kconfig/merge_config.sh -m .config arch/arm64/configs/asahi.config %{SOURCE4}
scripts/config --set-str LOCALVERSION '' --disable LOCALVERSION_AUTO --set-str SYSTEM_TRUSTED_KEYS '' --set-str SYSTEM_REVOCATION_KEYS ''
# Keep the real source tree at commit-invariant linux-aurora so Kbuild's
# realpath-based paths stay stable across kernel commit bumps for ccache,
# while preserving the linux-%{commit} path for RPM section entrypoints and
# track-sources.py's archive_root check.
cd ..
rm -rf linux-aurora
mv "linux-%{commit}" linux-aurora
ln -sfn linux-aurora "linux-%{commit}"
cd linux-aurora

%build
export CARGO_HOME="%{_builddir}/aurora-cargo-home" CARGO_NET_OFFLINE=true
bash %{SOURCE900} %{SOURCE901} "%{_sourcedir}" "$CARGO_HOME"
cd "$(pwd -P)"
export ARCH=arm64 RUSTC_BOOTSTRAP=1
export RUST_LIB_SRC=/usr/lib/rustlib/src/rust/library
echo "Kernel build parallelism: %{?_smp_mflags} (smp_build_ncpus=%{?_smp_build_ncpus}, nproc=$(nproc))"
# Build the pinned, corrected generator. It independently compiles its fixtures.
python3 tools/aurora-bindgen/build.py --output-dir "$PWD/private-bindgen" --archive %{SOURCE8}
export BINDGEN="$PWD/private-bindgen/rust-bindgen-0.73.2/target/release/bindgen"
# When CCACHE_DIR is set, use single-word ccache symlinks so rust/Makefile's
# -Clinker=$(HOSTCC) does not split a multi-word "ccache clang" command.
set --
if [ -n "${CCACHE_DIR:-}" ] && command -v ccache >/dev/null 2>&1; then
  ccache_bin="$PWD/.ccache-bin"
  ccache_exe="$(command -v ccache)"
  mkdir -p "$ccache_bin"
  ln -sfn "$ccache_exe" "$ccache_bin/clang"
  ln -sfn "$ccache_exe" "$ccache_bin/clang++"
  set -- "CC=$ccache_bin/clang" "HOSTCC=$ccache_bin/clang" "HOSTCXX=$ccache_bin/clang++"
  ccache --zero-stats
fi
make LLVM=1 "$@" LOCALVERSION=-%{release}.aarch64 BINDGEN="$BINDGEN" olddefconfig
python3 %{SOURCE5} arch/arm64/configs/asahi.config %{SOURCE4} .config
ctxr=0
if grep -qx 'CONFIG_ARM64_CTXR_EXECMEM=y' .config; then ctxr=1; fi
if [ "$ctxr" != %{ctxr_execmem} ]; then
  echo "kernel-aurora.spec: set ctxr_execmem to $ctxr, which this pin's configuration resolves to" >&2
  exit 1
fi
make LLVM=1 "$@" LOCALVERSION=-%{release}.aarch64 BINDGEN="$BINDGEN" rustavailable
make LLVM=1 "$@" LOCALVERSION=-%{release}.aarch64 BINDGEN="$BINDGEN" %{?_smp_mflags} Image modules dtbs
[ "$(make -s LLVM=1 "$@" LOCALVERSION=-%{release}.aarch64 BINDGEN="$BINDGEN" kernelrelease)" = "%{krel}" ]
# kmod/Makefile builds the Rust engine with cargo (crates from its Cargo.lock,
# core and alloc from rust-src), then links it with the C glue against this tree.
make -C apfs-%{apfs_commit}/kmod LLVM=1 "$@" KDIR="$PWD" LOCALVERSION=-%{release}.aarch64 BINDGEN="$BINDGEN" %{?_smp_mflags} modules
# The launcher includes this tree's prctl.h, so its numbers match the kernel.
make -C tools/aurora-userpages
if [ -n "${CCACHE_DIR:-}" ] && command -v ccache >/dev/null 2>&1; then
  ccache --show-stats
fi

%install
cd "$(pwd -P)"
export ARCH=arm64 RUSTC_BOOTSTRAP=1
make LLVM=1 LOCALVERSION=-%{release}.aarch64 %{?_smp_mflags} INSTALL_MOD_PATH=%{buildroot}/usr INSTALL_MOD_STRIP=1 modules_install
make LLVM=1 LOCALVERSION=-%{release}.aarch64 %{?_smp_mflags} M="$PWD/apfs-%{apfs_commit}/kmod" INSTALL_MOD_PATH=%{buildroot}/usr INSTALL_MOD_DIR=extra INSTALL_MOD_STRIP=1 modules_install
depmod -ae -F System.map -b %{buildroot}/usr %{krel}
install -Dm644 arch/arm64/boot/Image %{buildroot}/usr/lib/modules/%{krel}/vmlinuz
install -m644 .config %{buildroot}/usr/lib/modules/%{krel}/config
install -m644 System.map %{buildroot}/usr/lib/modules/%{krel}/System.map
install -m644 %{SOURCE6} %{buildroot}/usr/lib/modules/%{krel}/dtb-abi
mkdir -p %{buildroot}/usr/lib/modules/%{krel}/dtb/apple
cp arch/arm64/boot/dts/apple/*.dtb %{buildroot}/usr/lib/modules/%{krel}/dtb/apple/
rm -f %{buildroot}/usr/lib/modules/%{krel}/build %{buildroot}/usr/lib/modules/%{krel}/source
find %{buildroot}/usr/lib/modules/%{krel} -type f -name '*.ko' > modules.files
sed -i 's@%{buildroot}@@' modules.files
find %{buildroot}/usr/lib/modules/%{krel} -maxdepth 1 -type f ! -name vmlinuz ! -name config ! -name System.map ! -name dtb-abi >> metadata.files
sed -i 's@%{buildroot}@@' metadata.files
# kernel-install runs depmod again, which only moves these files' timestamps.
sed -i 's@^/usr/lib/modules/%{krel}/modules\.@%%verify(not mtime) &@' metadata.files
install -Dm755 tools/aurora-userpages/userpages %{buildroot}%{_bindir}/userpages
%{__strip} %{buildroot}%{_bindir}/userpages
install -Dm644 tools/aurora-userpages/README.rst %{buildroot}%{_docdir}/aurora-userpages/README.rst

%check
export CARGO_HOME="%{_builddir}/aurora-cargo-home" CARGO_NET_OFFLINE=true
test -f %{buildroot}/usr/lib/modules/%{krel}/extra/apfs.ko
grep -qE '(^|/)extra/apfs\.ko:' %{buildroot}/usr/lib/modules/%{krel}/modules.dep
# Every installed module must still carry its signature.
unsigned=$(find %{buildroot}/usr/lib/modules/%{krel} -name '*.ko' -print0 | xargs -0 -r -n 32 -P "%{?_smp_build_ncpus}%{!?_smp_build_ncpus:1}" sh -c 'for f in "$@"; do tail -c 28 "$f" | grep -q "~Module signature appended~" || printf "%s\n" "$f"; done' _ | head -5)
if [ -n "$unsigned" ]; then
  echo "kernel-aurora.spec: unsigned modules: $unsigned" >&2
  exit 1
fi

%posttrans core
if [ -x /usr/bin/kernel-install ]; then
  /usr/bin/kernel-install add %{krel} /usr/lib/modules/%{krel}/vmlinuz || exit 1
fi

%preun core
if [ -x /usr/bin/kernel-install ]; then
  /usr/bin/kernel-install remove %{krel} || :
fi

%posttrans -n aurora-userpages
# The kernel offers 4K userspace pages without an argument now. Earlier
# packages added user4k=on to every boot entry; take it out once. An owner's
# user4k=off stays. The state file is written only after a checked read of
# every boot entry shows the argument gone from them and from
# /etc/kernel/cmdline, so a failed read or removal is retried next update.
removed=/var/lib/aurora/user4k-arg-removed
cmdline=/etc/kernel/cmdline
carries() { grep -qE '(^|[[:space:]"])user4k=on([[:space:]"]|$)'; }
if [ ! -e $removed ] && entries=$(grubby --info=ALL 2>/dev/null); then
  present() {
    { [ -f $cmdline ] && carries < $cmdline; } ||
      echo "$entries" | grep -E '^args=' | carries
  }
  if present; then
    grubby --update-kernel=ALL --remove-args=user4k=on || :
    entries=$(grubby --info=ALL 2>/dev/null) || entries='args="user4k=on"'
  fi
  if ! present; then
    mkdir -p "$(dirname $removed)" && touch $removed || :
  fi
fi

%files
%license COPYING

%files core -f metadata.files
%dir /usr/lib/modules/%{krel}
/usr/lib/modules/%{krel}/vmlinuz
/usr/lib/modules/%{krel}/config
/usr/lib/modules/%{krel}/System.map
/usr/lib/modules/%{krel}/dtb-abi
/usr/lib/modules/%{krel}/dtb/

%files modules-extra -f modules.files
%dir /usr/lib/modules/%{krel}/kernel

%files -n aurora-userpages
%license COPYING
%{_bindir}/userpages
%{_docdir}/aurora-userpages/

%changelog
* Thu Dec 24 2026 BL3IP <230514768+BL3IP@users.noreply.github.com> - 7.3.0-95.aurora
- Enable KASLR, MGLRU, sched_ext, crash dumps, livepatch, fs-verity,
  memory-failure handling, AF_XDP, I/O latency cgroups and hardened usercopy
  in fedora.config, matching Fedora's kernel and aurora_defconfig.
  validate-config.py now fails the build if Kconfig drops any of them, or
  E0PD, which keeps KASLR from turning page table isolation on.

* Thu Dec 24 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-94.aurora
- Pin linux at ecd83d78d58a. The fans start earlier under load on many
  Macs that got very hot, among them the 14-inch MacBook Pro and the Mac
  mini with M4 and the Mac mini with M6. On Macs with the base M5, a
  program less often loses its picture when another one draws at the same
  time.

* Thu Dec 24 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-93.aurora
- Pin linux at 81b8fa8119c8. Security fixes from Linux for network,
  Bluetooth, USB input and sound. Please install all updates and restart.

* Thu Dec 24 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-92.aurora
- Pin linux at 2da6454c36e9. The left-back USB-C port of the 14-inch
  MacBook Pro with M5 Pro works. Wrong or missing parts of the picture on
  Macs with M3 and M4 and graphics crashes on Macs with M5 should no
  longer happen. Macs with M5 Pro could restart when another computer on
  the USB-C cable restarted twice during one sleep. On the Mac mini with
  M6, the picture on HDMI stays on at start.
  A MacBook that was started with its lid closed can sleep.

* Wed Dec 23 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-91.aurora
- Pin linux at bcdb2948b321. On the 14-inch and 16-inch MacBook Pro with
  M4 Pro, the keyboard and trackpad could stop working after a deep sleep
  until the Mac was switched off; this should no longer happen. The
  16-inch MacBook Pro with M5 Pro gets graphics acceleration.

* Wed Dec 23 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-89.aurora
- Pin linux at 97e6863748ac. With KDE on a MacBook Air with M4, the
  display could fail at the login screen and the Mac restart; this should
  no longer happen. The keyboard light no longer gets brighter than under
  macOS, and the 14-inch MacBook Pro with M4 no longer drives its screen
  above 600 nits. Nothing else changes.

* Wed Dec 23 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-88.aurora
- Pin linux at ad6dc4f47178. The MacBook Neo keeps its Wi-Fi when the
  wireless country changes during a connection, for example when Australia
  is chosen as the time zone. On the M2 Mac mini the driver no longer
  sends the request after which the display firmware sometimes crashed at
  start and left the HDMI monitor dark.
  On the M4 Pro and M4 Max a USB 3 dock can no longer get into a loop of
  resets when link power saving is on. Nothing else changes.

* Wed Dec 23 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-87.aurora
- Pin linux at ecade607cd56. 80 fixes that Linux released for 7.3 up to
  7.3.10, against data loss, crashes and security problems in file
  systems, networking, Bluetooth and memory management. A Mac with a USB
  disk in use now sleeps lightly instead of cutting the disk off. MacBook
  Neo: Wi-Fi joins networks more reliably. M4 Macs and external monitors:
  dark colours no longer turn black while the pointer is visible. M4 Pro
  Macs no longer restart in deep sleep when the security chip driver is
  missing. A crash in the graphics driver is fixed. The hardware video
  decoder refuses broken H.264 and AV1 streams. Normal users can no longer
  load BPF programs.

* Tue Dec 22 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-86.aurora
- Pin linux at 461837dc6091. 14- and 16-inch MacBook Pro with M4 Pro: the
  Mac goes into deep sleep with the lid closed or when told to sleep. A
  USB-C hub or monitor no longer keeps it from going to sleep.

* Tue Dec 22 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-84.aurora
- Pin linux at 94f58732cb79. MacBook Pro, Mac mini, Mac Studio and Mac
  Pro with M2 Pro, M2 Max or M2 Ultra: Aurora starts again after an
  install or update. MacBook Neo: the pointer shows on an external
  monitor. MacBook Neo: the "Adjust for TV" setting no longer freezes an
  external monitor. MacBook Pro with M4 Pro or M5 Pro: several quick
  restarts no longer lead to Apple's "reinstall macOS" screen. MacBook
  Pro with M5 Pro: the Mac can go back to sleep after Wi-Fi or Bluetooth
  wakes it, instead of staying on with black screens. MacBook Neo: open
  Wi-Fi networks without a password work.

* Tue Dec 22 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-83.aurora
- Pin linux at 287804b7286c. MacBook Pro with M4 Pro or M5 Pro: several
  quick restarts no longer lead to Apple's "reinstall macOS" screen.
  MacBook Pro with M5 Pro: the Mac can go back to sleep after Wi-Fi or
  Bluetooth wakes it, instead of staying on with black screens. MacBook
  Neo: open Wi-Fi networks without a password work.

* Tue Dec 22 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-82.aurora
- Pin linux at 9a11280f695c, the last tested 7.3 main (a8f87bd4b157)
  with SME hidden by default again. Electron apps older than version 45
  crash at start on M4 and newer Macs when SME is shown. External
  monitors on the MacBook Neo work with the default graphics driver.

* Mon Dec 21 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-80.aurora
- Pin linux at 14684aee7579. Drop linux#7095. It froze the screen under
  Hyprland on M4 Macs, because every frame with the hardware cursor was
  refused. Nothing else changes.

* Mon Dec 21 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-79.aurora
- Pin linux main at 5d87fa79150a. Fix the M1/M2 GPU stall under sustained
  compute (linux#7126), the brcmfmac flowring use-after-free (linux#7109),
  stale GPU page lists after reclaim (linux#7105) and the queue slot race on
  M1/M2 with drm_aurora (linux#7160). Also linux#7163 and linux#7164.

* Sun Dec 20 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-78.aurora
- Pin linux main at 9e644d8c8d06: J700 external 4K60 DP PIODMA + legacy
  DTB fallback (linux#7060), Classic agx_stats freq telemetry (linux#7064),
  M4 Max render park (linux#6797), and ANS/dm-inlinecrypt fixes (#7066-#7069).

* Sun Dec 20 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-77.aurora
- Pin linux main at c0afbd055f33 for the MacBook Neo display and backlight
  fix. Accept low DCP firmware IOVAs in high DMA windows (linux#7053).

* Sun Dec 20 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-76.aurora
- Pin linux main at cd1edf5a5154: linux#6910 (drm/aurora M3+ default +
  drm/asahi coexistence with CONFIG_DRM_AURORA=m and CONFIG_DRM_ASAHI=m),
  linux#6997 (fw27 external swap latch), linux#7023 (T8152 S2R), linux#7025,
  and linux#7026 (drm/aurora agx_stats sysfs telemetry).
- Refresh kernel-aurora/config to set CONFIG_DRM_ASAHI=m and
  CONFIG_DRM_AURORA=m matching arch/arm64/configs/asahi.config.

* Sun Dec 20 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-75.aurora
- Pin linux rtb-1 at eaa4888ea110: linux#6949 (T8152 M6 Mac mini: accept the
  Stage 2 SEP DART handoff, backport of #6911), linux#6802 (IOMFB surfaces on
  all boards), linux#6823 (T6050 ISP to ANE link) and linux#6813 (rtb-1 DT
  checks), on top of 87d21ba7.
* Fri Dec 18 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-74
- Pin linux rtb-1 at 87d21ba70286: linux#6805 (ADT wake-reasons and sleep-ssps),
  linux#6827 (J813 WoWLAN s2idle MSI wake forwarding), and linux#6817 (Neo
  external display H17P scanout / retirement), on top of b06c27f1 (SME off + apfs.ko).

* Fri Dec 18 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-73.aurora
- Update linux rtb-1 pin to b06c27f1b913 (#6809 reverts #6775: SME stays
  off by default on Apple CPUs without SVE; opt in with id_aa64pfr1.sme=2).

* Fri Dec 18 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-72.aurora
- Update linux rtb-1 pin to fabc832758e9 (includes HDMI S2R #6760/#6765,
  J873g USB hub #6759, CLPC/PMP DT warnings #6794, ZA ptrace #6777, SME #6775).
- Build apfs.ko from aurora-silicon/apfs ceffd9e0 with the kernel, install it
  in /usr/lib/modules/<release>/extra signed with the build's key, and refresh
  modules.dep so 'modprobe apfs' works on a stock install.

* Thu Dec 17 2026 DjDeveloperr <hey@djdev.me> - 7.3.0-70
- Restore Linux e5ad5200035c while a deep-sleep reset on the M4 Mac mini with
  the 7.3.0-69 kernel is investigated (aurora-silicon/alarm-aurora#779).

* Thu Dec 17 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-69
- rtb-1 bcb9601: J773g HDMI works again; dcpext0 drives the HDMI port only
  (aurora-silicon/linux#6670).

* Wed Dec 16 2026 DjDeveloperr <hey@djdev.me> - 7.3.0-68
- Pin Linux e5ad5200035c to restore boot on the M2 Mac mini (linux#6602).

* Wed Dec 16 2026 DjDeveloperr <hey@djdev.me> - 7.3.0-67
- Pin linux to c7eccabbc8ee for RTB-1.

* Tue Dec 15 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-66
- Build in the TPM TIS driver and the EFI IMA measurement policy.

* Tue Dec 15 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-65
- Select 07adaadd88ab for Testing and Edge. T6031 (M3 Max) still lacks GPU support.

* Mon Dec 14 2026 DjDeveloperr <hey@djdev.me> - 7.3.0-64
- Bump kernel-aurora to aurora-silicon/linux 240a807d22a5 (includes #6246 M2/G14 D4 fix and Wave 10 G17/platform fixes).

* Mon Dec 14 2026 DjDeveloperr <hey@djdev.me> - 7.3.0-63
- Hotfix kernel-aurora to aurora-silicon/linux ea11026018db (includes #6235
  MacBook Neo J700/H17P camera-indicator 90% black-screen fix, plus #6164,
  #6166, #6181, #6189, #6190, #6191, #6192, #6193, #6198, #6200).
* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-61
- Track aurora-silicon/linux main at acc5677327eb (#6020 T6041 nub_spmi3/nub_spmi4,
  #6005, #5983 THP, #6014, #6018, #6008, #6017, #5991, #6022).

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-60
- kernel-aurora-core requires update-m1n1 >= 20261107-6 (satisfied by
  update-aura, which provides update-m1n1 = 20261124-19 and later). An
  older update-m1n1 counts a kernel without a dtb-abi marker as DT ABI
  generation 0 and refuses this kernel's trees, stopping kernel-install
  before the initramfs and boot entry (#319, #320).

* Sat Dec 12 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-59
- Track aurora-silicon/linux main at 2e6edd1.

* Wed Dec 09 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-58
- Pin aurora-silicon/linux main at 5c54ae5ad223 (aurora-edge-20261209-1223,
  kernel-release run 48282995863): carries M4 Pro T6040 27.2 GPU/AVE/ANE
  (#5008/#5000/#5002), hardware camera-LED / kernel privacy indicator split
  (#5169/#5246/#5149), J616s USB dwc3 fix (#5261), Touch ID SPI (#5147),
  J713 AOP (#5156), and M4 brightness swap defer (#5287).

* Tue Dec 08 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-57
- Pin aurora-silicon/linux main at 84734bd09c79 for the Aurora Nightly
  2026-12-08 (530 first-parent PRs after f5f6446c: HDCP transmitter
  reland, DCP hardware scaling, M4 Air DCP piodma fix #4938, M4/M5/G18
  sleep and power fixes, M5 GPU TA/3D overlap, AVE HDR10/26B123 MCTF).
  olddefconfig resolves the new options (CONFIG_DRM_APPLE_HDCP=y) and
  validate-config.py passes.

* Sun Dec 06 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-56
- aurora-userpages no longer adds user4k=on: the pinned kernel carries
  linux#2731 (ffe545f4) and offers 4K userspace pages without it; user4k=off
  still turns them off. %%posttrans takes the user4k=on that earlier
  packages added out of the boot entries and /etc/kernel/cmdline once, and
  writes /var/lib/aurora/user4k-arg-removed only after that removal worked
  (or found nothing), so a failed one is retried by the next update. An
  older kernel still installed (before 7.3.0-42) and booted as a fallback
  then runs without 4K userspace pages until it is removed.

* Sun Dec 06 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-55
- Pin aurora-silicon/linux main at f5f6446c for the Aurora Nightly
  2026-12-06.2. It adds linux#2989: Apple NVMe sends every flush to the
  drive and treats FUA as not durable, so fsync() survives a hard reset
  (linux#4469, data loss). config and fedora.config are unchanged;
  olddefconfig resolves the new options and validate-config.py passes.

* Sat Dec 05 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-54
- Pin aurora-silicon/linux main at 43600d85 (merge of linux#4457), the
  Aurora Nightly 2026-12-06 kernel. It includes linux#4256 (M5 boot panic
  in apple_admac: hold the fw27 DCP idle-off until the DP audio DMA has
  suspended). config and fedora.config are unchanged; olddefconfig
  resolves the new options and validate-config.py passes.

* Sat Dec 05 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-53
- Pin aurora-silicon/linux main at 1675a623 (merge of linux#3652), the
  Aurora Nightly 2026-12-05 kernel. It stops one merge before linux#3685,
  which lowers G17 GPU throughput on the A18 Pro (about 22% in glmark2).
  config and fedora.config are unchanged; olddefconfig resolves the new
  options and validate-config.py passes.

* Wed Dec 02 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-52
- Enable CONFIG_TYPEC_TPS6598X_DEBUG_COMMANDS in kernel-aurora/config, the
  root-only debugfs interface tuxvdmtool uses to reboot a Mac on a USB-C
  cable from this one.
- Conflict with speakerguardd-v2 before 1.0.0~alpha.2-0.69, whose silent
  self-check fails on this kernel (linux#3212, speakerguardd#269).

* Wed Dec 02 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-51
- Pin aurora-silicon/linux main at 9177b2d4 (merge of linux#3916), the
  nightly freeze kernel. It carries linux#3886, which reverts linux#3668 and
  eb64ee5f (they reset the M1 Pro/Max at s2idle), and linux#3907 (the M3
  G16 GPU binds again).
  config and fedora.config are unchanged; olddefconfig leaves the new
  CONFIG_CPU_IDLE_GOV_TEO_DEFAULT unset.

* Wed Dec 02 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-50
- Pin aurora-silicon/linux main at 6c83a2a6 for Edge qualification.

* Wed Dec 02 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-49
- Track aurora-silicon/linux main at f53f2fe.

* Tue Dec 01 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-48
- Pin aurora-silicon/linux main at ca5ea532 (merge of linux#2673, J713 USB-C
  external display). Adds linux#2962, #3356, #3638, #3677, #3405 and #3689;
  #3689 accepts the byte-sized OSLog buffer aura 1.0.0b18 hands the DCP over
  with. config and fedora.config are unchanged; olddefconfig resolves the two
  lines asahi.config gained (CONFIG_HID_APPLE_MTP_KIWI=m, CONFIG_USB_BILLBOARD=m).
- Require aura 1.0.0b18, the Stage 2 these device trees need (aura#544).

* Sat Nov 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-47
- Enable CONFIG_DRM_AMDGPU_SI, CONFIG_DRM_AMDGPU_CIK, and CONFIG_DRM_AMD_DC_SI
  in kernel-aurora/config so GCN 1.0/1.1/1.2 eGPUs can bind amdgpu, matching
  aurora_defconfig.
- Pin published Linux 844781f1 with the Radeon and AMDGPU fixes in #3464 and #3466.

* Sat Nov 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-46
- Pin aurora-silicon/linux main at 4a42f310. Adds the K114s dark-panel fix
  (linux#3427: keep iBoot's refresh rate) and linux#3416, #3436, #3358 and
  #3423 (ANE, AVD H.264, Thunderbolt).

* Sat Nov 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-45
- Pin aurora-silicon/linux main at e25b4a0b. Adds the K boards' Touch ID
  (linux#3376) and the other fixes merged since 94ea195b.

* Sat Nov 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-44
- Pin aurora-silicon/linux main at 94ea195b, the frozen nightly SHA. Adds
  the rest of the K-board set: the shared internal panel (linux#3350),
  writable NVRAM (linux#3383), PMU RTC and SD reader (linux#3363), plus
  the other fixes merged since dc7c873a.

* Fri Nov 27 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-43
- Pin aurora-silicon/linux main at dc7c873a (merge of linux#3337). Adds the
  K114s/K116c device trees (USB-C, N1, GPU, sound/AOP, ANE, MagSafe, USB4)
  and the fixes merged since a851ca0e, among them linux#2818, linux#3252,
  linux#3256 (SEP HDCP client), linux#3343 (J615 DP855), linux#2395 (T8132
  MagSafe) and linux#3178.

* Fri Nov 27 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-42
- Pin aurora-silicon/linux main at a851ca0e (merge of linux#3236). 9125b314
  was an 11-14 candidate outside main; its two G17 render-pool commits
  are on main as linux#1946 and linux#1948. The pin brings two weeks of
  merged fixes, among them linux#3133 (T6030 DCP on firmware 27.2),
  linux#2533 (T8132 PMP on 27.2), linux#2189 (M4 Air display DART),
  linux#2576 (M3 Air MTP), linux#3177 (M2 mini AFK display services),
  linux#3182 (G14 firmware 27.2 pool lifetime) and linux#3236 (DCP
  DisplayPort service endpoint).
- Require aura 1.0.0b17, the Stage 2 these device trees are qualified with.

* Mon Nov 16 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-41
- Require avd-fw 0.1-3 or later, so a kernel installed or upgraded on its
  own always has the video decoder firmware it loads (queue ABI 2 with
  per-image codec VP pools). Without it the decoder fails to probe with
  -ENOENT and its power domains never reach sync_state.
- Require avd-fw ea8ae7c8 (0.1-4 on Fedora 44, 0.1-5 on Fedora 45), whose
  v4 image fits the T8122 CM3 SRAM window at +0x90000 that linux#2586 maps.
  With the older 0x12000-byte image the M3 decoder fails to probe with
  -EINVAL.

* Sat Nov 14 2026 Diljit Singh <hey@djdev.me> - 7.3.0-40
- Pin cand/7.3.0-40 9125b314, the MacBook Neo (J700) rig's release
  candidate kernel (qualified on hardware first); 2 first-parent commits
  after be8d4cd1:
  - drm/asahi: g17: give back the pool pages of kept render graphs
  - drm/asahi: g17: let a refused render take back idle render pools

* Sat Nov 14 2026 Diljit Singh <hey@djdev.me> - 7.3.0-39
- Pin integration/aurora be8d4cd1, the MacBook Neo (J700) rig's release
  candidate kernel (qualified on hardware first); 5 first-parent commits
  after d89d8c0c:
  - linux#1892 drm/asahi: g17: G17P cross-queue sync fast paths and compute
    MCache tables
  - linux#1896 dt-bindings: phy: ti,cd2e22: give apple,tunable the type its
    other users have
  - linux#1901 tools/asahi: stop a timed-out host test's whole process group
  - linux#1926 drm/asahi: g17: say why the watchdog gave up on a command
  - linux#1925 drm/asahi: g17: do not report a closed client's unfinished
    work as a lost device

* Sat Nov 14 2026 Diljit Singh <hey@djdev.me> - 7.3.0-38
- Pin integration/aurora d89d8c0c, the MacBook Neo (J700) rig's release
  candidate kernel (qualified on hardware first); 43 first-parent commits
  after 2129f551:
  - linux#1842 drm/asahi: rate-limit the GPU fault, timeout and
    channel-error reports
  - linux#1828 drm/asahi: g13: defer freeing a completed command until its
    stamps land
  - linux#1817 drm/apple: fabric: no DP-alt PHY power-on for a Thunderbolt
    tunnel
  - linux#1841 [Joshua's agent] arm64: dts: apple: t6050-k114c: describe
    the USB4/Thunderbolt router on the right USB-C port
  - linux#1804 perf: apple_m1: T8142 (M5) core PMU, enabled on J815
  - linux#1854 arm64: dts: apple: t6050: make die0's range cover the ISP
    watchdog
  - linux#1819 drm/apple: don't report a tunneled display without usable
    modes
  - linux#1838 drm/asahi: drain deferred BO cleanup after immediate GEM
    close
  - linux#1818 drm/apple: dptxep: record the tile hint of a tunneled sink
    on 26.6
  - linux#1857 arm64: dts: apple: t6041-j575c: cite the ADT instead of
    guesses
  - linux#1803 media: apple: ave: T8142 (M5) hardware encoder, enabled on
    J815
  - linux#1823 drm/asahi: g17: release pairs, queues and contexts held by
    stamps that never arrive
  - linux#1864 thermal: apple: Poll the J713 PMP sensors slowly while cool
  - linux#1836 drm/asahi: g17: accept staged renders on the A18 Pro
  - linux#1837 drm/asahi: mark an exiting client's G17 VMs closed before
    its handles close
  - linux#1858 arm64: dts: apple: t6041-j575c: add the Stockholm NFC
    controller
  - linux#1852 drm/asahi: g17: wait for render backing as long as for a
    compute queue
  - linux#1860 drm/asahi: mmu: translate an IOVA under the VM reservation
    alone
  - linux#1875 drm/apple: allocate DCP property-dictionary chunks with
    kvzalloc
  - linux#1853 drm/asahi: g17: A18 Pro: report the performance state, its
    frequency and busy time
  - linux#1869 drm/asahi: g17: count a queue's overlapping stages once in
    fdinfo
  - linux#1830 HID: K116s trackpad: clamp the oversized report size, parse
    the Trackpad26 frames
  - linux#1801 centauri: scan all 38 channels, free function 1's IRQs
    before its devres does
  - linux#1802 soc: apple: T8142: echo RTKit OSLOG counters, never stack an
    unanswered AP idle notice
  - linux#1868 drm/apple: offer only the 120 Hz mode on the firmware 27
    internal panel
  - linux#1856 arm64: dts: apple: t6050-k116s: Enable the video decoder
  - linux#1867 drm/asahi: g18: cut the per-job submit overhead (batched
    audits, cached command encoding)
  - linux#1859 arm64: dts: apple: t6050-k116s: leave the DCP clocks and
    scratch to the loader
  - linux#1866 drm/asahi: g17: report compute admission timeouts; M5:
    configure a queue's host port before installing it
  - linux#1885 Revert "drm/asahi: drain deferred BO cleanup after immediate
    GEM close"
  - linux#1887 drm/apple: fix AFK compact-service slot leak and spurious
    brightness-pending warning at suspend
  - linux#1891 drm/apple: send update_notify_clients as client flags on
    request
  - linux#1890 arm64: dts: apple: t6041: describe the ISP DART's address
    filter
  - linux#1886 arm64: dts: apple: t8132-j604: describe the trackpad actuator
  - linux#1872 power: apple: describe T8132 PMP report children
  - linux#1865 thermal: apple-pmp: fix J773g thermal zone registration
  - linux#1871 t6041-j575c: USB-C displays on all four back ports
  - linux#1884 ASoC: apple: macaudio: add a fixed speaker ceiling for
    machines without sense
  - linux#1883 accel/ane: T8142 (M5) Neural Engine, enabled on J815
  - linux#1882 accel/ane: accept H17 programs from Apple's zin_ane_compiler
    10.205 (on #1790)
  - linux#1874 T8142: power the ISP down while the camera is idle
  - linux#1888 arm64: dts: apple: t8132-j604: enable the speakers
  - linux#1893 drm/asahi: g17: admit A18 Pro ray-traversal commands one
    client at a time

* Sat Nov 14 2026 Diljit Singh <hey@djdev.me> - 7.3.0-37
- Pin integration/aurora 2129f551, the kernel the MacBook Neo (J700) rig's
  default runs on since 2026-11-13 (qualified on hardware first); 125
  first-parent commits after 92195659:
  - MacBook Neo (T8140): resume trims (#1715, #1717), the G17 GPU refuses a
    sleep its commit cannot stop instead of staying stopped (#1839), crash
    logs from the firmware data segment when the boot loader describes it
    (#1731), the TG0 local-TLB flush for 4K user pages (#1509).
  - M4 Air (J713): suspend-to-RAM (#1314) with the CIO default (#1855).
  - Other: K116s AOP endpoints (#1645), J575c Type-C re-init (#1671).
- config and fedora.config are unchanged.

* Thu Nov 12 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-36
- Pin integration/aurora 92195659 (linux#1663), 29 merges (111 commits)
  after 2b05915f:
  - MacBook Neo (T8140): the AVE complex is now the parent power domain of
    the video encoders and the PMC VENC cluster vote (#1663). With encoder 0
    enabled by aura, the first wake from suspend-to-RAM no longer resets the
    Mac. Also a faster DRAM-kept wake with the PHY set up again
    after a deep sleep (#1658), the internal panel lit from the resume
    (#1631), SoC fabric power states (#1298), the second encoder described
    (#1626) and SIO AES revision 5 (#1622).
  - Display: firmware-27 HDR brightness hints, PQ with DSC, default RGB for
    SDR and VRR pairing on externals (#1614, #1641, #1640, #1613); A500 and
    500 thunk build fixes (#1629, #1630).
  - GPU and media: G17 25G83 channel-error and tiling fixes (#1662, #1644),
    ProRes on T6050 and T6041 (#1586, #1260), JPEG and scaler engines on more
    SoCs (#1617, #1616), J613 ISP preview (#974), T600x ANE hang recovery
    (#1660).
  - Boot chain: the lockdown LSM is built and started early, so secure-path
    boots raise lockdown to integrity by themselves; other boots stay at none
    (#1636).
  - Other: J716c USB4 display routing and GPU handoff (#1273, #1276), J616s
    panel bus and TMP103 read-only (#1642), J316s NFC (#1621), J614c/J616c
    ANE and JPEG (#1467), quieter boot warnings (#1623, #1635).
- config and fedora.config are unchanged. asahi.config now sets
  CONFIG_I2C_DP855=m, CONFIG_SENSORS_TMP103=m and the lockdown LSM
  (CONFIG_SECURITY_LOCKDOWN_LSM=y, _EARLY=y, LOCK_DOWN_KERNEL_FORCE_NONE=y,
  CONFIG_APPLE_AURORA_BOOT_SECURITY_LOCKDOWN=y), which selects
  CONFIG_MODULE_SIG=y: modules are signed with a per-build key, so the
  build needs the openssl tool. rpm's strip passes are off so the
  signatures survive, and %%check verifies every module is signed.
- Require aura 1.0.0~b12 or later: with #1298's fabric power states, 1.0.0~b11
  cannot enable the MacBook Neo's encoder 0 (aura#190).
  vmlinuz stays the raw Image, and dtb-abi is unchanged (generation 1).

* Thu Nov 12 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-35
- Require aura 1.0.0~b11 or later. On the MacBook Neo this kernel's DT
  leaves the video encoder for aura to enable from the ADT (aura#167), and
  its DisplayPort audio needs the T8140 SIO tables (aura#122).

* Thu Nov 12 2026 Diljit Singh <hey@djdev.me> - 7.3.0-34
- Pin integration/aurora 2b05915f (linux#1445), 68 merges (341 commits)
  after 84d091f7:
  - MacBook Neo (T8140): suspend-to-RAM at EL2 with the DRAM-kept wake
    (#1445, which carries #1208-#1443), the ISP powered only while the
    camera streams (#1580), DisplayPort audio (#1280), UART0 (#1574) and
    the MTP transmit lock (#1010).
  - M5 Pro/Max (T6050): Neural Engine (#1595), video encoder and decoder
    (#1597, #1577), Touch ID (#1587), speakers and microphones (#1554,
    #1557), AOP sensors (#1521, #1542, #1548), the SD reader (#1570), the
    haptic actuator (#1576) and firmware-27 HDR on external displays
    (#1600).
  - M5 MacBook Air (T8142): GPU on firmware 27 (#1413), sound (#1423,
    #1533), Bluetooth (#1529), and panel, CPU and SEP fixes (#1528, #1531,
    #1535, #1536, #1537).
  - Shared: ISP IPC containment (#1560), SEP request-path log rate limits
    (#1578, #1590), the SIO AES skcipher (#1572), the PIODMA dmaengine
    (#1562), T6041 USB3 and DP audio (#1472, #1473, #1476) and the PMP's
    idle accounting without cpufreq (#1594).
- config and fedora.config are unchanged. asahi.config now sets
  CONFIG_APPLE_SOC_SLEEP=y and CONFIG_RTC_DRV_APPLE_PMU=y (was m); olddefconfig
  adds CONFIG_APPLE_PIODMA=m, CONFIG_APPLE_CLUSTER_PWRGATE=y,
  CONFIG_SND_SOC_APPLE_T8152_AOP_AUDIO=m and CONFIG_CRYPTO_DEV_APPLE_SIO_AES=m.
  vmlinuz stays the raw Image, and dtb-abi is unchanged (generation 1).

* Thu Nov 12 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-33
- Pin integration/aurora 84d091f7 (linux#1519), 21 merges (109 commits)
  after 451dc709:
  - SEP and Touch ID: password-keyed per-user key bags (#921), and
    /dev/sep-key gains CANCEL and releases sealed secrets only after a
    touch (#1506).
  - Boot chain: the boot chain record is reported in
    /sys/firmware/aurora/boot_security, with integrity lockdown when the
    firmware reports an enforced chain (#1344,
    CONFIG_APPLE_AURORA_BOOT_SECURITY=y by default).
  - Media: the AVE temporal filter (MCTF) node with its T8140 DART stream
    and lossless output straight to the capture buffer (#1513, #1516,
    #1522), and Apple lossless 4:2:0 pictures on the scaler (#1520).
  - Display: a compact DP audio endpoint query sized for the catalog
    (#1523), which stops the J616s DCP crash on a gdm restart with an
    external display.
  - M4 Pro/Max: the T6040 DWI read-only view (#1512) and the read-only
    boot NOR firmware partition (#1514).
  - M5 Pro/Max (T6050): USB4 DisplayPort tunnels, display clocks and the
    J714s external displays (#1268, #1270, #1271, #1515), with host tests
    (#1524).
  - SEP, continued: one Touch ID match releases one key operation, with
    reply-wait, SCRD and ioctl hardening (#1541); disk-encryption secrets
    sealed to a user's key bag per OS install and unlockable from the
    initrd (#1339); sep-key interface 4 with keys under a user's key bag
    and the password checked by the enclave (#1544).
  - GPU: bounded large G17 pins can release clean page cache (#1526).
  - Wi-Fi: MT7932 probes asynchronously (#1545).
  - Boot log: three per-boot info/debug floods are quieter (hwmon thermal
    zones, DCP audio, asahi IO map; #1519).
- kernel-aurora-core conflicts with aurora-fido before 0.2.0-2, which
  does not speak sep-key interfaces 3 and 4 and crash-loops here.
- config and fedora.config are unchanged; olddefconfig adds
  CONFIG_APPLE_AURORA_BOOT_SECURITY=y and leaves the new
  CONFIG_APPLE_SEP_KEY_RESEARCH off. vmlinuz stays the raw Image, and the
  DT ABI generation stays 1.

* Wed Nov 11 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-32
- Pin integration/aurora 451dc709 (linux#1507), 85 merges (645 commits)
  after 15f88e1c:
  - GPU: M5 GPU and firmware-27 display support (#1012) with its G17 and
    M5 fixes (#1503, #1504, #1508, #1229, #1177); lower host latency and
    CPU capacity hints for G13/G14 submission and syncobj waits (#1500,
    #1481); quiet teardown of a closing client (#1427); a single
    reservation lock in gpuvm exec (#1392); the M3 MacBook Air GPU runtime
    (CONFIG_DRM_ASAHI_M3_T8122, from asahi.config; #964).
  - SEP and Touch ID: the aurora-sep tool takes the distribution packages'
    changes (#1036); the SEP chardevs are published without holding their
    slot locks (#1449); the xART guard list is opened per access (#1264);
    unreadable identity state is kept (#962).
  - Media: AVE H.264 encode with B pictures on the M1 Pro and M2 6070
    firmware (#1387, #1440, #1484); media PMP performance requests from
    the boot loader (#1485); PMP performance for the M1 Pro scaler and
    ProRes (#1507).
  - ANE: H16 starts its firmware once the PMP runs and restarts a stopped
    startup at once (#1502, #1412); T8112 sets the firmware perf mode at
    power-on (#1450); an engine that a power cycle cannot restore stays
    wedged (#1446).
  - Display: the DP audio endpoint probes again when the EDID is not read
    yet (#1482); EDR switches on without a mode set (#1424); the loader's
    panel mode is adopted at takeover (#1439); the firmware-27 FORTIFY
    build fix (#1457); AFK endpoint initialisation (#1444).
  - M4 Pro/Max (T6041): J614c SD reader, keyboard backlight, front camera,
    SEP, boot NOR and NVRAM, PMP, cpuidle and GPU temperatures (#1465,
    #1464, #1463, #1461, #1458, #1459, #1453, #1447); CPU energy model and
    die zone (#1452); the J616c ISP (#1368); 40-core M4 Max GPU work and
    the 25G83 profile (#1442, #1373); the J616s AOP audio IOMMU (#1505);
    boot NOR supply (#1330).
  - M5 Pro/Max (T6050): J714s device trees (#1428-#1434), PMP (#1376), CPU
    capacities (#1399), CLPC floors (#1405), WFI idle (#1152), a root port
    the boot loader left down (#1182).
  - Power and sensors: SMC PMU rails on the J413 and T6000 (#1462, #1448,
    #1390), J413 CPU temperatures (#1371), the M2 Pro/Max CPU energy model
    (#932), charge hold with CHLS (#1474), no manufacture date on the J700
    (#1478), lid-open reports during sleep (#1160), PCIe power domains kept
    in s2idle (#1311).
  - Also: kdump crash kernels (#1200), experimental MT7932 AWDL (#1346,
    #1469; off by default), SPI HID reply checks and keyboard/trackpad
    wake (#842, #1347), T6040 ATC PHY hard recovery (#1350),
    thunderbolt-net across partner restarts (#1338), TIPD power-role swap
    settle (#1402), GL9755 SD power sequencing (#1327), Centauri sibling
    probing (#1421), J604 device tree and firmware fixes (#1329, #1389,
    #1367), and APIF removal (#1363).
- config and fedora.config are unchanged. olddefconfig resolves the one line
  asahi.config gained (CONFIG_DRM_ASAHI_M3_T8122=y).
- vmlinuz stays the raw Image, and the DT ABI generation stays 1.

* Tue Nov 10 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-31
- Install the raw Image as vmlinuz again (back out the EFI zboot image of
  7.3.0-29). On a J700 the zboot image never reaches the kernel: GRUB
  loads it and the machine stays dark until the watchdog resets it. The
  raw Image of the same kernel boots normally there.

* Tue Nov 10 2026 Diljit Singh <hey@djdev.me> - 7.3.0-30
- Pin integration/aurora 15f88e1c (linux#1365), 54 merges after b1c9943b.
  It keeps the 120 Hz fix for ProMotion panels on M1 and M2 Macs
  (linux#1307), and adds: WPA3/SAE offload that keeps the requested CCMP
  cipher and AWDL join scans on the firmware's budgets (#1058, #1336);
  the J713 powering its display domains down while blanked (#1059); a GPU
  fence that never signals no longer wedging the display (#1241); G17
  recoveries that spare bystander clients and exiting clients that finish
  their work first (#1240, #1360); the M4 Max internal display on DCP
  (#1345); Thunderbolt XDomain and NHI fixes (#1319, #1150); GPU and CPU
  temperatures on M1 Pro/Max laptops, the J700 and the J413, and M1
  Pro/Max thermal zones (#1342, #1351, #1362); t600x PMU RTC wake alarms
  (#1312); Magic Mouse multitouch across sleep (#1317); SEP state
  reporting for aurora-sep status (#1335, #583); the MSR scaler driver
  (#1315); J704, J815, J604 and J773g device trees (#1231, #1361, #1186,
  #1181, #1187); and the T6050 (M5 Pro/Max) bare-metal series.
- The build now also resolves CONFIG_VIDEO_APPLE_SCALER, CONFIG_APPLE_DBGVIEW
  and CONFIG_APPLE_REGVIEW as modules, which asahi.config requests.

* Tue Nov 10 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-29
- Install the EFI zboot image (CONFIG_EFI_ZBOOT, zstd) as vmlinuz instead
  of the raw Image: about 17 MB instead of 67 MB. GRUB reads the kernel
  through firmware block I/O, which costs about 30 ms per MB on a MacBook
  Pro M1 Pro: the boot loader stage takes 1.5 s less there. The kernel
  itself is the same; the EFI stub decompresses it.

* Mon Nov 09 2026 Diljit Singh <hey@djdev.me> - 7.3.0-28
- Pin integration/aurora b1c9943b. Fixes ProMotion internal displays that
  rendered at 60 Hz while set to 120 Hz on legacy DCP firmware (linux#1307).
- Drop 0001 and 0002. The driver now serves both speaker protection
  interfaces and boots every card on "Speaker Volume Unlock", the interface
  speakersafetyd uses (linux#1279); the MCA PCM bound is linux#1258.

* Mon Nov 09 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 7.3.0-27
- Fix speaker audio on M1 and M2 Macs: speakersafetyd could not open the
  speaker sense PCM (snd_pcm_hw_params -ENOMEM), restarted in a loop and
  never unlocked the speakers, so they stayed silent at the kernel's floor.
  Bound the MCA PCM buffer at 3 MiB again (linux 79af0bae4d0d had dropped the
  capture preallocation that used to bound it). Protection is unchanged.


* Sun Nov 08 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-26
- Restore the Asahi Speaker Volume Unlock interface for speakersafetyd and
  speakerguardd 0.1, retaining the -25 kernel and generation-1 device trees.
- Restore the matching J700 software-gain contract and legacy audio tests.
- Require the restored audio profiles for kernel-only updates.


* Sun Nov 08 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 7.3.0-25
- Track aurora-silicon/linux integration/aurora at d4d2678, the fleet32
  kernel tree. The packaged device trees for the M1 Pro, M2, M4 Pro and
  J700 then match the ones those Macs boot (integration 50d5865e and later;
  the DTS changes since then add T6050 boards only).
- Touch ID re-arm on finger lift, the macOS match policy and the password
  count reset (#1087, #1134, #1143), SEP host-store fixes (#1189, #1193),
  J700 speaker full scale (#1201), AVD dma-coherent and command parity
  (#1116, #1169), the J616s scaler (#1168), the M3 and M4 GPUs on by
  default (#1170, CONFIG_DRM_ASAHI_G15), NVMe, RTKit, dockchannel and SMC
  hwmon fixes (#1060, #1082, #1083, #1084), ADT coverage checks (#1111,
  #1172) and device trees for more M1 to M5 Macs, T6050 included.

* Sun Nov 08 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-24
- Track aurora-silicon/linux integration/aurora at 44bbfe1 for the CTXR
  follow-ups (#1079): /sys/kernel/execmem_confine/ reports the window and
  its pool, crashkernel= is skipped while a window is active, the device
  tree's window wins over a ctxr_exec_window= that doesn't match it, and an
  oops names the window when a kernel fetch outside it faults.
- Also device-tree syncs (#1029, #1030, #1034, #1086), the Stockholm NFC
  controller driver, which reads its identity and powers it off (#1042),
  a Touch ID lockout that a password re-arms (#904), the TAS2764 init
  quirks again after a resume that reset the amp (#1080), a brcmfmac
  flowring count fix (#1081), and G17 GPU submit and recovery changes
  (#1075, #1076).
- Device trees for every M1 to M4 Mac, including the J715 (#1129), the M4
  Pro and Max boards (#1140), the T8132 boards (#1142) and completeness and
  style passes (#1094, #1112, #1141, #1144); the J715 panel timing
  (#1161); M1 and M2 PMU RTC alarms (#1151); and AV1 tile checks, ANE and
  AVD fixes for T6041 and the J700 (#1088, #1091, #1100, #1137).

* Sun Nov 08 2026 Ryan Murray <ryan@aurorasilicon.org> - 7.3.0-23
- Ship the DT ABI generation and require trial-aware Stage 2 updates.
- Clean boot files for every erased install-only kernel version.

* Sun Nov 08 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 7.3.0-22
- Defer the fbcon takeover, as Fedora's own kernel does. A quiet boot no
  longer shows a text cursor between the boot loader's logo and the splash.

* Sat Nov 07 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-21
- Provide aurora-ctxr-execmem. The 4731456 kernel is built with
  CONFIG_ARM64_CTXR_EXECMEM (#985), which an aura without the monitor
  requires.

* Sat Nov 07 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-20
- Track aurora-silicon/linux integration/aurora at 4731456. Wi-Fi works
  again on Macs with a BCM4378 (M1 MacBook Air, 13-inch M1 and M2 MacBook
  Pro): its receive buffers stay readable for the chip, as they already
  were for the BCM4387 and BCM4388 (#1078). Also SoC error reporting
  (EDAC), a PCIe link retry, the SMC RTC offset rounding fix, the AOP
  motion sensor trigger, and the speaker mux.

* Fri Nov 06 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-19
- Track aurora-silicon/linux integration/aurora at 9127278. M1 Macs no
  longer need apple_sep xart_guard=0 for Touch ID (#1049), an M1/M2 dock
  keeps its USB when its display has no pipeline (#1023), and every
  internal panel publishes an identity EDID (#1016). Also M4 MacBook Air
  camera, Touch ID and 4K 120 Hz external displays, M4 Pro JPEG engines,
  MacBook Air M5 NVMe, Wi-Fi, Bluetooth and GPU bring-up, the Mac mini M6
  GPU backend, and the Neo's eUSB2 repeater and USB hub tuned like macOS.

* Fri Nov 06 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 7.3.0-18
- Require aura 1.0.0~b5 or later. This kernel takes each SN012776 amp's
  level, brownout and DC blocker settings from the DT that aura 1.0.0b5
  fills in; with an older Stage 2 its speakers stay off. The dependency
  pulls in aura on a kernel-only upgrade, and update-m1n1 writes the new
  Stage 2 in the same transaction.

* Thu Nov 05 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-17
- Track aurora-silicon/linux integration/aurora at 2661d71: a T6020
  Thunderbolt-dock display that drops HPD while its CRTC stays on is
  power-cycled, so it comes back after wake or unblank (#959), and M1/M2
  panel backlight changes fade over 250 ms on DAC firmware (#983). Also
  M4 MacBook Air audio, suspend-to-idle, USB4 and external displays,
  T6041/J616c bring-up, display processors started concurrently, critical
  thermal trips confirmed over consecutive samples, and SN012776 amp setup
  from the ADT.

* Tue Nov 03 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-16
- Track aurora-silicon/linux integration/aurora at 21f7ffc (fleet15: the
  Neo DRAM floor while ProRes encodes, H16 ANE dynamic power gating held
  off across back-to-back requests, and the Apple KVM system registers
  kept in encoding order so KVM initialises). The configuration gains
  the Apple x86 flags, x86 FP, FP preserve and AMX options from the
  shared hardware fragment.

* Tue Nov 03 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-15
- Track aurora-silicon/linux integration/aurora at 40199ed.
- Upstream head: Merge pull request #898 from aurora-silicon/integration/rosetta-features
- Add aurora-userpages: the userpages launcher from this kernel source,
  required by kernel-aurora, and user4k=on on the kernel command line, so
  per-process 4K userspace pages work out of the box. user4k=off turns
  them off.

* Tue Nov 03 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-14
- Track aurora-silicon/linux integration/aurora at f153499 (fleet14p:
  the J614s device tree with its speakers off, H16 and H17 Neural Engine
  sleep, Neo AVE mailbox wake and ProRes/JPEG performance, the J616s
  thermal switch-on fix, brcmfmac suspend and escan fixes, T6041 PMGR
  banks, T6000 GFX resume wait, the late USB4 router and the DCP compact
  service re-announce, the boot NOR flash parts of the J616s and the
  J700 GigaDevice for NVRAM writes, the J616s ANE shared-memory stall
  fix, Neo GPU recovery that keeps other clients alive, whole-word T6000
  DCS commands, ALS colour temperature and the M2 Pro/Max second-install
  keybag).

* Mon Nov 02 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-13
- Track aurora-silicon/linux aurora-wip at 0652b3b: the Type-C ports take a
  USB4 router that binds after the deferred-probe timeout, keybag creation
  may rewrite its shared xART record (Touch ID on a second Linux install),
  NVRAM writes on the J616s and J700 boot NOR parts, the J614s M4 Pro
  MacBook Pro, H16/H17 Neural Engine sleep, the ambient-light colour
  temperature as in_colortemp_input, Wi-Fi suspend and scan fixes, and PMGR,
  AVE and DCP fixes.

* Mon Nov 02 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-12
- Track aurora-silicon/linux aurora-wip at e1524e6 (fleet14l: HEVC 10-bit
  decode, ProRes and JPEG encoders, the M4 Pro PMU RTC wake alarm and the
  H17 Neural Engine bind), promoted on all four Aurora Macs.

* Mon Nov 02 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-11
- Track aurora-silicon/linux aurora-wip at 52f0a6b (fleet14h: Neo AVD
  performance request, AV1 single-stream overlap, Neo H17 ANE disabled in
  the device tree, mt7932 directed scan), promoted on all four Aurora Macs.

* Mon Nov 02 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-10
- Track aurora-silicon/linux aurora-wip at b35adc7 (fleet14g: external
  VRR, panel EDR, H16 ANE cold boot, H14 ANE program lifetime, Neo encoder
  performance request, M2 SIO bring-up and H.264 fixes), promoted on all
  four Aurora Macs.

* Sun Nov 01 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-9
- Track aurora-silicon/linux aurora-wip at f41ac3d (fleet14c, promoted on
  all four Aurora Macs). Release 8 was rebuilt from an older pin by mistake;
  this release supersedes it.

* Sun Nov 01 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-8
- Track aurora-silicon/linux aurora-wip at 0529247 (fleet14, the kernel
  the Aurora Macs run), moving from integration/aurora 5d7c3e7.

* Sat Oct 31 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-7
- Use the source-pinned shared hardware fragment on every supported Mac.
- Retain Fedora peripheral policy in the distribution base; retire local hardware copies.
- Match shared dock, memory hotplug and diagnostics policy with Arch and NixOS.

* Fri Oct 30 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-6
- Track aurora-silicon/linux integration/aurora at 5d7c3e7.
- Upstream head: Merge pull request #624 from aurora-silicon/ci/host-tests-integ

* Fri Oct 30 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-5
- Track aurora-silicon/linux integration/aurora at 695d974.
- Upstream head: Merge pull request #575 from aurora-silicon/fix/t8140-j700-no-ave

* Wed Oct 28 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-4
- Track aurora-silicon/linux integration/aurora at d266c70.
- Upstream head: drm/asahi: g17: drop the completion thread's frequency boost while the GPU is the bottleneck

* Mon Oct 26 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-3
- Track aurora-silicon/linux integration/aurora at 9cbdd07.
- Upstream head: Merge pull request #423 from aurora-silicon/perf/g17-submit-completion-20261024

* Fri Oct 23 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-2
- Track aurora-silicon/linux integration/aurora at 311471f.
- Upstream head: Merge pull request #402 from aurora-silicon/j616s/pmp-ep7-20261024

* Thu Oct 22 2026 Aurora Silicon <hey@djdev.me> - 7.3.0-1
- Move to Linux 7.3 from aurora-silicon/linux integration/aurora at 8c2774e.
- Keep the CIO reset controller built in so it exists before the USB4 routers probe.
- Add bounded acceleration-structure build execution for the Aurora Mesa.
- Carry the G17 scheduler and queue stability fixes for MacBook Neo graphics.
- Select the MT7932 country regulatory package with a world fallback.
- Carry Apple SMC, pinctrl, Type-C, DMA, Bluetooth and Wi-Fi fixes from the M4 Pro work.

* Thu Oct 22 2026 Aurora Silicon <hey@djdev.me> - 7.2.10-7
- Track integration/aurora at 70d5dce.
- Build the Apple watchdog driver in, fixing early resets on MacBook Neo first boot.
- Fix very dim internal panels at first boot on Macs with 13.x system firmware.
- Add MT7932 WPA3-SAE and OWE station offload and a world regulatory fallback.

* Tue Oct 20 2026 Aurora Silicon <hey@djdev.me> - 7.2.10-6
- Track integration/aurora with its shared Asahi hardware configuration.
- Use the upstream M4+ wait-state implementation.

* Mon Oct 19 2026 Aurora Silicon <hey@djdev.me> - 7.2.10-5
- Keep integrated audio, camera, haptics and USB4 capabilities enabled.
- Include common PCIe network, storage, audio and external GPU drivers.

* Mon Oct 19 2026 Aurora Silicon <hey@djdev.me> - 7.2.10-4
- Enable SELinux for Fedora targeted policy on every supported Mac.
- Reject requested platform capabilities silently dropped by Kconfig.

* Mon Oct 19 2026 Aurora Silicon <hey@djdev.me> - 7.2.10-3
- Include the MAX98360A codec needed to bind MacBook Neo audio.

* Mon Oct 19 2026 Aurora Silicon <hey@djdev.me> - 7.2.10-2
- Carry the merged Apple M4+ wait-state fix without requiring boot flags.

* Sun Oct 18 2026 Aurora Silicon <hey@djdev.me> - 7.2.10-1
- Initial Fedora Aurora package.
