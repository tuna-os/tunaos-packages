# Aurora Silicon on EL10 aarch64

tunaOS replaces Asahi with [Aurora Silicon](https://github.com/aurora-silicon)
on every image with Apple Silicon support (tunaOS ADR 0020). Aurora publishes
nothing for EL10, so this family rebuilds its Fedora packages. The cell is
`aurora-el10-aarch64`, the build order `build-order-aurora-aarch64.yml`. Nothing
is published.

## Where the recipes come from

`src/aurora/` is generated. Do not edit it.

| File | Holds |
| --- | --- |
| `packaging/aurora/upstream.yaml` | The `fedora-aurora` commit, the packages, the Cargo.lock files and extra archives |
| `packaging/aurora/<name>.patch` | Every EL10 change to a spec |
| `packaging/aurora/cargo-vendor.sh` | Turns crate Sources into an offline vendor directory |
| `scripts/import-aurora-specs.py` | Regenerates `src/aurora/` from the above |

To follow Aurora: change `commit`, run `python3 scripts/import-aurora-specs.py`,
read the diff. Archive digests come from Aurora's `sources.json`. Crate digests
come from each Cargo.lock.

## EL10 changes

| Package | Change | Why |
| --- | --- | --- |
| `kernel-aurora` | `Requires: aurora-audio` is conditional | The audio stack is not built. Without a speaker daemon the kernel holds the speakers at their floor |
| `kernel-aurora` | The bindgen source is a Source, passed with `--archive` | No network in the build root |
| `kernel-aurora` | `modules.*` files are `%verify(not mtime)` | `kernel-install` reruns depmod, which the cell's `rpm -V` reports |
| `aurora-bless` | No debuginfo package | The release profile leaves no DWARF, so debugsource would be empty |
| `uboot-aurora` | No `openssl-devel-engine`, and host tools built without libcrypto | EL10 does not ship it |
| `avd-fw` | Repackages the firmware bytes of Aurora's own release build | EL10's clang has no 32-bit ARM target. `%check` runs Aurora's digest list on them |

## Mesa

`mesa-aurora` builds from Aurora's spec unchanged. The Aurora kernel needs it
for GPU acceleration (tunaOS ADR 0020 keeps the two together). EL10 lacks two
things it needs, maintained by hand in `src/aurora-deps/`:

| Package | Why |
| --- | --- |
| `spirv-llvm-translator` | EL10 has LLVM 23; EPEL10 only has the translator for LLVM 15. It builds with the SPIRV-Headers commit its release names, because EL10's headers are older |
| `wayland-protocols` | Mesa needs 1.50; EL10 has 1.49 |

`libclc` is also missing from EL10. Aurora's recipe already uses pinned libclc
artifacts instead.

## Not built yet

- **Audio.** `speakerguardd-v2` needs `pipewire-speaker-graph >= 3`, which only
  Aurora's PipeWire fork provides. `aurora-audio` requires `speakerguardd-v2`.
  EPEL10 already has `lv2-bankstown`, `lv2-triforce` and `lsp-plugins-lv2`.
- **Desktop integration** (`aurora-platform`, `aurora-release`, the desktop
  forks).

Nothing here has booted on a Mac.
