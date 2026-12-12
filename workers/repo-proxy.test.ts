// Tests for the Cloudflare Worker that serves repo.tunaos.org. Every
// dnf/zypper/apt client that consumes a TunaOS-published repository routes
// through this Worker, and deploy-worker.yml ships it straight to production
// on push to main. The same workflow runs this suite on every pull request
// that touches workers/, and again before each deploy.
//
// It imports the real worker module (not a hand-copied fork) so a change to
// routing, headers, or the path-decode/rewrite logic is caught here before
// it reaches repo.tunaos.org.
import { env, createExecutionContext, waitOnExecutionContext } from "cloudflare:test";
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import worker, { clearGhcrMemo, parseGhcrRoutes } from "./repo-proxy";

interface StoredObject {
  httpEtag: string;
  body: string;
}

function makeFakeBucket(objects: Record<string, StoredObject>) {
  return {
    async get(key: string) {
      return objects[key] ?? null;
    },
  };
}

// Captured before any test changes it: the value wrangler.toml deploys.
const deployedGhcrRoutes = (env as any).GHCR_ROUTES;

function request(path: string, init: RequestInit = {}) {
  return new Request(`https://repo.tunaos.org${path}`, init);
}

async function run(req: Request) {
  const ctx = createExecutionContext();
  const res = await worker.fetch(req, env, ctx);
  await waitOnExecutionContext(ctx);
  return res;
}

beforeEach(() => {
  // R2 routing tests: no prefix routed to GHCR unless a test says so.
  (env as any).GHCR_ROUTES = "{}";
  (env as any).R2_BUCKET = makeFakeBucket({
    "public.gpg": { httpEtag: '"gpg"', body: "gpg-key-bytes" },
    "repo/10-stream-x86_64/repodata/repomd.xml": { httpEtag: '"repomd"', body: "<repomd/>" },
    "repo/10-stream-x86_64/some-package-1.0-1.el10.x86_64.rpm": { httpEtag: '"rpm"', body: "rpm-bytes" },
    "gnome49/10-stream-x86_64/repodata/repomd.xml": { httpEtag: '"gnome49"', body: "<repomd/>" },
    "ubuntu/dists/noble/InRelease": { httpEtag: '"inrelease"', body: "apt-release" },
    "ubuntu/pool/main/f/foo/foo_1.0_amd64.deb": { httpEtag: '"deb"', body: "deb-bytes" },
    "some file with spaces.rpm": { httpEtag: '"spaces"', body: "rpm-bytes" },
  });
});

describe("$releasever/$basearch path rewrite", () => {
  it("rewrites a known arch segment into the dash-joined R2 key", async () => {
    const res = await run(request("/repo/10-stream/x86_64/repodata/repomd.xml"));
    expect(res.status).toBe(200);
    expect(await res.text()).toBe("<repomd/>");
  });

  it("does not rewrite a path that already has arch baked into one segment", async () => {
    // /repo/10-stream-x86_64/... has no separate arch segment to rewrite;
    // it must be requested (and stored) exactly as-is.
    const res = await run(request("/repo/10-stream-x86_64/repodata/repomd.xml"));
    expect(res.status).toBe(200);
  });

  it("leaves /gnome49/... untouched — no transform applies outside /repo/", async () => {
    const res = await run(request("/gnome49/10-stream-x86_64/repodata/repomd.xml"));
    expect(res.status).toBe(200);
    expect(await res.text()).toBe("<repomd/>");
  });

  it("does not rewrite when the second segment is not a known architecture", async () => {
    // Second segment "repodata" is not in the arch allowlist, so this must
    // be looked up under its literal path, not silently rewritten.
    const res = await run(request("/repo/10-stream-x86_64/repodata/foo"));
    expect(res.status).toBe(404); // not in the fake bucket, but must not 200 via a wrong rewrite
  });
});

