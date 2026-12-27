# Wolfi packages for wolffish

This folder holds the [melange](https://github.com/chainguard-dev/melange) recipes for the
packages that [Wolfi](https://github.com/wolfi-dev) does not ship and the tunaOS `wolffish`
variant needs. The epic is [tunaOS#5345](https://github.com/tuna-os/tunaOS/issues/5345).

[Construct](https://github.com/Construct-Linux/os) (Apache-2.0, GNOME 51 on Wolfi) is the main
reference. Copy its recipes where they fit, and keep its notice (see below).

## Layout

| Path | What |
|---|---|
| `wolfi/recipes/<name>.yaml` | One melange recipe. `package.name` is the file name. |
| `wolfi/recipes/<name>/` | Patches and files for that recipe, if it has any. |
| `wolfi/scripts/build.sh` | Builds recipes into `wolfi/packages/<arch>/`, a local apk repository. |
| `scripts/oras_distribution.py` | Packs the repository as an OCI image and pulls it back (shared with the RPM families). |
| `tests/test_wolfi_scripts.py` | Tests for the scripts. |
| `wolfi/scripts/order.py` | Gives the build order from the dependencies between recipes. |
| `wolfi/NOTICE` | Attribution for recipes derived from Construct, and for copied scripts. |

`wolfi/packages/`, `wolfi/.cache/`, `wolfi/logs/` and the key `wolfi/tunaos-wolfi.rsa` are local only. Git ignores them.

## Build one recipe

You need podman (or docker with `CONTAINER=docker`) and python3 with PyYAML. melange runs in a
container with `--privileged`.

```sh
wolfi/scripts/build.sh dracut          # one recipe
wolfi/scripts/build.sh --all           # every recipe, dependencies first
wolfi/scripts/build.sh --changed wolfi/recipes/ostree.yaml   # ostree and all that need it
```

The script makes a throwaway key `wolfi/tunaos-wolfi.rsa` on first use. It runs `melange build`, then
`melange test`. Packages go to `wolfi/packages/x86_64/` with a signed `APKINDEX.tar.gz`.

To try the packages in a Wolfi container:

```sh
podman run --rm -v "$PWD/wolfi:/w:ro" cgr.dev/chainguard/wolfi-base:latest@sha256:88a20e2d017bd20cdc0cb3910de603e7bea9512a6c351a8dd3c9df212ab03d73 \
  sh -c 'cp /w/tunaos-wolfi.rsa.pub /etc/apk/keys/ && apk add --repository /w/packages bootc && bootc --version'
```

## Dependencies between recipes

A recipe needs another recipe when it names one of that recipe's packages or subpackages. The
name can be in `environment.contents.packages` (build time) or in
`package.dependencies.runtime`. Write the plain package name, as for a Wolfi package. Do not
add a version unless you need one.

`wolfi/scripts/order.py` reads these names and sorts the recipes. A name that no recipe makes comes
from Wolfi. A cycle stops the build.

`build.sh` adds `wolfi/packages/` as an extra repository for every build. So a recipe gets the local
`ostree-dev` in place of nothing, and a local `systemd` or `mesa` in place of Wolfi's. To
override a Wolfi package, keep Wolfi's package and subpackage names and set an `epoch` above
Wolfi's. apk takes the newest version across repositories, so a lower epoch loses to Wolfi's
package without an error.

## Rules for a recipe

- **Wolfi first.** Before you write a recipe, check the index: `curl -sL
  https://packages.wolfi.dev/os/x86_64/APKINDEX.tar.gz | tar xzO APKINDEX | grep -x 'P:<name>'`.
- **Pin the source.** Use `fetch` with `expected-sha256`, or `git-checkout` with an
  `expected-commit`. For a fork, pin the commit and name each fix it carries in a comment.
- **Say why.** A comment at the top says what Wolfi lacks or does wrong.
- **Test.** Each recipe has a `test:` block that runs the program or checks a file it must ship.
- **Construct recipes.** Start the file with a comment that names the Construct path and
  commit, and what you changed. Add the file to `NOTICE`. Do not copy files from a repository
  that has no license.
- **x86-64 level.** Do not use Construct's `x86-64-v3` flags. tunaOS builds `linux/amd64`
  (baseline), so recipes build for baseline x86-64.

## CI

`.github/workflows/wolfi-recipes.yml` runs on each pull request that changes `wolfi/`. It
builds in order, with a throwaway key. Until `wolfi-publish.yml` has published a repository, the
job starts from a seed: the packages of the newest finished main run of the workflow that left a
`wolfi-packages-x86_64` artifact. That run can be green or red. What the job builds:

| Change | With a seed | Without a seed |
|---|---|---|
| Recipes in `wolfi/recipes/` only | The changed recipes and every recipe that needs them | The same, and the in-repo recipes they build on |
| `wolfi/scripts/` or the workflow | The changed recipes and `dracut`, a short recipe that runs the scripts end to end | Every recipe |
| `wolfi/NOTICE` or Markdown in `wolfi/` only | Nothing | Nothing |

With a seed, the job also builds each recipe that has no package in the seed, so that each main
run leaves a complete set. With a seed, a script change does not test every recipe with the new
script. To test a recipe with a changed script on your machine, run
`wolfi/scripts/build.sh --changed wolfi/recipes/<name>.yaml`. In CI a
recipe that fails loses only its own packages and the run goes on (`KEEP_GOING=1`), so a red
run keeps every package that built and passed its test. `build.sh` signs those seed packages again
with the run's key (`SEEDED=1`). It starts no new recipe after 255 minutes (`BUDGET_MINUTES`), so
a long run fails before the job timeout and still uploads what it built. The RPM and catalog workflows of this repository do not run for `wolfi/`. Then it
installs every package it built into `wolfi-base`, so a missing runtime dependency fails the
check. It publishes nothing.

## Publish

`.github/workflows/wolfi-publish.yml` takes the packages of the newest green push run of
`Wolfi recipes` on main. It publishes that run's commit, not main's HEAD: main can be ahead, and
the job summary names the run and the commit. The run's packages must match the recipes at that
commit exactly, subpackages included: a missing package or a package with no recipe stops the
publish. It signs the packages again with its own key, and pushes the repository to
`ghcr.io/tuna-os/tunaos-packages:wolfi-x86_64` as an OCI image, with `oras`. This is the shape of
[projectbluefin/utah-packages](https://github.com/projectbluefin/utah-packages). The image holds
the repository under `/repository`, with the public key `tunaos-wolfi.rsa.pub` next to
`x86_64/`. tunaOS pins the image by digest in `image-versions.yaml` and mounts it in
`Containerfile.wolfi`. The digest pin is what makes the key trusted.

The workflow runs only on `workflow_dispatch`. A publish needs the owner's OK.
