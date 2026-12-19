#!/usr/bin/env bash
# Publish a synced family index as a FROM-scratch OCI image with two layers,
# the projectbluefin/utah-packages shape tunaOS bind-mounts at /repository:
#
#   layers[0]  repository/repodata only -- a few MB
#   layers[1]  the whole tree, repodata included
#
# The order is utah-packages' contract (its publish-repository.yml; utah's
# scripts/check-repo-availability.py reads only manifest.layers[0]): a
# consumer resolves dependencies from the leading metadata layer without
# pulling the RPM payload, which is 32 GB for hummingbird. Repeating the
# repodata in the second layer costs a few MB and keeps /repository whole
# for a plain bind mount.
#
# Usage: publish-repo-oci-image.sh <repo-dir> <image:tag> <authfile> <digestfile> <layout-dir>
#
# Written without containers/storage on purpose. `podman build` with
# `COPY repo /repository` holds three copies of the tree on one disk: the
# synced repo/, the container layer and the blob that commit writes to
# /var/tmp. The hummingbird prefix is 32 GB, so publish run 43641087208 ran
# out of space at commit on a 145 GB runner whose /mnt is the same disk. Here
# each layer is one uncompressed tar (RPMs do not compress), written once into
# an OCI layout, and skopeo streams that blob to the registry as is.
set -euo pipefail

src="${1:?repo dir}"
ref="${2:?image:tag}"
authfile="${3:?authfile}"
digestfile="${4:?digest file}"
layout="${5:?layout dir}"

[[ -d "${src}" ]] || {
	echo "::error::${src} is not a directory" >&2
	exit 1
}
target_arch="${REPO_ARCH:-$(uname -m)}"
case "${target_arch}" in
x86_64|amd64) arch=amd64 ;;
aarch64|arm64) arch=arm64 ;;
*)
	echo "::error::unsupported target architecture ${target_arch}" >&2
	exit 1
	;;
esac

rm -rf "${layout}"
mkdir -p "${layout}/blobs/sha256"
printf '{"imageLayoutVersion":"1.0.0"}\n' >"${layout}/oci-layout"

# blob <file>: move a file into the layout under its digest; print the digest.
blob() {
	local digest
	digest=$(sha256sum "$1" | cut -d' ' -f1)
	mv "$1" "${layout}/blobs/sha256/${digest}"
	printf '%s' "${digest}"
}

parent=$(dirname "$(realpath "${src}")")
name=$(basename "$(realpath "${src}")")
[[ -f "${src}/repodata/repomd.xml" ]] || {
	echo "::error::${src}/repodata/repomd.xml is missing; refusing to publish an index without metadata" >&2
	exit 1
}

# layer <tar path under parent>: tar it at /repository as an uncompressed
# layer blob; print its digest, which is also its diff_id.
layer() {
	tar --sort=name --owner=0 --group=0 --numeric-owner \
		--transform "s,^${name},repository," \
		-C "${parent}" -cf "${layout}/layer.tar" "$1"
	stat -c %s "${layout}/layer.tar" >"${layout}/layer.size"
	blob "${layout}/layer.tar"
}

metadata=$(layer "${name}/repodata")
metadata_size=$(cat "${layout}/layer.size")
payload=$(layer "${name}")
payload_size=$(cat "${layout}/layer.size")
rm -f "${layout}/layer.size"

printf '{"architecture":"%s","os":"linux","config":{},"rootfs":{"type":"layers","diff_ids":["sha256:%s","sha256:%s"]}}' \
	"${arch}" "${metadata}" "${payload}" >"${layout}/config.json"
config_size=$(stat -c %s "${layout}/config.json")
config=$(blob "${layout}/config.json")

printf '{"schemaVersion":2,"mediaType":"application/vnd.oci.image.manifest.v1+json","config":{"mediaType":"application/vnd.oci.image.config.v1+json","digest":"sha256:%s","size":%s},"layers":[{"mediaType":"application/vnd.oci.image.layer.v1.tar","digest":"sha256:%s","size":%s},{"mediaType":"application/vnd.oci.image.layer.v1.tar","digest":"sha256:%s","size":%s}]}' \
	"${config}" "${config_size}" "${metadata}" "${metadata_size}" "${payload}" "${payload_size}" >"${layout}/manifest.json"
manifest_size=$(stat -c %s "${layout}/manifest.json")
manifest=$(blob "${layout}/manifest.json")

printf '{"schemaVersion":2,"manifests":[{"mediaType":"application/vnd.oci.image.manifest.v1+json","digest":"sha256:%s","size":%s,"annotations":{"org.opencontainers.image.ref.name":"published"}}]}\n' \
	"${manifest}" "${manifest_size}" >"${layout}/index.json"

skopeo copy --authfile "${authfile}" --digestfile "${digestfile}" \
	"oci:${layout}:published" "docker://${ref}"