describe("percent-encoded path decoding (regression for #622)", () => {
  it("decodes a percent-encoded segment before routing", async () => {
    const res = await run(request("/some%20file%20with%20spaces.rpm"));
    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toBe("application/x-rpm");
  });

  it("decodes per-segment so an encoded slash cannot change the route", async () => {
    // %2F inside a single path segment must not be treated as a literal
    // path separator when matching the /repo/<ver>/<arch>/ rewrite regex.
    const res = await run(request("/repo/10-stream/x86_64/repodata%2Frepomd.xml"));
    // The decoded key becomes ".../repodata/repomd.xml" (arch rewrite still
    // applies), which is present in the fake bucket.
    expect(res.status).toBe(200);
  });

  it("returns 400 Bad Request for a malformed percent-escape instead of 500 or a wrong route", async () => {
    const res = await run(request("/repo/10-stream/x86_64/%E0%A4%A"));
    expect(res.status).toBe(400);
  });
});

describe("RPM routes", () => {
  it("serves .rpm with application/x-rpm and an attachment disposition", async () => {
    const res = await run(request("/repo/10-stream-x86_64/some-package-1.0-1.el10.x86_64.rpm"));
    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toBe("application/x-rpm");
    expect(res.headers.get("Content-Disposition")).toBe("attachment");
  });

  it("serves repomd.xml as application/xml and cacheable", async () => {
    const res = await run(request("/repo/10-stream-x86_64/repodata/repomd.xml"));
    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toBe("application/xml");
    expect(res.headers.get("Cache-Control")).toContain("public");
  });
});

describe("APT routes", () => {
  it("serves InRelease as text/plain", async () => {
    const res = await run(request("/ubuntu/dists/noble/InRelease"));
    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toBe("text/plain");
  });

  it("serves .deb as application/x-debian-package with an attachment disposition", async () => {
    const res = await run(request("/ubuntu/pool/main/f/foo/foo_1.0_amd64.deb"));
    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toBe("application/x-debian-package");
    expect(res.headers.get("Content-Disposition")).toBe("attachment");
  });
});

describe("GPG key serving", () => {
  it("serves /public.gpg with the pgp-keys content type and a named attachment", async () => {
    const res = await run(request("/public.gpg"));
    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toBe("application/pgp-keys");
    expect(res.headers.get("Content-Disposition")).toContain("RPM-GPG-KEY-james-rc");
  });

  it("serves the legacy key alias path to the same object", async () => {
    const res = await run(request("/keys/RPM-GPG-KEY-james-rc"));
    expect(res.status).toBe(200);
    expect(await res.text()).toBe("gpg-key-bytes");
  });
});

describe("security and CORS headers", () => {
  it("sets nosniff, frame-deny, and referrer-policy on every served object", async () => {
    const res = await run(request("/public.gpg"));
    expect(res.headers.get("X-Content-Type-Options")).toBe("nosniff");
    expect(res.headers.get("X-Frame-Options")).toBe("DENY");
    expect(res.headers.get("Referrer-Policy")).toBe("strict-origin-when-cross-origin");
  });

  it("answers an OPTIONS preflight without hitting R2", async () => {
    const res = await run(request("/repo/10-stream-x86_64/repodata/repomd.xml", { method: "OPTIONS" }));
    expect(res.status).toBe(200);
    expect(res.headers.get("Access-Control-Allow-Methods")).toContain("GET");
  });
});

describe("missing objects", () => {
  it("returns 404 for a key not present in the bucket", async () => {
    const res = await run(request("/repo/10-stream-x86_64/repodata/does-not-exist.xml"));
    expect(res.status).toBe(404);
  });
});

