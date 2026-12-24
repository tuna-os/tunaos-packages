%global commit b1584eef19460f94f270f11e1302ca99cadba7e8
Name: alsa-ucm-conf-aurora
Version: 10
Release: 16%{?dist}
Summary: Aurora ALSA use-case profiles
License: BSD-3-Clause
URL: https://github.com/aurora-silicon/alsa-ucm-conf-asahi
Source0: https://codeload.github.com/aurora-silicon/alsa-ucm-conf-asahi/tar.gz/b1584eef19460f94f270f11e1302ca99cadba7e8#/alsa-ucm-conf-aurora-b1584eef19460f94f270f11e1302ca99cadba7e8.tar.gz
BuildArch: noarch
Provides: alsa-ucm-asahi
Conflicts: alsa-ucm-asahi
Requires: alsa-ucm

%description
Aurora ALSA use-case profiles. Built from the recorded Aurora source revision.

%prep
%autosetup -p1 -n alsa-ucm-conf-asahi-%{commit}

%build

%check
grep -q "cset \"name='Speaker Playback Mux' 'Secondary'\"" ucm2/conf.d/macaudio/cs42l84/HiFi-jack.conf
grep -qF 'Comment "External Headphones"' ucm2/conf.d/macaudio/cs42l83/Headphones.conf
grep -qF 'Comment "External Headphones"' ucm2/conf.d/macaudio/cs42l84/Headphones.conf
grep -qF 'Comment "External Headphones"' ucm2/conf.d/macaudio/cs42l84/HiFi-jack.conf
test -s ucm2/conf.d/aop_audio/aop_audio.conf
test -s ucm2/conf.d/aop_audio/mic/HiFi.conf

%install
mkdir -p %{buildroot}%{_datadir}/alsa
cp -a ucm2 %{buildroot}%{_datadir}/alsa/

%files
%license LICENSE.asahi
%{_datadir}/alsa/ucm2/*

%changelog
* Wed Dec 23 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-16
- Load the sound profile while speakerguardd protects a stream: headphones
  plugged in or picked during playback work, and WirePlumber no longer crashes
  (alsa-ucm-conf-asahi#54).

* Tue Dec 15 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-15
- Refresh alsa-ucm-conf-aurora pin to aurora-silicon/alsa-ucm-conf-asahi f2be3f4cff (dynamic jack/DCP PCM discovery and J813/K116/J873/J775 profiles).

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-14
- Track aurora-silicon/alsa-ucm-conf-asahi main at aae9ee77ad71 (#34).

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-13
- Refresh alsa-ucm-conf-aurora pin to aurora-silicon/alsa-ucm-conf-asahi aab219ccc3.

* Wed Dec 09 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-12
- Move to alsa-ucm-conf-asahi a2bf6c5a: macOS-style External Headphones jack
  label (#39), J704/J715 microphone profiles (#40, #23), upstream cs42l84
  HiFi-jack speaker mux parking (#43, dropping backport Patch0), and the
  standard built-in microphone card profile without the low-power PCM (#45).

* Mon Dec 07 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-11
- Backport alsa-ucm-conf-asahi#43 (34522588): cs42l84/HiFi-jack.conf parks the
  speaker mux on Secondary when the card has one, so a macaudio card without
  a board file (K114) no longer plays headphone audio on its unprotected
  speakers.

* Thu Dec 03 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-10
- Move to alsa-ucm-conf-asahi efcf20d5 (alsa-ucm-conf-asahi#38: macOS-style
  External Microphone jack and desktop Speakers labels).

* Mon Nov 30 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-9
- Move to alsa-ucm-conf-asahi caa52d5f (alsa-ucm-conf-asahi#35: discover the
  internal microphone jack on the card).

* Sat Nov 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-8
- Refresh to alsa-ucm-conf-asahi 4d1cf44b (J716 UCM and generic headphone-jack fallback).

* Wed Nov 25 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-7
- Refresh to alsa-ucm-conf-asahi d480f68a (display-port naming, J604/J614/J713/J714/J815/J575 profiles).

* Sun Nov 08 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-6
- Move to alsa-ucm-conf-asahi 099f2b9: no laptop Speaker device while
  speakerguardd v2 owns the speakers (alsa-ucm-conf-asahi#13).

* Sun Nov 08 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-5
- Move to alsa-ucm-conf-asahi a3bffe5: the J614s headphone jack card
  (aurora-silicon/alsa-ucm-conf-asahi#11).

* Thu Nov 05 2026 Michal S. <michal_stopyra@icloud.com> - 10-4
- Include the J614 HPAI microphone mapping (alsa-ucm-conf-asahi#9)
- and the earlier merged DCP DisplayPort/HDMI audio definitions.

* Thu Oct 29 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-3
- Move to alsa-ucm-conf-asahi a270b2e: the 3-channel AOP microphone follows
  the lid's "Internal Mic Jack" (aurora-silicon/alsa-ucm-conf-asahi#8), so
  the M1 Pro and M2 hide the internal microphones while the lid is closed.
  Also brings the J616s high-quality microphone card (#7).

* Sat Oct 24 2026 Ryan Murray <ryan@aurorasilicon.org> - 10-2
- Move to alsa-ucm-conf-asahi 777d704: the J616s speaker and headphone jack
  cards (aurora-silicon/alsa-ucm-conf-asahi#5) and the J700 internal
  microphone following its jack (#4).

* Sun Oct 18 2026 Aurora Silicon <hey@djdev.me> - 1
- Initial Fedora Aurora package.
