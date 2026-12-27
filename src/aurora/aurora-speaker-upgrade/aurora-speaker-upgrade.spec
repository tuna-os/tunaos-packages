%global commit 2be6c1831cd503a1f8ff9d3e816c35935c02aeaa
%global shortcommit %{lua:print(string.sub(rpm.expand("%{commit}"), 1, 12))}
%global snapdate 20261224

Name: aurora-speaker-upgrade
Version: 0.1
Release: 0.62.%{snapdate}git%{shortcommit}%{?dist}
Summary: Move the speakers to speakerguardd v2 with this Mac's own tuning
# The vendored installer collector (asahi_firmware) and the AEA range port
# (from macos-firmware-extract) are MIT as well.
License: MIT
URL: https://github.com/aurora-silicon/speakerguardd/tree/v2/packaging/upgrade
Source0: https://codeload.github.com/aurora-silicon/speakerguardd/tar.gz/2be6c1831cd503a1f8ff9d3e816c35935c02aeaa#/aurora-speaker-upgrade-2be6c1831cd503a1f8ff9d3e816c35935c02aeaa.tar.gz
Source1: 50-aurora-speaker-upgrade.preset
BuildArch: noarch
BuildRequires: make systemd-rpm-macros python3 python3-cryptography lzfse-libs
Requires: python3 python3-cryptography lzfse-libs util-linux alsa-utils systemd
# The switch needs speakerguardd v2, the only speaker stack.
Requires: speakerguardd-v2 >= 1.0.0~alpha.2-0.96
%{?systemd_requires}

%description
aurora-speaker-upgrade moves an existing install's speakers to speakerguardd
v2 with the Mac's own tuning. It collects the installer's tuning
bundle from Linux: from an installer bundle of this unit, the installed
macOS's System volume, Apple's restore image of that build by HTTP ranges, or
a collection made on macOS. It stores the bundle root-only, lets v2's silent
self-check prove it, and switches the kernel's speaker interface only on a
pass. A Mac whose self-check refuses keeps its speakers at the kernel's
floor: speakersafetyd and speakerguardd 0.1 are no longer shipped. The
service is enabled by preset.

%prep
%autosetup -n speakerguardd-%{commit}

%build

%check
python3 -I -m unittest discover -s packaging/upgrade/tests

%install
%make_install -C packaging/upgrade PREFIX=%{_prefix} UNITDIR=%{_unitdir} V2UNIT=speakerguardd-v2.service
install -Dm644 %{SOURCE1} %{buildroot}%{_presetdir}/50-aurora-speaker-upgrade.preset

%post
%systemd_post aurora-speaker-upgrade.service

%preun
%systemd_preun aurora-speaker-upgrade.service

%postun
%systemd_postun aurora-speaker-upgrade.service

# %%systemd_post applies the preset on the first install only, so a Mac that
# was installed before the preset shipped (0.1-0.18) and upgraded since still
# has the unit disabled and never moves to v2. Apply the preset once, on the
# upgrade from any older build. enable-only: a masked unit stays masked, and
# the boot unit still moves only a speaker whose playback rows are on record.
%triggerpostun -- aurora-speaker-upgrade < 0.1-0.27
systemctl --no-reload --preset-mode=enable-only preset aurora-speaker-upgrade.service >/dev/null 2>&1 || :

%files
%license LICENSE
%doc packaging/upgrade/README.md
%{_bindir}/aurora-speaker-upgrade
%{_prefix}/lib/aurora-speaker-upgrade/
%{_datadir}/aurora-speaker-upgrade/restore-images.json
%{_unitdir}/aurora-speaker-upgrade.service
%{_presetdir}/50-aurora-speaker-upgrade.preset