// A fake ghcr.io: an anonymous token endpoint, manifests by tag or digest,
// and blobs by digest. Each test sees only the files it publishes here.
function fakeGhcr(repository: string, manifests: Record<string, unknown>, blobs: Record<string, string>) {
  const calls: string[] = [];
  const fetchStub = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url);
    calls.push(url.pathname);
    if (url.pathname === "/token") {
      expect(url.searchParams.get("scope")).toBe(`repository:${repository}:pull`);
      return Response.json({ token: "anon" });
    }
    const auth = new Headers(init?.headers).get("Authorization");
    if (auth !== "Bearer anon") {
      return new Response("unauthorized", { status: 401 });
    }
    const prefix = `/v2/${repository}/`;
    if (url.pathname.startsWith(`${prefix}manifests/`)) {
      const ref = url.pathname.slice(`${prefix}manifests/`.length);
      return ref in manifests ? Response.json(manifests[ref]) : new Response("no", { status: 404 });
    }
    if (url.pathname.startsWith(`${prefix}blobs/`)) {
      const digest = url.pathname.slice(`${prefix}blobs/`.length);
      return digest in blobs ? new Response(blobs[digest]) : new Response("no", { status: 404 });
    }
    return new Response("unexpected", { status: 500 });
  });
  vi.stubGlobal("fetch", fetchStub);
  return calls;
}

function layer(title: string, digest: string, size: number) {
  return {
    mediaType: "application/vnd.oci.image.layer.v1.tar",
    digest,
    size,
    annotations: { "org.opencontainers.image.title": title },
  };
}

