# gui-apps/xwayland-satellite from GURU

`gui-apps/xwayland-satellite` is not in `::gentoo`. GURU is admitted only for
`gui-wm/niri`, so this recipe carries a pinned copy of its GURU ebuild in the
`tunaos` overlay ([#1714](https://github.com/tuna-os/tunaos-packages/issues/1714)).
No image enables GURU, and the factory never reads the live overlay.

- Origin: https://github.com/gentoo/guru, `gui-apps/xwayland-satellite`
- Commit: `c57c34cbb23645f40d9a927d674c1c22b0f645d3`
- Copied: `xwayland-satellite-0.8.3-r1.ebuild` (here `xwayland-satellite.ebuild`).
  The directory has no `files/`.
- License: GPL-2, as its header says

## Changes to the ebuild

- `KEYWORDS="~amd64"` to `"amd64"`: the factory stage3 is stable amd64.
- `IUSE`: `systemd` is on by default. guppy is a systemd image, and the
  `debian` and `trixie` targets build with the `systemd` cargo feature too.
  `fontconfig` stays off, as upstream's default.
- The release tarball is saved as `${P}-v${PV}.tar.gz`, the factory's DISTDIR
  name for a recipe's primary source.

## Sources

The release tarball is the recipe's `source`. The crate tarball
(`${P}-crates.tar.xz`, from `gentoo-crate-dist`) is a gentoo-only entry in
`../package.yaml`, pinned by sha256. Both match the size, BLAKE2B and SHA512 in
the GURU `Manifest`.

## Updating

The factory renders this file at the recipe's version and release. For a new
version, copy the ebuild again from a newly checked GURU commit, and update the
gentoo source in `../package.yaml` and the record above.
