# gui-wm/niri from GURU

`gui-wm/niri` is not in `::gentoo`. Its GURU ebuild is admitted for this one
package ([#1697](https://github.com/tuna-os/tunaos-packages/issues/1697),
confirmed in tuna-os/tunaos#5417). The admission covers no other GURU package,
and no image enables GURU.

- Origin: https://github.com/gentoo/guru, `gui-wm/niri`
- Commit: `34f5a76451f7cf535ac19e98835dc2a896b7c0e0`
- Copied: `niri-26.04.ebuild` (here `niri.ebuild`) and all of `files/`
- License: GPL-2, as its header says

## Changes to the ebuild

`files/` is unchanged.

- `KEYWORDS="~amd64"` to `"amd64"`: the factory stage3 is stable amd64.
- `IUSE`: `screencast` and `systemd` are on by default. guppy is a systemd
  image, and the other targets build niri with both features.
- The release tarball is saved as `${P}-v${PV}.tar.gz`, the factory's
  DISTDIR name for a recipe's primary source.

## Updating

The factory renders this file at the recipe's version and release. For a new
version, copy the ebuild again from a newly admitted GURU commit, and update
the gentoo sources in `../package.yaml` and the record above.
