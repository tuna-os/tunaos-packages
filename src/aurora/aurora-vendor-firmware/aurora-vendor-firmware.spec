%global dracutdir %{_prefix}/lib/dracut

Name: aurora-vendor-firmware
Version: 20261207
Release: 3%{?dist}
Summary: Load the target Mac's firmware from its EFI system partition
License: MIT
URL: https://github.com/aurora-silicon/fedora-aurora
BuildArch: noarch
BuildRequires: systemd-rpm-macros
Requires: dracut cpio systemd-udev
# Replace Fedora's matching dracut hook and directory-owner package together.
Provides: dracut-asahi = %{version}-%{release}
# Retained Aurora updaters require the old package name. Fedora's stock F44 and
# F45 updaters require the exact scripts build, including during distro-sync.
Provides: asahi-scripts = %{version}-%{release}
Provides: asahi-scripts = 20250713-7.fc44
Provides: asahi-scripts = 20250713-8.fc45
Obsoletes: asahi-scripts < 20250714
Obsoletes: dracut-asahi < 20250714
Obsoletes: linux-firmware-vendor < 20250714

Source100: LICENSE
Source101: functions.sh
Source102: 10-aurora-vendor-firmware.conf
Source103: 65-autosuspend-override-aurora-sdhci.hwdb
Source104: 91kernel-modules-aurora-module-setup.sh
Source105: 99aurora-firmware-module-setup.sh
Source106: load-aurora-firmware.sh
Source107: install-aurora-firmware.sh
Source108: 99asahi-firmware-compat-module-setup.sh

%description
Load the firmware supplied by the installer for this Mac into the initramfs
and hand it off to the running system. The RPM contains loader scripts only.

%prep
cp -p %{SOURCE100} LICENSE

%build

%install
install -Dm644 %{SOURCE101} %{buildroot}%{_datadir}/aurora-vendor-firmware/functions.sh
install -d %{buildroot}%{_datadir}/asahi-scripts
ln -s ../aurora-vendor-firmware/functions.sh %{buildroot}%{_datadir}/asahi-scripts/functions.sh
install -Dm644 %{SOURCE102} %{buildroot}%{dracutdir}/dracut.conf.d/10-aurora-vendor-firmware.conf
install -Dm755 %{SOURCE104} %{buildroot}%{dracutdir}/modules.d/91kernel-modules-aurora/module-setup.sh
install -Dm755 %{SOURCE105} %{buildroot}%{dracutdir}/modules.d/99aurora-firmware/module-setup.sh
install -Dm755 %{SOURCE106} %{buildroot}%{dracutdir}/modules.d/99aurora-firmware/load-aurora-firmware.sh
install -Dm755 %{SOURCE107} %{buildroot}%{dracutdir}/modules.d/99aurora-firmware/install-aurora-firmware.sh
# LEGACY-ASAHI(2027-02-28): stub module so owner dracut.conf files naming
# asahi-firmware pull in aurora-firmware.
install -Dm755 %{SOURCE108} %{buildroot}%{dracutdir}/modules.d/99asahi-firmware/module-setup.sh
install -Dm644 %{SOURCE103} %{buildroot}%{_udevhwdbdir}/65-autosuspend-override-aurora-sdhci.hwdb
install -d %{buildroot}%{_prefix}/lib/firmware/vendor

%files
%license LICENSE
%{_datadir}/aurora-vendor-firmware/
%{_datadir}/asahi-scripts/
%{dracutdir}/dracut.conf.d/10-aurora-vendor-firmware.conf
%{dracutdir}/modules.d/91kernel-modules-aurora/
%{dracutdir}/modules.d/99aurora-firmware/
%{dracutdir}/modules.d/99asahi-firmware/
%{_udevhwdbdir}/65-autosuspend-override-aurora-sdhci.hwdb
%dir %{_prefix}/lib/firmware/vendor

%changelog
* Sun Dec 20 2026 DjDeveloperr <43033058+DjDeveloperr@users.noreply.github.com> - 20261207-3
- Skip the firmware copy when mounting the handoff tmpfs fails.

* Tue Dec 15 2026 DjDeveloperr <hey@djdev.me> - 20261207-2
- Tighten early NVMe readiness poll in initrd from 100 ms to 20 ms.

* Mon Dec 07 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261207-1
- Vendor the initramfs firmware loader directly with Aurora dracut module names
  (91kernel-modules-aurora, 99aurora-firmware) and Aurora boot messages,
  keeping a 99asahi-firmware dependency stub for owner dracut configs.
- Read /chosen/aurora,efi-system-partition first (with validated fallback to
  asahi,efi-system-partition) in functions.sh and the dracut firmware hooks.

* Tue Nov 24 2026 Ryan Murray <ryan@aurorasilicon.org> - 20250713-3
- Satisfy the exact script dependency of pinned Fedora 44 and 45 boot updaters.

* Tue Nov 24 2026 Ryan Murray <ryan@aurorasilicon.org> - 20250713-2
- Replace the old helper RPM and keep its source path for pinned updaters.

* Mon Nov 23 2026 Ryan Murray <ryan@aurorasilicon.org> - 20250713-1
- Package the firmware handoff separately from redistributable firmware.
