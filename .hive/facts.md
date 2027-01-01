# Project facts (maintained by humans; hive-lite reads this)

- R2 is retired (owner, 2026-12-20: "I ripped out R2; tunaos packages need to come from GHCR now"). Publish and consume packages through GHCR: dispatch publish workflows with `distribution=oras` (or `oras-bootstrap` for an untagged bootstrap seed), never `distribution=r2`.
