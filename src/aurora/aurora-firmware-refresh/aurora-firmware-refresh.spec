%global commit 8d200571a43064aa2e970727745671205d654729
%global refreshdir %{_prefix}/lib/aurora-firmware-refresh

Name: aurora-firmware-refresh
Version: 20261221
Release: 1%{?dist}
Summary: Refresh the firmware supplied by the Aurora installer
License: MIT
URL: https://github.com/aurora-silicon/fedora-aurora
Source0: https://codeload.github.com/aurora-silicon/aurora-installer/tar.gz/8d200571a43064aa2e970727745671205d654729#/aurora-firmware-refresh-8d200571a43064aa2e970727745671205d654729.tar.gz
Source1: refresh.py
Source2: test_refresh.py
BuildArch: noarch
BuildRequires: python3
Requires: python3 python3-cryptography lzfse-libs util-linux
Requires: aurora-wifi-firmware >= 0.3
Provides: asahi-fwupdate = %{version}-%{release}
Obsoletes: asahi-fwupdate < %{version}
Provides: python3-asahi_firmware = 0.9.2
Obsoletes: python3-asahi_firmware < 0.9.3

%description
Use the Aurora installer's converter to add missing vendor firmware from
this Mac's existing firmware archive. Keep the files already in use,
including radio firmware and speaker tuning. Installing the RPM never
rewrites the ESP. The package contains tools and no firmware.
On the aurora-secboot secure path it changes nothing while a vendor
firmware pin is in place, as the installer's archive it adds files from
cannot be checked; removing the pin is the owner's explicit acceptance.

%prep
%setup -q -n aurora-installer-%{commit}

%build

%install
install -Dm644 %{SOURCE1} %{buildroot}%{refreshdir}/refresh.py
for file in asahi_firmware/*.py asahi_firmware/restore-images.json tools/wifi-firmware/aurora_wifi_firmware.py; do
    install -Dm644 "$file" "%{buildroot}%{refreshdir}/${file#tools/wifi-firmware/}"
done
install -d %{buildroot}%{_bindir}
cat > %{buildroot}%{_bindir}/aurora-firmware-refresh <<'SCRIPT'
#!/bin/sh
exec %{python3} -I -B %{refreshdir}/refresh.py "$@"
SCRIPT
chmod 0755 %{buildroot}%{_bindir}/aurora-firmware-refresh

%check
PYTHONPATH=%{buildroot}%{refreshdir} %{python3} -B %{SOURCE2}

%files
%license LICENSE
%{_bindir}/aurora-firmware-refresh
%{refreshdir}/

%changelog
* Mon Dec 21 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261221-1
- Leave update-aura's temporary ESP mount to its owner.

* Sat Dec 19 2026 DjDeveloperr <43033058+DjDeveloperr@users.noreply.github.com> - 20261219-1
- Use the same installer firmware helpers as aurora-wifi-firmware.

* Fri Dec 18 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261218-1
- Ignore AppleDouble and Finder metadata when converting firmware.

* Tue Dec 15 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261215-1
- Refresh aurora-firmware-refresh pin to aurora-silicon/aurora-installer d0b3b71d2f (faster AEA/IPSW firmware extraction).

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261213-2
- Track aurora-silicon/aurora-installer main at fe437af44aa2 (#404).

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261213-1
- Refresh aurora-firmware-refresh pin to aurora-silicon/aurora-installer adfb62f3f7.

* Tue Dec 08 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261205-2
- Read aurora/all_firmware.tar.gz on the ESP ahead of legacy
  asahi/all_firmware.tar.gz and name the actual archive path in secure-boot
  refusal messages.

* Sat Dec 05 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261205-1
- Track aurora-installer main at 28e55581: ProRes initialization rows for
  the M4 (T8132) from the Mac's own kernelcache (aurora-installer#320), so a
  refresh adds apple/prores-t8132-init.bin on existing M4 installs
  (aurora-installer#349); the Wi-Fi tool reads vendorfw manifests with
  per-file SOURCE records and ignores macOS AppleDouble files on the ESP.

* Tue Dec 01 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261201-1
- Track aurora-installer main at 8b330677.

* Mon Nov 30 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261130-1
- Move to aurora-installer 7c4e4d287501 (aurora-installer#248: secure boot
  vendorfw pin rebinding and interrupted-rebind recovery).

* Sun Nov 29 2026 DjDeveloperr <hey@djdev.me> - 20261128-2
- On the aurora-secboot secure path, with a vendor firmware pin in place,
  refuse and change nothing: what a refresh adds comes from the ESP, which
  nothing can check, and the pin follows only verified files. The owner
  removes the pin to accept the ESP's content; the refresh then rebuilds
  the UKIs, which pin the new archive.

* Sat Nov 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261128-1
- Refresh to aurora-installer b2383137 (N1 support in the shared Wi-Fi
  firmware tool, aurora-installer#266).

* Wed Nov 25 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261125-1
- Refresh to aurora-installer 4085a62e.

* Tue Nov 24 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 20261124-2
- Rebuilt from aurora-installer 873ce2e1: apfs_ro moved into asahi_firmware with
  the restore image reader (aurora-installer#226).

* Tue Nov 24 2026 Ryan Murray <ryan@aurorasilicon.org> - 20261124-1
- Replace the Fedora firmware extractor and its RPM transaction trigger.
