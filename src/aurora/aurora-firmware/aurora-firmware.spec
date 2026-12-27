Name: aurora-firmware
Version: 44
Release: 11%{?dist}
Summary: Aurora device firmware and peripheral ordering
License: MIT
URL: https://github.com/aurora-silicon/fedora-aurora
BuildArch: noarch

Requires: aurora-vendor-firmware >= 20261207 bash kmod coreutils grep cpio findutils
BuildRequires: systemd-rpm-macros
%{?systemd_requires}

Source100: 90-aurora-peripherals.preset
Source101: admit-peripherals.sh
Source102: aurora-firmware-order.conf
Source104: aurora-peripheral-firmware.sh
Source105: aurora-peripherals.service
Source106: module-setup.sh
Source107: verify-vendor-firmware.sh

%description
Aurora device firmware and peripheral ordering.

%prep

%build

%install
install -Dm644 %{_sourcedir}/aurora-firmware-order.conf %{buildroot}%{_modprobedir}/aurora-firmware-order.conf
install -Dm755 %{_sourcedir}/aurora-peripheral-firmware.sh %{buildroot}/usr/libexec/aurora/peripheral-firmware
install -Dm755 %{_sourcedir}/module-setup.sh %{buildroot}/usr/lib/dracut/modules.d/98aurora-peripherals/module-setup.sh
install -Dm755 %{_sourcedir}/admit-peripherals.sh %{buildroot}/usr/lib/dracut/modules.d/98aurora-peripherals/admit-peripherals.sh
install -Dm755 %{_sourcedir}/verify-vendor-firmware.sh %{buildroot}/usr/lib/dracut/modules.d/98aurora-peripherals/verify-vendor-firmware.sh
install -Dm644 %{_sourcedir}/aurora-peripherals.service %{buildroot}%{_unitdir}/aurora-peripherals.service
install -Dm644 %{_sourcedir}/90-aurora-peripherals.preset %{buildroot}/usr/lib/systemd/system-preset/90-aurora-peripherals.preset

%post
%systemd_post aurora-peripherals.service
%preun
%systemd_preun aurora-peripherals.service
%postun
%systemd_postun_with_restart aurora-peripherals.service

%files
%{_modprobedir}/aurora-firmware-order.conf
/usr/libexec/aurora/
/usr/lib/dracut/modules.d/98aurora-peripherals/
%{_unitdir}/aurora-peripherals.service
/usr/lib/systemd/system-preset/90-aurora-peripherals.preset

%changelog
* Mon Dec 21 2026 Ryan Murray <ryan@aurorasilicon.org> - 44-11
- Load the AOP driver after root firmware extraction even when the Neo's light
  sensor calibration is missing: its speakers, headphone jack and microphone
  need it.

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 44-10
- Accept MT7932 27.2 (26B123) Bluetooth B1 firmware and stable unversioned
  bt-{b0,b1}.bin / bt-ptb.ptx aliases in peripheral admission.

* Mon Dec 07 2026 Ryan Murray <ryan@aurorasilicon.org> - 44-9
- Depend on the renamed aurora-firmware dracut module from
  aurora-vendor-firmware >= 20261207.

* Sun Dec 06 2026 Ryan Murray <ryan@aurorasilicon.org> - 44-8
- The vendor firmware hook takes /chosen/aurora,efi-system-partition as
  well as asahi,efi-system-partition (LEGACY-ASAHI(2027-02-28)).

* Sat Dec 05 2026 Ryan Murray <ryan@aurorasilicon.org> - 44-7
- Select the AOP calibration, MT7932 radio and trackpad firmware checks by
  device-tree properties instead of the J700 board compatible.
- Check the trackpad firmware that the multi-touch node names in
  firmware-name; skip the check when the node names none.

* Thu Nov 26 2026 DjDeveloperr <hey@djdev.me> - 44-6
- On a signed boot, unpack only the vendor firmware archive whose digest
  the UKI command line names (aurora.vendorfw=); refuse any other.
- Mount the ESP with the functions the initramfs carries
  (/usr/share/aurora-vendor-firmware), not the rootfs-only asahi-scripts link.

* Tue Nov 24 2026 Ryan Murray <ryan@aurorasilicon.org> - 44-5
- Require the Aurora vendor firmware loader.

* Thu Oct 22 2026 Aurora Silicon <hey@djdev.me> - 44-4
- Load the dockchannel keyboard and trackpad driver after firmware admission.

* Sun Oct 18 2026 Aurora Silicon <hey@djdev.me> - 44-3
- Apply systemd service presets and lifecycle hooks for peripheral firmware admission.

* Sun Oct 18 2026 Aurora Silicon <hey@djdev.me> - 1
- Initial Fedora Aurora package.
