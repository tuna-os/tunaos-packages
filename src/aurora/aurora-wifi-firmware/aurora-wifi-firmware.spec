%global commit 8d200571a43064aa2e970727745671205d654729
%global shortcommit %{lua:print(string.sub(rpm.expand("%{commit}"), 1, 12))}
%global snapdate 20261221

Name: aurora-wifi-firmware
Version: 0.3
Release: 12.%{snapdate}git%{shortcommit}%{?dist}
Summary: Keep the Wi-Fi and Bluetooth firmware on the stub firmware's restore image
License: MIT
URL: https://github.com/aurora-silicon/aurora-installer/tree/main/tools/wifi-firmware
Source0: https://codeload.github.com/aurora-silicon/aurora-installer/tar.gz/8d200571a43064aa2e970727745671205d654729#/aurora-wifi-firmware-8d200571a43064aa2e970727745671205d654729.tar.gz
Source1: 80-aurora-wifi-firmware.preset
BuildArch: noarch
BuildRequires: make systemd-rpm-macros python3
Requires: python3 python3-cryptography lzfse-libs util-linux systemd
%{?systemd_requires}

%description
Radio firmware is per-model, per-version data, so it comes from one source:
Apple's restore image (IPSW) of the macOS version this Mac's stub firmware
runs, for its board, read by HTTP ranges and authenticated (AEA) or checked
against its BuildManifest. aurora-wifi-firmware converts that image's Wi-Fi
and Bluetooth firmware with the installer's converters and, when it differs
from the ESP's, puts it on the ESP for the next boot with a backup. The boot
after a change checks that the drivers came up with it and puts the previous
files back if not. A boot with nothing changed needs no network. Apple's
firmware stays on the Mac; this package carries none.

%prep
%autosetup -n aurora-installer-%{commit}

%build

%check
python3 -I -m unittest discover -s tests -p 'test_wifi_firmware_*.py'

%install
%make_install -C tools/wifi-firmware PREFIX=%{_prefix} UNITDIR=%{_unitdir} PYTHON=%{python3}
# The refresh tool uses the same ESP staging directory.
sed -i 's|^exec |exec %{_bindir}/flock -x /run/lock/aurora-firmware.lock |' \
    %{buildroot}%{_bindir}/aurora-wifi-firmware
install -Dm644 %{SOURCE1} %{buildroot}%{_presetdir}/80-aurora-wifi-firmware.preset

%post
%systemd_post aurora-wifi-firmware.service

%preun
%systemd_preun aurora-wifi-firmware.service

%postun
%systemd_postun aurora-wifi-firmware.service

%files
%license LICENSE
%doc tools/wifi-firmware/README.md
%{_bindir}/aurora-wifi-firmware
%{_prefix}/lib/aurora-wifi-firmware/
%{_unitdir}/aurora-wifi-firmware.service
%{_presetdir}/80-aurora-wifi-firmware.preset

%changelog
* Mon Dec 21 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.3-12.20261221git8d200571a430
- Leave update-aura's temporary ESP mount to its owner.

* Sat Dec 19 2026 DjDeveloperr <43033058+DjDeveloperr@users.noreply.github.com> - 0.3-11.20261219git0f75fbea9d03
- Wait for the network only for restore image reads and pending association checks.

* Fri Dec 18 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.3-10.20261218gitde421065cb69
- Ignore AppleDouble and Finder metadata when converting firmware.

* Tue Dec 15 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.3-9.20261215gitd0b3b71d2f1f
- Refresh aurora-wifi-firmware pin to aurora-silicon/aurora-installer d0b3b71d2f (faster AEA/IPSW firmware extraction).

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.3-8.20261213gitfe437af
- Track aurora-silicon/aurora-installer main at fe437af44aa2 (#404).

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.3-7
- Refresh aurora-wifi-firmware pin to aurora-silicon/aurora-installer adfb62f3f7.

* Sat Dec 05 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.3-6.20261205git28e555818bb2
- Track aurora-installer main at 28e55581: read vendorfw manifests with
  per-file SOURCE records (written by newer installers) and ignore macOS
  AppleDouble files on the ESP.

* Tue Dec 01 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.3-5.20261201git8b33067731a5
- Track aurora-installer main at 8b330677.

* Mon Nov 30 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.3-4.20261130git7c4e4d287501
- Move to aurora-installer 7c4e4d287501 (aurora-installer#248: secure boot
  vendorfw pin rebinding and interrupted-rebind recovery).

* Sat Nov 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.3-3.20261128gitb2383137c7f6
- Refresh to aurora-installer b2383137: add the Apple N1 Wi-Fi and Bluetooth
  firmware (apple/centauri/<board>-ftab.bin) from the stub's restore image on
  Macs whose device tree has an N1 (aurora-installer#266).

* Wed Nov 25 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.3-2.20261125git4085a62eadbb
- Refresh to aurora-installer 4085a62e.

* Tue Nov 24 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.3-1.20261124git873ce2e1f48c
- Radio firmware comes only from Apple's restore image of the stub
  firmware's macOS version for this board (aurora-installer#226), never
  from an installed macOS. A boot with nothing changed needs no network;
  the unit runs after network-online.target. Needs python3-cryptography.

* Tue Nov 24 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.2-2
- Serialize the radio and firmware refresh tools.

* Fri Nov 13 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.2-1.20261113gitafdd3215189c
- Bluetooth (Broadcom) and the MacBook Neo's MT7932 Wi-Fi and Bluetooth firmware follow the installed macOS too (aurora-installer#134).

* Fri Nov 13 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-1.20261113git79a75495b160
- First package: aurora-installer tools/wifi-firmware (aurora-installer#131).
