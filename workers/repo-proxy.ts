/**
 * Cloudflare Worker for RPM Repository Proxy
 * 
 * Handles dnf/yum metadata requests with:
 * - Custom headers (security, caching)
 * - Request logging
 * - Version-aware path routing
 * - GPG key serving
 * - R2 or GHCR backing per path prefix (GHCR_ROUTES)
 */

const ALLOWED_ORIGINS = ["*"];
const CACHE_TTL = 3600;

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const path = decodePathname(url.pathname);
    if (path === null) {
      return new Response("Bad Request", {
        status: 400,
        headers: getCorsHeaders(),
      });
    }
    let routedPath = path;

    // Route: Handle $releasever/$basearch path rewriting
    // Convert paths like /repo/fedora-40/x86_64/ to /repo/fedora-40-x86_64/
    routedPath = transformPath(routedPath);

    // Log request (consider sending to analytics/Logflare)
    console.log(`${request.method} ${routedPath} from ${request.headers.get("cf-connecting-ip")}`);

    // Handle CORS preflight
    if (request.method === "OPTIONS") {
      return handleCors(request);
    }

    // Route: Serve GPG public key or Release.gpg signature
    if (routedPath === "/public.gpg" || routedPath === "/keys/RPM-GPG-KEY-james-rc" || routedPath.endsWith("/Release.gpg")) {
      return serveObject(env, routedPath === "/public.gpg" || routedPath === "/keys/RPM-GPG-KEY-james-rc" ? "public.gpg" : routedPath, {
        contentType: "application/pgp-keys",
        addHeaders: {
          "Content-Disposition": "attachment; filename=\"RPM-GPG-KEY-james-rc\"",
        },
      });
    }
 
    // Route: Serve Debian/Ubuntu APT Release metadata files (InRelease, Release)
    if (routedPath.endsWith("/InRelease") || routedPath.endsWith("/Release")) {
      return serveObject(env, routedPath, {
        contentType: "text/plain",
        cacheable: true,
      });
    }

    // Route: Serve Debian/Ubuntu APT Packages indices and metadata
    if (routedPath.endsWith("/Packages") || routedPath.endsWith("/Packages.gz") || routedPath.endsWith("/Sources.gz")) {
      return serveObject(env, routedPath, {
        contentType: routedPath.endsWith(".gz") ? "application/x-gzip" : "text/plain",
        cacheable: true,
      });
    }

    // Route: Serve Debian packages
    if (routedPath.endsWith(".deb")) {
      return serveObject(env, routedPath, {
        contentType: "application/x-debian-package",
        addHeaders: {
          "Content-Disposition": "attachment",
        },
      });
    }

    // Route: Serve repomd.xml (metadata)
    if (routedPath.endsWith("repomd.xml")) {
      return serveObject(env, routedPath, {
        contentType: "application/xml",
        cacheable: true,
      });
    }

    // Route: Serve primary/comps/filelists XML
    if (routedPath.includes("-primary.xml.gz") ||
        routedPath.includes("-filelists.xml.gz") ||
        routedPath.includes("-other.xml.gz") ||
        routedPath.includes("-comps.xml")) {
      return serveObject(env, routedPath, {
        contentType: routedPath.includes("gz") ? "application/x-gzip" : "application/xml",
        cacheable: true,
      });
    }

    // Route: Serve RPM packages
    if (routedPath.endsWith(".rpm")) {
      return serveObject(env, routedPath, {
        contentType: "application/x-rpm",
        addHeaders: {
          "Content-Disposition": "attachment",
        },
      });
    }

    // Route: Serve module metadata
    if (routedPath.includes("modules.")) {
      return serveObject(env, routedPath, {
        contentType: "application/x-yaml",
        cacheable: true,
      });
    }

    // Default: try serving directly
    return serveObject(env, routedPath, { cacheable: true });
  },
};

function decodePathname(path) {
  try {
    // Decode one URL segment at a time so an encoded slash cannot change the
    // releasever/basearch route before transformPath runs. It is still part of
    // the final R2 key, where `%2F` and `/` identify the same object path.
    return path.split("/").map((segment) => decodeURIComponent(segment)).join("/");
  } catch {
    // A malformed escape is a client error, not an R2 miss or worker failure.
    return null;
  }
}

