%global commit 7539339d63775dad4ef89108244961bd386d8e6d
Name: aurora-audio
Version: 4.1
Release: 37%{?dist}
Summary: Aurora Apple Silicon audio profiles
License: MIT
URL: https://github.com/aurora-silicon/asahi-audio
Source0: https://codeload.github.com/aurora-silicon/asahi-audio/tar.gz/7539339d63775dad4ef89108244961bd386d8e6d#/aurora-audio-7539339d63775dad4ef89108244961bd386d8e6d.tar.gz
Source1: module-setup.sh
Source3: 99-aurora-speaker-irq.conf
Source4: aurora-speaker-stack
Source5: aurora-speaker-stack.8
Source6: README.md.src
Source7: gen-legacy-speakers.py
Source8: 0002-legacy-speakers-restore-plan-a-boards.patch
Source9: 65-pulse-hide-hidden-nodes.conf
# speakerguardd v2 drives every Mac's speakers from the Mac's own tuning:
# aurora-audio installs no speaker graph, speaker FIR or raw speaker volume
# lock. The opt-in aurora-audio-legacy-speakers carries them, cut from the
# same tree, for a user who selects speakersafetyd.
Patch0: 0001-install-no-speaker-graphs.patch
BuildArch: noarch
BuildRequires: make python3
# Fedora Asahi installs carry asahi-audio, which ships the same files.
Provides: asahi-audio = %{version}-%{release}
Obsoletes: asahi-audio < %{version}-%{release}
Conflicts: asahi-audio
Requires: alsa-ucm-conf-aurora alsa-utils pipewire pipewire-module-filter-chain-lv2 wireplumber >= 0.5.16 bankstown lv2-triforce lsp-plugins-lv2 python3
Requires(posttrans): python3
# speakerguardd v2 is the speaker protection: every install has this package,
# so it brings v2 and retires the Asahi stack (speakersafetyd, its Aurora
# profiles and speakerguardd 0.1) on the upgrade. The speakersafetyd
# Obsoletes match only the builds this repository shipped (2.0.1-1.fc*.aurora1
# and < 2.0.1-1, profiles < 1-2), not stock Fedora's 2.0.1-1.fc*, so a
# speakersafetyd a user installs via aurora-speaker-stack select speakersafetyd
# installs cleanly under DNF5 and is not removed again by the next upgrade.
Requires: speakerguardd-v2 >= 1.0.0~alpha.2-0.63 aurora-speaker-upgrade
Obsoletes: speakersafetyd = 2.0.1-1.fc44.aurora1
Obsoletes: speakersafetyd = 2.0.1-1.fc45.aurora1
Obsoletes: speakersafetyd < 2.0.1-1
Obsoletes: speakersafetyd-aurora-profiles < 1-2
Obsoletes: speakerguardd < 0.2
Conflicts: speakerguardd < 0.2
Obsoletes: speakerguardd-v2 < 1.0.0~alpha.1-0.33
Obsoletes: speakerguardd-v2-selinux < 1.0.0~alpha.1-0.33
Conflicts: speakerguardd-v2 < 1.0.0~alpha.1-0.33

%description
Aurora Apple Silicon audio profiles: the microphone DSP graphs, the headphone
jack and built-in card rules for WirePlumber, and the speaker PCM's period
interrupts. Built from the recorded Aurora source revision. The speakers are
speakerguardd v2's, which this package requires.

%package legacy-speakers
Summary: Asahi speaker DSP for the speakersafetyd user opt-out (inert unless selected)
# Opt-in: nothing requires it. Only `aurora-speaker-stack select
# speakersafetyd` installs it and links its WirePlumber fragment in;
# `select sgv2` and the upgrade migration unlink it.
Requires: %{name} = %{version}-%{release}
Requires: bankstown lsp-plugins-lv2 wireplumber >= 0.5.16

%description legacy-speakers
The Asahi speaker graphs, their FIRs and the raw speaker volume lock, cut
from the same asahi-audio tree as aurora-audio, for a user who chooses
speakersafetyd over speakerguardd v2 with aurora-speaker-stack. Its
WirePlumber fragment is installed outside wireplumber.conf.d and does
nothing until aurora-speaker-stack links it in.

