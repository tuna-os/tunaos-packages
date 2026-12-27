#!/usr/bin/env bash
# Publish a synced family index as a FROM-scratch OCI image, the
# projectbluefin/utah-packages shape tunaOS bind-mounts at /repository:
#
#   layers[0]   repository/repodata only -- a few MB
#   layers[1..] the whole tree, repodata included, split into payload layers
#
# Each file is in exactly one payload layer. A layer holds at most
# REPO_OCI_LAYER_BYTES of file data (default 2000000000; tar headers come on
# top), and a file above that bound gets a layer of its own. A tree under the
# bound is one payload layer. The bound is there because GHCR documents 10 GB
# per layer and 10 minutes per upload: publish run 51010366112 sent
# hummingbird-aarch64 as one layer of about 23 GB and got a 504.
#
# The order is utah-packages' contract (its publish-repository.yml; utah's
# scripts/check-repo-availability.py reads only manifest.layers[0]): a
# consumer resolves dependencies from the leading metadata layer without
# pulling the RPM payload, which is 32 GB for hummingbird. Repeating the
# repodata in the payload costs a few MB and keeps /repository whole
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
# A tar that fails inside $(...) must stop the publish, not ship a short layer.
shopt -s inherit_errexit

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

layer_bytes="${REPO_OCI_LAYER_BYTES-2000000000}"
# 18 digits at most, so the arithmetic below cannot overflow.
[[ "${layer_bytes}" =~ ^[1-9][0-9]{0,17}$ ]] || {
	echo "::error::REPO_OCI_LAYER_BYTES must be a positive integer, got '${layer_bytes}'" >&2
	exit 1
}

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

# layer <tar operands...>: tar them, relative to parent, at /repository as an
# uncompressed layer blob. Append its digest, which is also its diff_id, and
# its descriptor to the comma-separated JSON lists.
diff_ids=""
layers=""
layer() {
	local digest size
	tar --sort=name --owner=0 --group=0 --numeric-owner \
		--transform "s,^${name},repository," \
		-C "${parent}" -cf "${layout}/layer.tar" "$@"
	size=$(stat -c %s "${layout}/layer.tar")
	digest=$(blob "${layout}/layer.tar")
	diff_ids+="${diff_ids:+,}\"sha256:${digest}\""
	layers+="${layers:+,}{\"mediaType\":\"application/vnd.oci.image.layer.v1.tar\",\"digest\":\"sha256:${digest}\",\"size\":${size}}"
}

layer "${name}/repodata"

# The payload: every directory entry goes in the first layer, then the files
# in name order, starting a new layer when the next file would pass the bound.
# The listings are files, not process substitutions, so a failing find stops
# the publish. `/` cannot be in a size, so it separates size from path.
members="${layout}/members"
listing="${layout}/listing"
(cd "${parent}" && find "${name}" -type d -print0) | LC_ALL=C sort -z >"${members}"
(cd "${parent}" && find "${name}" ! -type d -printf '%s/%p\0') |
	LC_ALL=C sort -z -t/ -k2 >"${listing}"
files=0
filled=0
while IFS= read -r -d '' entry; do
	size="${entry%%/*}"
	if ((files > 0 && filled + size > layer_bytes)); then
		layer --no-recursion --null --files-from="${members}"
		: >"${members}"
		files=0
		filled=0
	fi
	printf '%s\0' "${entry#*/}" >>"${members}"
	files=$((files + 1))
	filled=$((filled + size))
done <"${listing}"
layer --no-recursion --null --files-from="${members}"
rm -f "${members}" "${listing}"

printf '{"architecture":"%s","os":"linux","config":{},"rootfs":{"type":"layers","diff_ids":[%s]}}' \
	"${arch}" "${diff_ids}" >"${layout}/config.json"
config_size=$(stat -c %s "${layout}/config.json")
config=$(blob "${layout}/config.json")

printf '{"schemaVersion":2,"mediaType":"application/vnd.oci.image.manifest.v1+json","config":{"mediaType":"application/vnd.oci.image.config.v1+json","digest":"sha256:%s","size":%s},"layers":[%s]}' \
	"${config}" "${config_size}" "${layers}" >"${layout}/manifest.json"
manifest_size=$(stat -c %s "${layout}/manifest.json")
manifest=$(blob "${layout}/manifest.json")

printf '{"schemaVersion":2,"manifests":[{"mediaType":"application/vnd.oci.image.manifest.v1+json","digest":"sha256:%s","size":%s,"annotations":{"org.opencontainers.image.ref.name":"published"}}]}\n' \
	"${manifest}" "${manifest_size}" >"${layout}/index.json"

skopeo copy --authfile "${authfile}" --digestfile "${digestfile}" \
	--retry-times 3 \
	"oci:${layout}:published" "docker://${ref}"
