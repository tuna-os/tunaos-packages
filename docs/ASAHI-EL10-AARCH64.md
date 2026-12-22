# Asahi EL10 aarch64 packages

This family builds the runtime pieces for Apple Silicon that CentOS Hyperscale
`packages-asahi` and EPEL10 do not ship (tunaos-packages#1117). The cell is
`asahi-el10-aarch64`. `build-order-asahi-aarch64.yml` defines the build order, and
`workers/wrangler.toml` routes `asahi/10-stream-aarch64/` to GHCR.

| Piece | Source | State |
| --- | --- | --- |
| `tiny-dfr` and `tiny-dfr.service` | `src/asahi/tiny-dfr/` | Spec sets `pkgconfig(librsvg-2.0) >= 2.50` for EL10 (`2.57.1`). In the build order. `%prep` checks the SHA-256 of the upstream source and of the published vendor archive. |
| `update-m1n1` kernel-install hook | `src/asahi/update-m1n1-hook/` | Spec installs `/usr/lib/kernel/install.d/15-update-m1n1.install` to match Fedora `asahi-scripts` and `verify-asahi-image.sh`. |
| `kernel-16k` with `apple-isp.ko` | none | Not built. See below. |

## Publishing the tiny-dfr vendor archive

1. Dispatch `.github/workflows/tiny-dfr-source-inputs.yml` and wait for its
   successful run.
2. Run `.github/workflows/tiny-dfr-source-publication.yml` with
   `producer_run=<id>` (the successful input-capture run ID) and
   `publish=true`.

The publication run compares the captured `input-contract.json` with the reviewed
`packaging/tiny-dfr/input-contract.json`:

| Receipt fields | Check |
| --- | --- |
| `schema`, `scope`, `readiness`, all of `upstream` and `target`, `producer.repository` | Pinned: must equal the reviewed contract. |
| `artifacts` entries (`sha256` and `size`) for `tiny-dfr-source.tar.gz`, `vendor-config.toml`, `Cargo.lock`, `LICENSE` and `LICENSE.material` | Pinned: must equal the reviewed contract. |
| `producer.runId`, `producer.runAttempt`, `producer.sourceRevision` | Must equal the authenticated producer run, not the reviewed one. |
| All of `base`, and the `artifacts` entries for `native-rpm-inventory.tsv`, `native-repositories.txt`, `rustc.txt`, `cargo.txt`, `gcc.txt`, `native-optflags.txt`, `native-library-versions.txt`, `tiny-dfr-vendor.tar.gz` and `cargo-metadata.json` | Recorded only: the capture uses the current Tumbleweed snapshot, so these change between runs. The content of the vendor archive is checked separately, see below. |

The receipt must have the same set of fields and artifacts as the reviewed
contract, and every artifact file, pinned or recorded, must match the digest and
size in its own receipt. `environment-drift.json` in the uploaded review artifact
holds the expected and captured values of the recorded fields. If a pinned field
differs, the run fails and its log lists each differing field.

The bytes of `tiny-dfr-vendor.tar.gz` depend on the cargo, tar and gzip that made
it, so `scripts/verify-tiny-dfr-vendor.py` checks its content instead. The archive
must hold exactly the crates in the pinned `Cargo.lock`, and every vendored file
must be identical to the same file in the crates.io crate whose SHA-256 is in
`Cargo.lock`. Only packaging files such as `.gitignore` may be missing.

The release job publishes the archive only if its SHA-256 equals the one the
`prepare` job reported after that check. The release notes give the SHA-256 and
the producer run ID.

For a new vendor archive, after its prerelease exists:

1. In `packaging/tiny-dfr/package.yaml`, re-pin the vendor hash from the published asset.
   Set `vendor_sha256` in `src/asahi/tiny-dfr/tiny-dfr.spec` to the same value.
2. Then re-add `src/asahi/tiny-dfr` under the `asahi-runtime` tier in
   `build-order-asahi-aarch64.yml` if it is not there.

## Measurement: `apple-isp.ko`

Inspection of the `packages-asahi` filelists and `c10s-hs+asahi` sources shows:

- `kernel-16k` is 6.16.4-0.hs100.hs+asahi.el10. The 6.14.8 el10s build is
  also in the repository.
- The 6.16.4 16k kernel tree holds 1933 modules, with 31 under `apple` and no
  `apple-isp.ko` (only `ledtrig-camera.ko`).
- In `c10s-hs+asahi`, `patch-6.16-redhat.patch` includes
  `drivers/media/platform/apple/isp/` and `kernel-aarch64-16k-rhel.config` sets
  `CONFIG_VIDEO_APPLE_ISP=m`. However, `# CONFIG_V4L_PLATFORM_DRIVERS is not set`
  causes Kconfig to drop the module (`kernel-aarch64-16k-fedora.config` sets
  `CONFIG_V4L_PLATFORM_DRIVERS=y`).
- `update-m1n1` 20250426.1 owns `/usr/sbin/update-m1n1` and
  `/etc/sysconfig/update-m1n1` only, with no file under
  `/usr/lib/kernel/install.d`.

So item 3 needs a kernel rebuild with `CONFIG_V4L_PLATFORM_DRIVERS=y` and
`CONFIG_VIDEO_APPLE_ISP=m`, which this change does not add.

## Not verified

No signed index has been verified at the publish prefix yet, and the Touch Bar
daemon has not been tested on hardware. `tiny-dfr` is in the build order, and its
vendor archive is published in the prerelease
`tiny-dfr-vendor-6267754535c16bd2c1006b946aa032561d8432b3` (producer run
50899245960) with SHA-256
`f5996f37db565fa5c652bb1af471f913076debaf658882a84ab85abc20437100`.
The `asahi-el10-aarch64` factory cell is the build proof.