describe("GHCR-backed prefixes (GHCR_ROUTES)", () => {
  const repo = "tuna-os/tunaos-repo/repo-gnome50-el10-x86_64";

  beforeEach(() => {
    clearGhcrMemo();
    (env as any).GHCR_ROUTES = JSON.stringify({
      "repo/gnome50-el10-x86_64/": `${repo}:current`,
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    (env as any).GHCR_ROUTES = "{}";
  });

  it("routes only to tunaos-repo artifacts that the copy workflow made", () => {
    // wrangler.toml is the deployed value: each entry moves live traffic, and
    // each must name the artifact that mirror-r2-prefix-to-ghcr.yml pushed
    // and verified for that exact prefix.
    for (const route of parseGhcrRoutes(deployedGhcrRoutes)) {
      // Root files share one artifact, which publish-repo-root-files.yml pushes.
      const name = route.file
        ? "root"
        : route.prefix.replace(/\/$/, "").toLowerCase().replaceAll("/", "-");
      expect(route.repository).toBe(`tuna-os/tunaos-repo/${name}`);
      expect(route.tag).toBe("current");
    }
  });

  it("serves a root file from its own route and nothing else at the root", async () => {
    (env as any).GHCR_ROUTES = JSON.stringify({ "public.gpg": "tuna-os/tunaos-repo/root:current" });
    fakeGhcr("tuna-os/tunaos-repo/root", {
      current: { layers: [layer("public.gpg", "sha256:dd", 3), layer("install.sh", "sha256:ee", 2)] },
    }, { "sha256:dd": "key", "sha256:ee": "sh" });
    const res = await run(request("/public.gpg"));
    expect(res.status).toBe(200);
    expect(await res.text()).toBe("key");
    // install.sh has no route of its own, so it still comes from R2.
    const r2 = await run(request("/install.sh"));
    expect(await r2.text()).not.toBe("sh");
  });

  it("refuses a key that is neither a root file nor a folder", () => {
    expect(() => parseGhcrRoutes({ "a/b.gpg": "tuna-os/tunaos-repo/root:current" })).toThrow();
    expect(() => parseGhcrRoutes({ "": "tuna-os/tunaos-repo/root:current" })).toThrow();
    expect(() => parseGhcrRoutes({ "repo": "tuna-os/tunaos-repo/root:current" })).toThrow();
  });

  it("serves a file from its GHCR layer, with the digest as ETag", async () => {
    fakeGhcr(repo, {
      current: { layers: [layer("repodata/repomd.xml", "sha256:aa", 9), layer("a-1.0-1.el10.x86_64.rpm", "sha256:bb", 3)] },
    }, { "sha256:aa": "<repomd/>", "sha256:bb": "rpm" });
    const res = await run(request("/repo/gnome50-el10/x86_64/repodata/repomd.xml"));
    expect(res.status).toBe(200);
    expect(await res.text()).toBe("<repomd/>");
    expect(res.headers.get("ETag")).toBe('"sha256:aa"');
    expect(res.headers.get("Content-Type")).toBe("application/xml");

    const rpm = await run(request("/repo/gnome50-el10-x86_64/a-1.0-1.el10.x86_64.rpm"));
    expect(rpm.status).toBe(200);
    expect(rpm.headers.get("Content-Type")).toBe("application/x-rpm");
  });

  it("reads every manifest of an index", async () => {
    fakeGhcr(repo, {
      current: { manifests: [{ digest: "sha256:m1" }, { digest: "sha256:m2" }] },
      "sha256:m1": { layers: [layer("repodata/repomd.xml", "sha256:aa", 9)] },
      "sha256:m2": { layers: [layer("z-2.0-1.el10.x86_64.rpm", "sha256:cc", 3)] },
    }, { "sha256:aa": "<repomd/>", "sha256:cc": "rpm" });
    const res = await run(request("/repo/gnome50-el10-x86_64/z-2.0-1.el10.x86_64.rpm"));
    expect(res.status).toBe(200);
    expect(await res.text()).toBe("rpm");
  });

  it("returns 404 for a file the artifact lacks, and never falls back to R2", async () => {
    (env as any).R2_BUCKET = makeFakeBucket({
      "repo/gnome50-el10-x86_64/stale-only-in-r2.rpm": { httpEtag: '"stale"', body: "stale" },
    });
    fakeGhcr(repo, { current: { layers: [layer("repodata/repomd.xml", "sha256:aa", 9)] } }, { "sha256:aa": "<repomd/>" });
    const res = await run(request("/repo/gnome50-el10-x86_64/stale-only-in-r2.rpm"));
    expect(res.status).toBe(404);
  });

  it("returns 404, not R2 content, before the prefix's first publish", async () => {
    (env as any).R2_BUCKET = makeFakeBucket({
      "repo/gnome50-el10-x86_64/repodata/repomd.xml": { httpEtag: '"stale"', body: "stale" },
    });
    fakeGhcr(repo, {}, {});
    const res = await run(request("/repo/gnome50-el10-x86_64/repodata/repomd.xml"));
    expect(res.status).toBe(404);
  });

  it("returns 500, not R2 content, when GHCR fails", async () => {
    (env as any).R2_BUCKET = makeFakeBucket({
      "repo/gnome50-el10-x86_64/repodata/repomd.xml": { httpEtag: '"stale"', body: "stale" },
    });
    fakeGhcr(repo, { current: { layers: [layer("repodata/repomd.xml", "sha256:gone", 9)] } }, {});
    const res = await run(request("/repo/gnome50-el10-x86_64/repodata/repomd.xml"));
    expect(res.status).toBe(500);
  });

  it("still serves unrouted prefixes from R2", async () => {
    const calls = fakeGhcr(repo, {}, {});
    const res = await run(request("/gnome49/10-stream-x86_64/repodata/repomd.xml"));
    expect(res.status).toBe(200);
    expect(calls).toEqual([]);
  });

  it("uses the longest matching prefix", () => {
    const routes = parseGhcrRoutes({ "repo/": "tuna-os/a:x", "repo/el10/": "tuna-os/b:y" });
    expect(routes[0].prefix).toBe("repo/el10/");
  });

  it("rejects a malformed route instead of guessing", () => {
    expect(() => parseGhcrRoutes({ "/repo/": "tuna-os/a:x" })).toThrow();
    expect(() => parseGhcrRoutes({ "repo": "tuna-os/a:x" })).toThrow();
    expect(() => parseGhcrRoutes({ "repo/": "tuna-os/a" })).toThrow();
  });
});