%changelog
* Thu Dec 24 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.62.20261224git2be6c1831cd5
- Prepare the speakers while the first setup screen is still open, and try
  again after 30 seconds instead of at the next start (speakerguardd#498).

* Thu Dec 24 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.61.20261224git44cb645c152a
- The speakers work in the first session after setup, without logging in
  again (speakerguardd#494).

* Wed Dec 23 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.60.20261223gitf0fb8c1485c0
- Keep the upgrade helper on the same source as speakerguardd-v2; the helper
  itself is unchanged.

* Wed Dec 23 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.59.20261223git2bf3e5ed9dc9
- Try a refused Mac again when any program that judged it changes
  (speakerguardd#481).
- An audio system that is still starting is no lasting refusal
  (speakerguardd#482).
- A missing lzfse package is no lasting refusal (speakerguardd#483).

* Wed Dec 23 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.58.20261223gitdf588214db03
- Run the silent self-check on kernels with only the v2 speaker interface when
  no record exists yet, so the first try after a fresh install completes, and
  say why a self-check cannot run (speakerguardd#466).
- Retry by itself when the network comes up, reuse tuning that is already
  stored, and stop waiting minutes for an address that does not answer
  (speakerguardd#469, #475).
- A login during the switch or a stalled live check is no lasting refusal
  (speakerguardd#471, #472).

* Wed Dec 23 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.57.20261223git476fea54b0df
- Keep the upgrade helper on the same source as speakerguardd-v2; the
  helper itself is unchanged.

* Mon Dec 21 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.56.20261221git8fda6b077471
- Let the switch to v2 pass on Macs without a sense node and on a second try,
  and report success only once v2 has the speakers (speakerguardd#463).
- Stop speakerguardd-k114.service before the switch (speakerguardd#461).
- Require the speakerguardd-v2 that has verify --before-start.

* Mon Dec 21 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.55.20261221gitbc6e92f3bdb4
- Match the v2 daemon snapshot. Restore the previous tuning when publishing a
  new one fails, and report retryable download failures from --check
  (speakerguardd#447, #449, #456).

* Sun Dec 20 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.54.20261220git6fd616d16ca2
- Match the v2 daemon snapshot (no seat user at first boot is deferred, not failed).

* Sun Dec 20 2026 DjDeveloperr <43033058+DjDeveloperr@users.noreply.github.com> - 0.1-0.53.20261220gitd08c18e319de
- Match the v2 daemon snapshot for microphone recovery and speaker wake.

* Sat Dec 19 2026 DjDeveloperr <43033058+DjDeveloperr@users.noreply.github.com> - 0.1-0.52.20261219gitea155558d597
- Use the same speakerguardd snapshot as the v2 daemon.

* Sat Dec 19 2026 DjDeveloperr <43033058+DjDeveloperr@users.noreply.github.com> - 0.1-0.51.20261219git92a20075735c
- Run the speaker upgrade after multi-user.target without pulling in network-online.target.

* Fri Dec 18 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.50.20261218gitc6a228dbda0b
- Co-pin aurora-speaker-upgrade with speakerguardd-v2 at c6a228dbda0b (#432).

* Thu Dec 17 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.49.20261217git48c06504b94b
- Co-pin aurora-speaker-upgrade with speakerguardd-v2 at 48c06504b94b (#427, #426, #429).

* Wed Dec 16 2026 DjDeveloperr <hey@djdev.me> - 0.1-0.48.20261216git2285f4a4ed1c
- Co-pin aurora-speaker-upgrade with speakerguardd-v2 at 2285f4a4ed1c (#424).

* Wed Dec 16 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.47.20261216git9d5f572d732c
- Co-pin aurora-speaker-upgrade with speakerguardd-v2 at 9d5f572d732c.

* Wed Dec 16 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.46.20261216git4975d8e19b48
- Co-pin aurora-speaker-upgrade with speakerguardd-v2 at 4975d8e19b48.

* Tue Dec 15 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.45.20261215git5d2c141a63d4
- Co-pin aurora-speaker-upgrade with speakerguardd-v2 at 5d2c141a63d4 (#405, #403).

* Tue Dec 15 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.44.20261215gitb7015fea25c3
- Co-pin aurora-speaker-upgrade with speakerguardd-v2 at b7015fea25c3 (#404).

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.43.20261213gite64f21f
- Track aurora-silicon/speakerguardd main at e64f21f41e55 (#361, #383, #393).

* Sun Dec 13 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.42.20261213gitc7c47c818ec2
- Refresh aurora-speaker-upgrade pin to aurora-silicon/speakerguardd c7c47c818e.

* Fri Dec 11 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.41.20261211gitb9a33b4ca07f
- Co-pin to speakerguardd main b9a33b4c alongside speakerguardd-v2: #374 (the first boot's upgrade without network), #384 (the microphone's lid watch follows the card after it comes back), #382 (speakers at the login screen, handed to the login and back; a speaker sink with no saved volume starts at 40 percent), #385 (a move during provisioning keeps the right user).

* Wed Dec 09 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.39.20261209gite86879fb4090
- Co-pin to speakerguardd main e86879fb alongside speakerguardd-v2: #376, #377 (the K114s AID49 speakers switch to v2 on the boot migration: playback rows on record), #375, CI-only #378.

* Tue Dec 08 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.38.20261208gitb89f38e0f756
- Co-pin to speakerguardd main b89f38e0 alongside speakerguardd-v2: #362 (ungated mic provisioning unit), #366 (pre-seat PipeWire refresh), #364 (aurora naming), #367 (standard Apple<chassis>Mic card discovery and hidden lpai PCM), #368 (per-channel polarity in voicing), #369 (pre-seat ALSA EACCES tolerance), #373 (close speaker card control on card removal).

* Mon Dec 07 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.37.20261207gitc147e6f6b276
- Co-pin to speakerguardd main c147e6f6 alongside speakerguardd-v2: #356 (one "<Mac> Speakers" sink, with 7.1.4 spatial audio behind it when the bound blob compiles), #342, #357, #354, #359, #204.

* Sun Dec 06 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.36.20261206git30876bef408c
- Co-pin to speakerguardd main 30876bef alongside speakerguardd-v2: #353 (the built-in microphone follows the lid's Internal Mic Jack: a closed lid takes it out of the input list), #301, #347, #350, #348, #345, #340, #338, #337, #336, #330, #332, #333, #331.

* Thu Dec 03 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.35.20261203git5144ca722ba0
- Co-pin to speakerguardd main 5144ca72 alongside speakerguardd-v2 (#269, #326-#329).

* Wed Dec 02 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.34.20261202gitc0b70bf32ae4
- Co-pin to speakerguardd main c0b70bf3: #325 (speaker protection graph on a dedicated PipeWire RT data loop), #324 (tuning manifest digests in refusal_key()), CI-only #319.

* Tue Dec 01 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.33.20261201gitaecce8f6f3e1
- Co-pin to speakerguardd main aecce8f6: #317 (runtime vendorfw lookup), #320/#321/#322 (derive lsm2 fills on Linux from the pinned IPSW and drop live macOS readback).

* Tue Dec 01 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.32.20261201gitb6ed8eccab66
- Co-pin to speakerguardd main b6ed8ecc: #313 (leave upgrade scratch directory to the lock holder), #309 (J813 AID42 playback rows).

* Mon Nov 30 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.31.20261130git51a0d09f4b5b
- Co-pin to speakerguardd main 51a0d09f: #292 (six-lane LSID static release for K114/K116; speakers without playback rows stay held), #306 (band-0 gain lead law), #219 (K114c sense on the v2 path), #279, #300, #302, #303, #304, #305.

* Sat Nov 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.30.20261128gite0672aca6aa3
- Co-pin to speakerguardd main e0672aca: #294 (no fallback to the older speaker daemons), #299 (a boot run waits for the speaker card and the restore image), #295 (migration after the Stage 2 commit), #297, #283, #290, #285, #286, #275.

* Sat Nov 28 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.29.20261127git89b6e40e6dab
- speakerguardd v2 is the only speaker stack: require it, and say that a
  Mac whose self-check refuses keeps its speakers at the kernel's floor
  (speakersafetyd and speakerguardd 0.1 are no longer shipped).

* Fri Nov 27 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.28.20261127git89b6e40e6dab
- Rebuilt from speakerguardd main 89b6e40e. speakerguardd#270: the gate
  data carries the AID12 (J473, Mac mini M2) playback row, so the boot
  unit moves Mac mini M2 installs to v2.

* Thu Nov 26 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.27.20261126git7a1f538ca794
- Rebuilt from speakerguardd main 7a1f538c (speakerguardd#265, #266, #268):
  speakerguardd-v2's gate data now carries the J713 (AID37) and J615 (AID21)
  playback rows, so the boot unit moves those installs to v2.
- Apply the preset once on the upgrade from an older build: installs made
  before 0.1-0.18 kept the unit disabled through every upgrade since, so
  their speakers never moved to v2 at boot. A masked unit stays masked.

* Wed Nov 25 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.26.20261125git4136af409161
- Refresh to speakerguardd 4136af40 (aligned with speakerguardd-v2).

* Tue Nov 24 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.25.20261124gitb3aaa4a7c75f
- Rebuilt from speakerguardd main b3aaa4a7 (speakerguardd#250, #251): a
  restore image range cut short is retried and then treated as "not now",
  never as a refusal.

* Tue Nov 24 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.24.20261124git1008c7a4f210
- Rebuilt from speakerguardd main 1008c7a4 (speakerguardd#248): the tuning
  comes only from Apple's restore image of the pinned macOS release (27.2),
  never from an installed macOS; only per-unit values (ADT calibration,
  speaker ID, unit) come from the Mac. No network at boot is a retry, not
  a refusal. apfs_ro decodes decmpfs type 9 files correctly.

* Tue Nov 24 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.23.20261124git8966bdd4f11d
- Rebuilt from speakerguardd main 8966bdd4 (speakerguardd#246): the tool
  collects and keeps the BuzzKill quadrature matrix (vendored installer
  collector at aurora-installer e1ddef7f); an installer bundle without it,
  for a tuning with a BuzzKill unit, is used only when this Mac's own
  macOS gives no bundle.

* Tue Nov 24 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.22.20261124git80b02063f3d8
- Rebuilt from speakerguardd main 80b02063 with speakerguardd-v2
  (speakerguardd#239 to #244). speakerguardd#240: the boot unit judges the
  playback record strictly and per unit.

* Mon Nov 23 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.21.20261123git9b7285c420a7
- Rebuilt from speakerguardd main 9b7285c4 with speakerguardd-v2
  (speakerguardd#200, #228, #229, #231, #232, #234, #236, #238).
- speakerguardd#238: the boot unit moves a speaker to v2 only when
  protected playback rows (a loud step and a thermal ramp) are on record
  for it in speakerguardd-v2's gate data; otherwise it leaves the speakers
  as they are, collects nothing and records no refusal. `run` by hand is
  unchanged, `status` shows boot_migration, and a new row retries a Mac
  the boot unit refused.

* Sat Nov 21 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.20.20261121git29263b5cfa8d
- Rebuilt from speakerguardd main 29263b5c with speakerguardd-v2: the
  self-check it relies on refuses V/I sense that a bit-clock misframe
  corrupts (speakerguardd#225), and a pass is bound to the speaker card's
  device-tree node and the sound modules' build IDs, so a changed audio
  stack runs the switch test again (#226). No change to the tool itself.

* Fri Nov 20 2026 Diljit Singh <hey@djdev.me> - 0.1-0.19.20261120gitf573f6054011
- Rebuilt from speakerguardd main f573f605: a collection that carries the
  installer collector's buzzkill_quadrature record, which speakerguardd v2
  does not read yet, is stored without it instead of being refused
  (speakerguardd#213); reverting to a v2-only kernel restarts the
  supervisor when its own wants link starts it (#215); the
  speakerguardd-v2.service drop-in is gone, as the supervisor unit applies
  the kernel interface itself (#205).

* Fri Nov 20 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.18.20261120gitdafc508877e3
- Enable aurora-speaker-upgrade.service by preset: at the next boot each
  Mac moves its speakers to speakerguardd v2 when its own tuning passes the
  silent self-check; a refused Mac keeps speakersafetyd and is not retried
  until the kernel, speakerguardd or the tool changes.
- Rebuilt from speakerguardd 1.0.0-alpha.2 (main dafc5088).

* Tue Nov 17 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.16.20261117gitbbd9ed30ac43
- Release candidate 9 (speakerguardd#144): switch without the preview
  confirmation; --i-understand-preview is still accepted and has no effect.
- speakerguardd#186: directories this tool creates are 0755 whatever its
  umask, so /etc/speakerguardd stays readable for the seat user.

* Fri Nov 13 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.15.20261113git04169c447065
- Rebuilt from speakerguardd 04169c44 (no change to this tool).

* Fri Nov 13 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.14.20261113git26b88eac71bf
- speakerguardd#159: when the boot chain gives no speaker ID for an AID
  that selects its tuning by speaker ID, go on to the macOS collection
  (route 3), which records the ID, instead of stopping.

* Thu Nov 12 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.13.20261112git836a0efa19fc
- Rebuilt from speakerguardd#167 (no change to this tool).

* Thu Nov 12 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.12.20261112git26db27188637
- Follow speakerguardd-v2 to 26db2718 (speakerguardd#165, #166): the
  parity attestations match the current voicing law again, and verify
  gates every tuning at volume sliders 0.7, 0.46 and 0.25.

* Thu Nov 12 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.11.20261112gitdda9784b09bc
- speakerguardd#163: the seat user's PipeWire, WirePlumber and
  pipewire-pulse stop before the speaker interface switches and start
  again after it, on a switch and on a rollback. A unit still stopping
  15 s after SIGTERM is killed, so a busy WirePlumber no longer runs the
  session restart past its time limit. Also the installer collector from
  aurora-installer de37d8eb (speakerguardd#157).

* Wed Nov 11 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.10.20261111gitea73fdf0eebc
- Release candidate 8.8 (speakerguardd#153-#156 on top of RC8.7): the
  speakers' volume is kept across graph restarts and a first start begins
  at 30 % instead of 100 %; the first start after the switch test no
  longer waits 60 s; lsm2 applies MaxTemperatureAttenuation as macOS does.
  v2 stays a preview and opt-in.

* Wed Nov 11 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.9.20261111git24451b6f817d
- Release candidate 8.7 (speakerguardd#149): with nothing playing the
  speaker path powers down (amps and sense unlinked, both PCMs closed, the
  grant given back), as macOS does: about 1 W less at idle on a MacBook Air
  M2, 0.4 W on a MacBook Pro M1 Pro. The stream that wakes the speakers
  loses nothing: its first frames are held until the amps play, then
  played in order. The self-check's graph step accounts for the sink
  starting again with each first stream. v2 stays a preview and opt-in.

* Tue Nov 10 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.8.20261110gitd69f0115edc1
- Release candidate 8.6, a bug-fix release (speakerguardd#151, #152,
  #148): after a system sleep the supervisor waits for the engine to beat
  steadily before granting, and the first grant rides out the sink's
  reopen, so the speakers no longer go silent until a restart after a
  resume (M1 Pro); the supervisor's hang watch tells a frozen process
  from a hung loop and no longer restarts it after a freeze with the
  clocks running; 'run' checks that v2 really holds the speakers before
  saying there is nothing to do. Also #108, #109 (finding the MCA and the
  speaker card) and #150 (no CPU frequency floor for the pollers). v2
  stays a preview and opt-in.

* Tue Nov 10 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.7.20261110gitf3ceaa2d768a
- Release candidate 8.5, a bug-fix release (speakerguardd#145, #146):
  --check on a Mac that speakerguardd v2 already protects no longer takes
  the speakers from it (it left them at the kernel floor until a reboot),
  and a same-boot --revert lets the session open the speaker before it
  starts the legacy daemon (speakersafetyd could fail to open the sense
  PCM and restart). v2 stays a preview and opt-in.

* Mon Nov 09 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.6.20261109gitff88f9f98070
- Release candidate 8.4 (speakerguardd#143): the supervisor's own hang
  watch no longer counts a system sleep, so a sleep entered without the
  sleep unit (a direct write to /sys/power/state) cannot get it killed at
  the thaw; systemd's watchdog stays as a 10 minute last resort. Also the
  voicing parity updates merged since 8.3.

* Mon Nov 09 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.5.20261109gita561b6fbcf59
- Release candidate 8.3 (speakerguardd#142): before any switch,
  aurora-speaker-upgrade says that speakerguardd v2 is a preview, asks for
  confirmation in a terminal, and needs --i-understand-preview when it runs
  without one (otherwise exit 2, nothing changed).

* Mon Nov 09 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.4.20261109git65064d88a201
- Release candidate 8.2 (speakerguardd#134): a switch in the running boot
  grants at once (the upgrade's umask no longer makes v2's /run graph state
  unreadable to the seat user, which left the speakers silent until a
  reboot); the MacBook Neo's speaker PCM wakes on period interrupts (#133);
  voicing parity #129/#135.

* Mon Nov 09 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.3.20261109git416b1f513b9d
- Release candidate 8.1 (speakerguardd#131): the legacy units' gate runs
  privileged (speakersafetyd is a DynamicUser and could not read the upgrade's
  root-only setting, so a switched Mac started speakersafetyd, which held the
  sense PCM v2 needs: no speakers until reboot); a switched Mac gets the older
  daemons only on a stable refusal; --revert starts only the sense PCM's own
  unit; --check works on dual-interface kernels before the first switch.

* Mon Nov 09 2026 Ryan Murray <81541646+RyanTheTide@users.noreply.github.com> - 0.1-0.2.20261109gitf4bb2fdb4406
- speakerguardd v2 release candidate 8: the dual-interface kernel's lease
  (hardware record before verify; --revert hands the session back to the
  distribution's speaker graph), and the boot unit records a refusal instead
  of retrying it at every boot (exit 1 is an outcome). Still ships disabled.

* Mon Nov 09 2026 Ryan Murray <ryan@aurorasilicon.org> - 0.1-0.1
- First preview: routes 0-3, root-only store, v2 self-check gate,
  interface switch, --revert. Ships disabled.