function transformPath(path) {
  // /repo/fedora-40/x86_64/ -> /repo/fedora-40-x86_64/
  // Only rewrite when the second segment is a known CPU architecture
  // (avoids mangling paths that already have arch baked in, e.g. /repo/10-stream-x86_64/)
  const ARCH_RE = /^(x86_64|x86_64_v[23]|aarch64|i686|ppc64le|s390x|armhfp)$/;
  const match = path.match(/^\/repo\/([^\/]+)\/([^\/]+)\/(.*)$/);
  if (match && ARCH_RE.test(match[2])) {
    return `/repo/${match[1]}-${match[2]}/${match[3]}`;
  }
  return path;
}

async function serveObject(env, path, options = {}) {
  const { contentType, cacheable = false, addHeaders = {} } = options;

  try {
    // Strip leading slash: object keys and artifact paths don't start with /
    const key = path.startsWith("/") ? path.slice(1) : path;
    const object = await getObject(env, key);

    if (!object) {
      return new Response("Not Found", {
        status: 404,
        headers: getCorsHeaders(),
      });
    }

    const headers = new Headers();
    headers.set("Content-Type", contentType || "application/octet-stream");
    headers.set("ETag", object.httpEtag);
    if (object.size !== undefined) {
      headers.set("Content-Length", String(object.size));
    }

    // Security headers
    headers.set("X-Content-Type-Options", "nosniff");
    headers.set("X-Frame-Options", "DENY");
    headers.set("Referrer-Policy", "strict-origin-when-cross-origin");

    // Cache headers
    if (cacheable) {
      headers.set("Cache-Control", `public, max-age=${CACHE_TTL}`);
    } else {
      headers.set("Cache-Control", "no-store");
    }

    // Custom headers
    for (const [key, value] of Object.entries(addHeaders)) {
      headers.set(key, value);
    }

    // CORS headers
    for (const [key, value] of Object.entries(getCorsHeaders())) {
      headers.set(key, value);
    }

    return new Response(object.body, {
      headers,
    });
  } catch (err) {
    console.error(`Error serving ${path}:`, err);
    return new Response("Internal Server Error", {
      status: 500,
      headers: getCorsHeaders(),
    });
  }
}

// Returns { body, httpEtag, size? } or null. A key under a prefix listed in
// GHCR_ROUTES comes from that GHCR artifact and never from R2, so a moved
// repository cannot fall back to stale R2 objects. Every other key still
// comes from the R2 binding.
async function getObject(env, key) {
  const route = findGhcrRoute(env, key);
  if (route) {
    return getFromGhcr(route);
  }
  if (!env.R2_BUCKET) {
    return null;
  }
  const object = await env.R2_BUCKET.get(key);
  if (!object) {
    return null;
  }
  return { body: object.body, httpEtag: object.httpEtag };
}

// GHCR_ROUTES is a JSON object that maps a key prefix ending in "/" to a
// public GHCR artifact reference, for example
//   {"repo/gnome50-el10-x86_64/": "tuna-os/tunaos-repo/repo-gnome50-el10-x86_64:current"}
// The artifact is an OCI manifest, or an index of manifests, with one layer
// per file named by its org.opencontainers.image.title annotation, which is
// what `oras push` writes. The longest matching prefix wins.
export function parseGhcrRoutes(raw) {
  if (!raw) {
    return [];
  }
  const parsed = typeof raw === "string" ? JSON.parse(raw) : raw;
  const routes = [];
  for (const [prefix, ref] of Object.entries(parsed)) {
    // A key that ends in / is a folder. A file name with an extension and no
    // / is one file at the bucket root, such as public.gpg; its artifact
    // holds a layer of that name. Nothing else is accepted, so a folder
    // written without its / ("repo") is refused, not served as a file.
    const file = /^[A-Za-z0-9][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+)+$/.test(prefix);
    if (!file && (!prefix.endsWith("/") || prefix.startsWith("/"))) {
      throw new Error(`GHCR_ROUTES prefix must end with / and not start with /: ${prefix}`);
    }
    if (prefix === "") {
      throw new Error("GHCR_ROUTES key must not be empty");
    }
    const match = /^([a-z0-9][a-z0-9._\/-]*):([A-Za-z0-9_][A-Za-z0-9._-]{0,127})$/.exec(String(ref));
    if (!match) {
      throw new Error(`GHCR_ROUTES reference must be <repository>:<tag>: ${ref}`);
    }
    routes.push({ prefix, file, repository: match[1], tag: match[2] });
  }
  routes.sort((a, b) => b.prefix.length - a.prefix.length);
  return routes;
}

