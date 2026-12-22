"""Decompress an rpm-md primary index, or say why it cannot be read.

Standard library only: scripts/list-served-nvrs.py runs in build jobs before
any requirement is installed. Never returns bytes it could not decode, because
a caller that searches compressed bytes finds no package and reports an empty
repository (publish run 50875664237: "111 published, 0 in the served index").
"""
from __future__ import annotations

import gzip
import io
import lzma
import subprocess


def _unzstd(raw: bytes) -> bytes:
    """createrepo_c >= 1.0 writes zstd by default."""
    try:
        from compression import zstd  # Python >= 3.14
        return zstd.decompress(raw)
    except ImportError:
        pass
    try:
        import zstandard
        # Not decompress(): it refuses a streamed frame, which has no
        # content size in its header.
        return zstandard.ZstdDecompressor().stream_reader(
            io.BytesIO(raw), read_across_frames=True).read()
    except ImportError:
        pass
    try:
        run = subprocess.run(["zstd", "-dc"], input=raw, capture_output=True)
    except FileNotFoundError as exc:
        raise RuntimeError("no zstd decoder (compression.zstd, zstandard or "
                           "the zstd binary)") from exc
    if run.returncode != 0:
        raise RuntimeError(run.stderr.decode(errors="replace").strip()
                           or f"zstd exited {run.returncode}")
    return run.stdout


DECODERS = {
    ".gz": gzip.decompress,
    ".xz": lzma.decompress,
    ".zst": _unzstd,
    ".xml": bytes,
}


def read_primary(href: str, raw: bytes) -> bytes:
    """The primary index document; RuntimeError naming `href` otherwise."""
    decode = next((d for suffix, d in DECODERS.items() if href.endswith(suffix)),
                  None)
    if decode is None:
        raise RuntimeError(f"unsupported compression for the primary index: {href}")
    try:
        document = decode(raw)
    except Exception as exc:  # each decoder has its own error types
        raise RuntimeError(f"{exc}: could not decompress the primary index {href}") from exc
    if b"<metadata" not in document:
        raise RuntimeError(f"the primary index is unreadable: {href} holds no "
                           "<metadata> element")
    return document
