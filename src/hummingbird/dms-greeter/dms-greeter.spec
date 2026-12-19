# dms-greeter for Hummingbird (tuna-os/tunaos-packages#1308).
#
# The DankMaterialShell greeter payload for greetd on the niri desktop,
# built from the release's dms-qml.tar.gz: the tarball carries the tree at
# its top level (Modules/, shell.qml, ...), so prep extracts with -c rather
# than expecting a versioned directory. packages/dms-greeter/package.yaml
# is the same package for every other target: version, upstream tag and
# installed files follow it, and tests/test_hummingbird_recipe_sync.py fails
# when the two disagree on the release. Bump both together.
Name:           dms-greeter
Version:        1.5.2
Release:        1%{?dist}
Summary:        DankMaterialShell greeter payload for greetd
License:        GPL-3.0-or-later
URL:            https://github.com/AvengeMedia/DankMaterialShell
Source0:        %{url}/releases/download/v%{version}/dms-qml.tar.gz
BuildArch:      noarch

Requires:       greetd
Requires:       quickshell

%description
DankMaterialShell greeter QML configuration and launcher for greetd. TunaOS
owns greetd, PAM, account, and display-manager policy separately; this
package only supplies the upstream application payload.

%prep
%autosetup -c

%install
install -Dm0755 Modules/Greetd/assets/dms-greeter %{buildroot}%{_bindir}/dms-greeter
install -d %{buildroot}%{_datadir}/quickshell/dms-greeter
cp -a ./. %{buildroot}%{_datadir}/quickshell/dms-greeter/

%files
%{_bindir}/dms-greeter
%{_datadir}/quickshell/dms-greeter

%changelog
* Fri Dec 18 2026 TunaOS Package Factory <packages@tunaos.org> - 1.5.2-1
- DankMaterialShell greeter payload for greetd on Hummingbird's niri desktop
  (tuna-os/tunaos-packages#1308)