function findGhcrRoute(env, key) {
  for (const route of parseGhcrRoutes(env.GHCR_ROUTES)) {
    if (route.file ? key === route.prefix : key.startsWith(route.prefix)) {
      if (route.file) {
        return { ...route, path: key };
      }
      return { ...route, path: key.slice(route.prefix.length) };
    }
  }
  return null;
}

const GHCR = "https://ghcr.io";
const MANIFEST_TTL_MS = 60 * 1000;
const TOKEN_TTL_MS = 4 * 60 * 1000;
const MANIFEST_ACCEPT = [
  "application/vnd.oci.image.index.v1+json",
  "application/vnd.oci.image.manifest.v1+json",
].join(", ");

// Per-isolate memo, so a publish shows up within MANIFEST_TTL_MS.
const memo = new Map();

export function clearGhcrMemo() {
  memo.clear();
}

async function remember(key, ttlMs, load) {
  const hit = memo.get(key);
  if (hit && hit.expires > Date.now()) {
    return hit.value;
  }
  const value = await load();
  memo.set(key, { value, expires: Date.now() + ttlMs });
  return value;
}

async function ghcrToken(repository) {
  return remember(`token:${repository}`, TOKEN_TTL_MS, async () => {
    const scope = encodeURIComponent(`repository:${repository}:pull`);
    const res = await globalThis.fetch(`${GHCR}/token?service=ghcr.io&scope=${scope}`);
    if (!res.ok) {
      throw new Error(`GHCR token for ${repository}: HTTP ${res.status}`);
    }
    const body = await res.json();
    if (!body.token) {
      throw new Error(`GHCR token for ${repository}: no token in response`);
    }
    return body.token;
  });
}

async function ghcrGet(repository, path, accept) {
  const token = await ghcrToken(repository);
  const headers = { Authorization: `Bearer ${token}` };
  if (accept) {
    headers.Accept = accept;
  }
  return globalThis.fetch(`${GHCR}/v2/${repository}/${path}`, { headers });
}

async function ghcrManifest(repository, reference, { missingOk = false } = {}) {
  const res = await ghcrGet(repository, `manifests/${reference}`, MANIFEST_ACCEPT);
  if (missingOk && res.status === 404) {
    return null;
  }
  if (!res.ok) {
    throw new Error(`GHCR manifest ${repository}:${reference}: HTTP ${res.status}`);
  }
  return res.json();
}

// Builds a Map of artifact path -> { digest, size }. An index lets one tag
// carry more files than one manifest's size limit allows.
async function ghcrFileMap(repository, tag) {
  return remember(`files:${repository}:${tag}`, MANIFEST_TTL_MS, async () => {
    // A routed prefix whose first publish has not happened yet serves
    // nothing (404), like an empty R2 folder; it never falls back to R2.
    const top = await ghcrManifest(repository, tag, { missingOk: true });
    if (top === null) {
      return new Map();
    }
    const manifests = Array.isArray(top.manifests)
      ? await Promise.all(top.manifests.map((m) => ghcrManifest(repository, m.digest)))
      : [top];
    const files = new Map();
    for (const manifest of manifests) {
      for (const layer of manifest.layers || []) {
        const title = layer.annotations && layer.annotations["org.opencontainers.image.title"];
        if (!title) {
          continue;
        }
        const seen = files.get(title);
        if (seen && seen.digest !== layer.digest) {
          throw new Error(`GHCR artifact ${repository}:${tag} names ${title} twice with different content`);
        }
        files.set(title, { digest: layer.digest, size: layer.size });
      }
    }
    return files;
  });
}

async function getFromGhcr(route) {
  const files = await ghcrFileMap(route.repository, route.tag);
  const file = files.get(route.path);
  if (!file) {
    return null;
  }
  const res = await ghcrGet(route.repository, `blobs/${file.digest}`);
  if (!res.ok) {
    throw new Error(`GHCR blob ${file.digest} in ${route.repository}: HTTP ${res.status}`);
  }
  return { body: res.body, httpEtag: `"${file.digest}"`, size: file.size };
}

function getCorsHeaders() {
  return {
    "Access-Control-Allow-Origin": ALLOWED_ORIGINS.join(", "),
    "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
    "Access-Control-Allow-Headers": "*",
  };
}

function handleCors(request) {
  return new Response(null, {
    headers: getCorsHeaders(),
  });
}
