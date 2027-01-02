# gui-apps/quickshell from GURU

`gui-apps/quickshell` is not in `::gentoo`. GURU is admitted only for
`gui-wm/niri`, so this recipe carries a pinned copy of its GURU ebuild in the
`tunaos` overlay ([#1714](https://github.com/tuna-os/tunaos-packages/issues/1714)).
No image enables GURU, and the factory never reads the live overlay.

- Origin: https://github.com/gentoo/guru, `gui-apps/quickshell`
- Commit: `15ba8bebd564c35c87e037cdc95053027a68a9f9`
- Copied: `quickshell-0.3.2.ebuild` (here `quickshell.ebuild`) and
  `files/quickshell-0.3.0-strict-aliasing.patch`. `files/` is unchanged.
- License: GPL-2, as its header says

## Changes to the ebuild

- `KEYWORDS="~amd64 ~arm64"` to `"amd64"`: the factory stage3 is stable amd64,
  and the gentoo target builds no aarch64.
- `IUSE`: `crash-handler` is off by default (`+crash-handler` upstream). It
  pulls `dev-cpp/cpptrace[unwind]`, which `::gentoo` keywords `~amd64` only,
  and that needs `dev-libs/libdwarf`, also `~amd64`. A stable stage3 cannot
  resolve either, and the factory sets no `package.accept_keywords`. Quickshell
  builds and runs without it. Turn it on where the testing keywords are
  accepted.
- The release tarball is saved as `${P}-v${PV}.tar.gz`, the factory's
  DISTDIR name for a recipe's primary source.
- `-DDISTRIBUTOR` reads `tunaOS` instead of `GURU`, since this build is not
  GURU's.
- `dev-qt/*:6=` becomes `:6` in `RDEPEND`. The `=` slot operator made Portage
  rebuild the installed `kde-frameworks` (for example `kwindowsystem`) that the
  stage3 binhost carries, whose ebuilds the tree no longer has, so the
  `--onlydeps` step failed. The build does not need the rebuild trigger.

## Dependencies in ::gentoo

Every other dependency has a stable amd64 ebuild in `::gentoo`, including
`dev-cpp/cli11` (2.7.2), `dev-qt/qtbase`, `qtsvg`, `qtdeclarative`, `qtwayland`,
`qtshadertools`, `dev-util/spirv-tools`, `dev-util/vulkan-headers`,
`dev-util/wayland-scanner` and `dev-libs/wayland-protocols`. Nothing else is
vendored, so `cpptrace-devel` and `cli11-devel` get no gentoo target.

## Sources

The release tarball is the recipe's `source`, and the only distfile. Its size
and SHA512 match the GURU `Manifest`.

## Updating

The factory renders this file at the recipe's version and release. For a new
version, copy the ebuild again from a newly checked GURU commit, and update
the recipe and the record above.