%prep
%setup -q -n asahi-audio-%{commit}
# The legacy speaker DSP is cut from an unpatched copy with the four Plan A
# board rules restored; aurora-audio itself installs no speaker graph.
rm -rf ../legacy-%{commit}
cp -a . ../legacy-%{commit}
patch -p1 -d ../legacy-%{commit} < %{SOURCE8}
%autopatch -p1

%build
rm -rf legacy-full legacy-speakers
make -C ../legacy-%{commit} install DESTDIR="$PWD/legacy-full" PREFIX=/usr
python3 -I %{SOURCE7} %{SOURCE4} legacy-full legacy-speakers

%check
make install DESTDIR="$PWD/check-root" PREFIX=/usr
wp=check-root/usr/share/wireplumber/wireplumber.conf.d/99-asahi.conf
# No speaker graph, speaker FIR or speaker rule of the Asahi stack (ignore comments).
test -z "$(find check-root/usr/share/asahi-audio \( -name 'graph*.json' -o -name '*.wav' \) -print)"
if grep -Ev '^[[:space:]]*#' "$wp" | grep -Eq 'graph[^"/]*\.json|RawSpeakers|asahi-lock-volume'; then
    echo '99-asahi.conf still creates or locks a speaker path' >&2; exit 1
fi
test ! -e check-root/usr/share/wireplumber/scripts/device/asahi-lock-volume.lua
test ! -e check-root/usr/share/wireplumber/scripts/device/asahi-keep-profile.lua
test -s check-root/usr/share/wireplumber/scripts/device/asahi-jack-switch.lua
grep -q 'session.dont-restore-off-profile = true' "$wp"
grep -q 'event:get_properties () \["node.name"\]' check-root/usr/share/wireplumber/scripts/device/asahi-jack-switch.lua
# Every filter the rules create is installed: the microphone graphs.
for f in $(grep -o '/usr/share/asahi-audio/[^"]*' "$wp"); do
    test -s "check-root$f"
done
grep -qF 'node.description = "External Headphones"' "$wp"
grep -qF 'Apple[JK][0-9][0-9][0-9][a-z]?Mic,0' "$wp"
test -s check-root/usr/share/wireplumber/scripts/device/asahi-headphone-law.lua
test -s check-root/usr/share/wireplumber/scripts/lib/asahi-headphone-utils.lua
test -s check-root/usr/share/wireplumber/scripts/default-nodes/aurora-network-sinks.lua
test -s check-root/usr/share/wireplumber/scripts/default-nodes/aurora-raw-speakers.lua
test -s check-root/usr/share/wireplumber/scripts/node/aurora-speaker-default.lua
grep -qF 'device.routes.default-sink-volume = 0.125' "$wp"
test -s check-root/usr/share/asahi-audio/j714/headphones.json
for board in j293 j313 j314 j316 j413 j415 j604 j614 j616 j700 j704 j714; do
    test -s "check-root/usr/share/asahi-audio/$board/mic.json"
done
python3 -I %{SOURCE4} --help >/dev/null
# The legacy package shares no file with aurora-audio and puts nothing in
# wireplumber.conf.d: it is inert until aurora-speaker-stack links it in.
shared=$(comm -12 <(cd check-root && find . -type f | sort) <(cd legacy-speakers && find . -type f | sort))
if [ -n "$shared" ]; then echo "files in both packages: $shared" >&2; exit 1; fi
test -z "$(find legacy-speakers -path '*/wireplumber.conf.d/*' -print)"
test -s legacy-speakers/usr/share/aurora-audio/legacy-speakers/90-aurora-legacy-speakers.conf
rm -rf check-root

%install
make install DESTDIR=%{buildroot} PREFIX=%{_prefix}
install -Dm755 %{SOURCE1} %{buildroot}%{_prefix}/lib/dracut/modules.d/90aurora-audio/module-setup.sh
install -Dm644 %{SOURCE3} %{buildroot}%{_datadir}/wireplumber/wireplumber.conf.d/99-aurora-speaker-irq.conf
install -Dm644 %{SOURCE9} %{buildroot}%{_datadir}/wireplumber/wireplumber.conf.d/65-pulse-hide-hidden-nodes.conf
install -Dm755 %{SOURCE4} %{buildroot}%{_bindir}/aurora-speaker-stack
install -Dm644 %{SOURCE5} %{buildroot}%{_mandir}/man8/aurora-speaker-stack.8
cp -p %{SOURCE6} README.aurora-audio.md
cp -a legacy-speakers/. %{buildroot}/

