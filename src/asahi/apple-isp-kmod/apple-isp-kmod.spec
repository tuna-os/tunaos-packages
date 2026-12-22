# apple-isp.ko (FaceTime camera) for the CentOS Hyperscale kernel-16k on EL10
# aarch64 Asahi images (tunaos-packages#1117).
#
# That kernel carries the driver source and sets CONFIG_VIDEO_APPLE_ISP=m, but
# CONFIG_V4L_PLATFORM_DRIVERS is off, so Kconfig drops the module. The media core
# modules it needs all ship except videobuf2-dma-sg, which nothing else selects.
# This builds those two modules out of tree against the published
# kernel-16k-devel. When Hyperscale ships them, drop this package.
#
# The modules work with one kernel build only. To follow a new kernel-16k,
# change every value in this block together.
%global kernel_version 6.16.4
%global kernel_release 0.hs100.hs+asahi.el10
%global kernel_uname_r %{kernel_version}-%{kernel_release}.aarch64+16k
# c10s-hs+asahi commit that built kernel_release. Its patch-6.16-redhat.patch is
# byte-identical to the one in kernel-6.16.4-0.hs100.hs+asahi.el10.src.rpm.
%global distgit_commit 7ec743fce3ec5138853a7962492020cf47771560
%global patch_sha256 ee9b24a5d9dbeced1af9f22ead001acb50b527f70983576070fd740904063cfc
# v6.16.4 in linux-stable. The Hyperscale patch does not touch this file.
%global stable_commit be15dab9a451155bdf3f5278608fe8dc67e07cc1
%global dma_sg_sha256 f2533be2b64e06440355d098e29617db434209d6ea59b9504a1999296416f0b6

%global isp_dir drivers/media/platform/apple/isp
%global kernel_src /usr/src/kernels/%{kernel_uname_r}
%global module_dir /lib/modules/%{kernel_uname_r}/extra/apple-isp

# The modules are stripped and compressed in %%install, as the kernel's own are.
%global debug_package %{nil}

Name:           apple-isp-kmod
Version:        %{kernel_version}
Release:        1%{?dist}
Summary:        Apple Silicon camera (ISP) kernel module for the Hyperscale kernel-16k
License:        GPL-2.0-only
URL:            https://gitlab.com/CentOS/Hyperscale/rpms/kernel
Source0:        https://gitlab.com/CentOS/Hyperscale/rpms/kernel/-/raw/%{distgit_commit}/patch-6.16-redhat.patch
Source1:        https://raw.githubusercontent.com/gregkh/linux/%{stable_commit}/drivers/media/common/videobuf2/videobuf2-dma-sg.c

ExclusiveArch:  aarch64

BuildRequires:  kernel-16k-devel = %{kernel_version}-%{kernel_release}
BuildRequires:  gcc
BuildRequires:  git-core
BuildRequires:  kmod
BuildRequires:  make
BuildRequires:  xz
# The prebuilt scripts/gendwarfksyms in kernel-16k-devel links libdw, which
# kernel-16k-devel does not require.
BuildRequires:  elfutils-libs

# Exact, because a module loads only on the kernel it was built for. Conditional,
# because the clean-install verify runs on a stock CentOS image that cannot see
# the Hyperscale repo (same reason as update-m1n1-hook): with any kernel-16k
# installed, this build of it has to be installed too.
Requires:       (kernel-16k-modules-core = %{kernel_version}-%{kernel_release} if kernel-16k-core)
Requires(posttrans): kmod
Requires(postun): kmod

%description
Out-of-tree build of the apple-isp V4L2 driver and of videobuf2-dma-sg, which it
needs, for kernel-16k %{kernel_version}-%{kernel_release}. The CentOS Hyperscale
kernel ships neither. The modules are not signed.

%prep
echo "%{patch_sha256}  %{SOURCE0}" | sha256sum -c -
echo "%{dma_sg_sha256}  %{SOURCE1}" | sha256sum -c -
%setup -q -c -T
git apply --include='%{isp_dir}/*' %{SOURCE0}
cp -p %{SOURCE1} .
cat > Kbuild <<'EOF'
obj-m += videobuf2-dma-sg.o
obj-m += %{isp_dir}/
EOF

%build
# KBUILD_MODPOST_WARN stays unset: an unresolved symbol must fail the build.
%make_build -C %{kernel_src} M="$PWD" CONFIG_VIDEO_APPLE_ISP=m modules

%install
install -d %{buildroot}%{module_dir}
for module in videobuf2-dma-sg.ko %{isp_dir}/apple-isp.ko; do
    dest=%{buildroot}%{module_dir}/${module##*/}
    install -m0644 "$module" "$dest"
    strip --strip-debug "$dest"
    # The options the kernel's in-tree xz decompressor accepts.
    xz --check=crc32 --lzma2=dict=1MiB "$dest"
done

%check
for name in videobuf2-dma-sg apple-isp; do
    module=%{buildroot}%{module_dir}/$name.ko.xz
    test -s "$module"
    test "$(modinfo -F vermagic "$module" | cut -d' ' -f1)" = "%{kernel_uname_r}"
done
modinfo -F depends %{buildroot}%{module_dir}/apple-isp.ko.xz | grep -qw videobuf2-dma-sg
modinfo -F alias %{buildroot}%{module_dir}/apple-isp.ko.xz | grep -q 'apple,t8103-isp'

%posttrans
if [ -e /lib/modules/%{kernel_uname_r}/modules.builtin ]; then
    /sbin/depmod -a %{kernel_uname_r} || :
fi

%postun
if [ -e /lib/modules/%{kernel_uname_r}/modules.builtin ]; then
    /sbin/depmod -a %{kernel_uname_r} || :
fi

%files
%dir /lib/modules/%{kernel_uname_r}/extra
%{module_dir}/

%changelog
* Tue Dec 22 2026 TunaOS packagers <packagers@tunaos.org> - 6.16.4-1
- Build apple-isp and videobuf2-dma-sg against Hyperscale kernel-16k (tunaos-packages#1117)