%posttrans
%{_bindir}/aurora-speaker-stack migrate --on-upgrade || :

%files
%license LICENSE
%doc README.aurora-audio.md
%{_bindir}/aurora-speaker-stack
%{_mandir}/man8/aurora-speaker-stack.8*
%{_datadir}/asahi-audio/
%{_datadir}/wireplumber/
%{_datadir}/pipewire/
%{_prefix}/lib/dracut/modules.d/90aurora-audio/
%exclude %{_datadir}/asahi-audio/*/graph*.json
%exclude %{_datadir}/asahi-audio/*/*.wav
%exclude %{_datadir}/wireplumber/scripts/device/asahi-lock-volume.lua

%files legacy-speakers
%license LICENSE
%{_datadir}/asahi-audio/*/graph*.json
%{_datadir}/asahi-audio/*/*.wav
%{_datadir}/wireplumber/scripts/device/asahi-lock-volume.lua
%{_datadir}/aurora-audio/

%changelog
* Wed Dec 23 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-37
- Move to asahi-audio 7539339d: a stored speaker volume of 0 stays silent after
  an audio restart instead of coming back at half volume (asahi-audio#77), and
  the headphone jack guard waits for WirePlumber's event source instead of
  failing at an early start (asahi-audio#74).

* Tue Dec 22 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-36
- Move to asahi-audio d7bc2c23: the headphone jack switch waits for WirePlumber's
  event source instead of stopping, so headphones plugged in at login are used
  (asahi-audio#73, fixes #76).

* Mon Dec 21 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-35
- Move to asahi-audio c60c367c: the raw speaker PCM is never the default sink
  or a stream's fallback target before speakerguardd v2 owns the speakers
  (asahi-audio#72).

* Sat Dec 19 2026 DjDeveloperr <43033058+DjDeveloperr@users.noreply.github.com> - 4.1-34
- Keep the running speaker stack active when staging a switch with --no-switch.

* Fri Dec 18 2026 Isaac Duarte <isaac.duarte@live.com> - 4.1-33
- Ship 65-pulse-hide-hidden-nodes.conf in wireplumber.conf.d to hide
  node.hidden=true PipeWire nodes from unrestricted pipewire-pulse clients,
  avoiding 30s winepulse.drv timeouts on suspended virtual filter sinks while
  preserving sandboxed (Flatpak/Portal/Snap) and native PipeWire client access.

* Fri Dec 18 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-32
- Extend 99-aurora-speaker-irq.conf to disable timer scheduling on wired
  headphone playback PCM 0 (MCA Macs, J616, J813, J873; mirrors debian-aurora#204).

* Fri Dec 18 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-31
- Refresh aurora-audio pin to aurora-silicon/asahi-audio e3cd2ed8b5 (asahi-audio#71: override libpipewire-module-rt via module.rt.args instead of duplicate context.modules entry, fixing asahi-audio#70).

* Tue Dec 15 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-30
- Refresh aurora-audio pin to aurora-silicon/asahi-audio 37328c6c58 (asahi-audio#69 K-series and iMac WirePlumber rules) and rebase 0001-install-no-speaker-graphs.patch (0 fuzz).

* Tue Dec 15 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-29
- Move to asahi-audio cc604465: start built-in speakers and sinks audible at
  50 % (default-sink-volume = 0.125) via aurora-speaker-default.lua while
  preserving deliberate mute at positive volume (asahi-audio#68).

* Mon Dec 14 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-28
- Move to asahi-audio 832d5a3f: plugging headphones into a Mac's built-in
  jack always gives sound. A mute or a zero volume stored for the jack is
  not applied when something is plugged in, and the jack starts at 50 %
  instead of 40 % (asahi-audio#65, #66). The Mac's own sound cards are named
  after the Mac (asahi-audio#59).

* Fri Dec 11 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-26
- Move to asahi-audio d5b3dcdb: S/PDIF outputs stay below the built-in
  speakers, so a dock no longer takes the default output before one is
  chosen (asahi-audio#64).

* Thu Dec 10 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-25
- Move to asahi-audio ceff5a28: keep ALSA S/PDIF capture nodes at priority
  1500, below the built-in microphone filters (2005) and headset microphones,
  so a dock's unconnected S/PDIF input no longer becomes the default input
  (asahi-audio#63, speakerguardd#381).

* Wed Dec 09 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-24
- Move to asahi-audio 868401f4: macOS-style External Headphones jack naming
  (#54), J704/J715 microphone graphs (#55, #35), upstream jack re-plug and
  off-profile fixes (#57, dropping backport Patch1), letter-suffixed J-code
  matching (#61), J714 headphone volume curve without board codenames (#49),
  network sink default handling (#46), and built-in microphone standard card
  and low-power microphone disable rules (#62).
- Refresh 0001-install-no-speaker-graphs.patch and
  0002-legacy-speakers-restore-plan-a-boards.patch against 868401f4 (0 fuzz).

* Mon Dec 07 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-23
- Backport asahi-audio#57 (d99f45c): asahi-jack-switch.lua's node-removed hook
  no longer fails on every unplug, so the headphone jack becomes the default
  output (and a headset the default input) on every plug, not only the first
  one after login; WirePlumber no longer restores a stored "off" profile on
  the Mac cards, which kept the jack dead on plug.

* Thu Dec 03 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-22
- Add the opt-in aurora-audio-legacy-speakers subpackage: the Asahi speaker
  graphs, FIRs and raw speaker volume lock (cut from the same asahi-audio
  tree with the J316/J413/J616/J700 rules restored, checked per speaker PCM),
  with a WirePlumber fragment outside wireplumber.conf.d. aurora-speaker-stack
  installs it with speakersafetyd and links the fragment only while
  speakersafetyd is selected.

* Thu Dec 03 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-21
- Ship aurora-speaker-stack (CLI, man page, README) for the optional one-command
  speakersafetyd user opt-out (aurora-speaker-stack select speakersafetyd|sgv2,
  status, and interlock-apply for the per-bind kernel interlock), and run
  aurora-speaker-stack migrate --on-upgrade in %%posttrans to mask legacy units
  unless the user explicitly opted out.
- aurora-speaker-stack refuses speakersafetyd unless this Mac's complete
  speaker DSP chain (graph rule, graph, FIRs, RawSpeakers node rule, loaded
  volume lock) is installed, at select time and before each boot's interlock.

* Thu Dec 03 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-20
- Move to asahi-audio a7e71f78 (asahi-audio#52: macOS-style device names,
  Headphones / External Microphone jack rules, HDMI/DisplayPort card labels,
  generalized lpai disable and AOP mic card hide).
- Refresh 0001-install-no-speaker-graphs.patch against a7e71f78 (0 fuzz).

* Mon Nov 30 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-19
- Move to asahi-audio ca824f8d: let the built-in card go off when nothing of
  it is available (asahi-audio#36), lower the J415 microphone final boost by
  9 dB (#37), switch to the headphone jack on plug across every Mac via
  asahi-jack-switch.lua (#44), and attach the J714 microphone graph to the
  t8152-aop-audio HPAI card (#45).
- Refresh 0001-install-no-speaker-graphs.patch against ca824f8d (0 fuzz).

* Sat Nov 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-18
- speakerguardd v2 is the speaker stack of every install: require it and
  aurora-speaker-upgrade, and obsolete the speakersafetyd 2.0.1-1 and
  speakersafetyd-aurora-profiles 1-1 builds, speakerguardd 0.1 and
  asahi-audio, so an upgrade removes them. A speakersafetyd installed
  later on purpose is not obsoleted.
- Drop the patch that restored the Asahi speaker graphs, and install no
  speaker graph, speaker FIR or raw speaker volume lock for any Mac. A Mac
  that v2 does not qualify keeps its speakers at the kernel's floor.
- The microphone graphs, the headphone jack and built-in card rules, the
  speaker PCM's period interrupts and the dracut module stay.
- Drop aurora-audio-v2-cleanup: v2 is always installed now, so it never ran.

* Wed Nov 25 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-17
- Refresh to asahi-audio a8c68c27 (J604/J714 mics, J713/J714 audio rules); rebase legacy speaker graph patch.

* Mon Nov 09 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 4.1-16
- Retire only the speakerguardd v2 previews up to release candidate 7
  (1.0.0~alpha.1-0.32 and older), so release candidate 8 can be installed by
  hand beside aurora-audio. Nothing installs it by default.

* Mon Nov 09 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-15
- The J616 (MacBook Pro 16-inch M4 Pro/Max) speaker PCM also wakes on
  period interrupts: its AOP speaker service raises one per period, and a
  chrony slew re-prepared the timer-scheduled sink 7 times (0 with this).

* Mon Nov 09 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-14
- Built-in speakers on the MCA transport (M1, M2, M3 families) run on the
  speaker PCM's period interrupts (api.alsa.disable-tsched): a chrony clock
  slew no longer re-prepares the timer-scheduled sink every ~0.6 s (audible
  dropouts at every boot). AOP speaker Macs are unchanged.

* Mon Nov 09 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-13
- Remove the per-user PipeWire and WirePlumber links the speakerguardd v2
  preview left in ~/.config (they point into /run/speakerguardd-graph,
  which nothing creates without v2, so PipeWire logged an error at every
  login). Only links into that directory go, and only while v2 is not
  installed; /etc/speakerguardd and /var/lib/speakerguardd stay.

* Sun Nov 08 2026 Aurora Silicon <hey@djdev.me> - 4.1-12
- Restore the shipped Asahi speaker DSP graphs and retire the v2 preview
  packages. Kernel 7.3.0-26 restores the legacy protection interface.
- Verify every restored speaker graph and the J700 FIR during the build.


* Sun Nov 08 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-11
- Move to asahi-audio c967141: the microphone cards are hidden from
  clients (no dead "Microphone" port beside the mic graph), and the
  built-in card stays on HiFi with nothing in the jack (asahi-audio#24).

* Sat Nov 07 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-10
- Move to asahi-audio a321ae9: no speaker graph for j316, j413, j616 and
  j700, whose speakers speakerguardd v2 now voices from the Mac's own
  Apple tuning (asahi-audio#22); also the true-peak limiter on every other
  board's speaker outputs (#17), the j293 rear-woofer ratio (#18) and the
  sweep distortion tool (#19).

* Fri Nov 06 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-9
- Require speakerguardd-v2 beside speakersafetyd and speakerguardd 0.1. Its
  fleet gate starts exactly one stack per boot; on a kernel without the v2
  interface (every fleet kernel today) that is the older daemons, as before.

* Thu Nov 05 2026 Michal S. <michal_stopyra@icloud.com> - 4.1-8
- Include the J614 microphone DSP graph and WirePlumber rule (asahi-audio#16).

* Fri Oct 30 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-7
- Move to asahi-audio d957fab: the built-in headphone sink of every Mac
  keeps the volume and mute the user set on it across boots, also with
  nothing plugged in (aurora-silicon/asahi-audio#15).
- Require WirePlumber 0.5.16 or later. Older versions lose the stored mute
  of the speaker filter sink at every boot.

* Wed Oct 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-6
- Carry snd-seq in the initramfs. appledrm brings snd-pcm there, and
  Fedora's dist-alsa.conf loads snd-seq with it, which failed at every boot.

* Wed Oct 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-5
- Move to asahi-audio f513878: the J616 and J700 microphone graphs boost
  to match the M1 and M2 graphs (aurora-silicon/asahi-audio#12), and every
  microphone graph presents its processed channel as MONO, so stereo
  clients hear it in both ears (#13).

* Sat Oct 24 2026 Ryan Murray <ryan@aurorasilicon.org> - 4.1-4
- Move to asahi-audio 78803e1: the J616s speaker graph and headphone jack
  priorities (aurora-silicon/asahi-audio#8), and the J700 speaker graph's
  +3 dB make-up gain with a brick-wall limiter (#7).
- Provide and conflict with asahi-audio, so a Fedora Asahi install can move
  to this package.

* Mon Oct 19 2026 Aurora Silicon <hey@djdev.me> - 4.1-3
- Require PipeWire LV2 support to load the speaker DSP profiles.

* Sun Oct 18 2026 Aurora Silicon <hey@djdev.me> - 1
- Initial Fedora Aurora package.
