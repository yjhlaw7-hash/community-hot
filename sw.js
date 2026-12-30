/* 베스트 이슈 — Service Worker (PWA)
 * - 정적 셸(index.html, manifest, 아이콘 등): 캐시 우선 + 뒤에서 조용히 최신본으로 교체
 * - data/posts.json: 네트워크 우선(항상 최신 목록), 오프라인일 때만 캐시 폴백
 */
const VERSION = "v22-2026-12-30";
const SHELL_CACHE = "community-hot-shell-" + VERSION;
const DATA_CACHE = "community-hot-data-" + VERSION;
const SHELL_FILES = [
  "./",
  "./index.html",
  "./privacy.html",
  "./admin.html",
  "./manifest.json",
  "./icon-192.png",
  "./icon-512.png",
  "./icon-maskable-512.png",
  "./apple-touch-icon.png",
  "./favicon.ico",
  "./favicon-32x32.png",
  "./favicon-16x16.png",
  "./favicon.svg",
  "./og-bestissue.png"
];

function scopeUrl(rel) {
  return new URL(rel, self.location.href).href;
}

function cleanKey(url) {
  const u = new URL(url, self.location.href);
  u.search = "";
  u.hash = "";
  return u.href;
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE)
      .then((cache) => Promise.all(
        SHELL_FILES.map((rel) =>
          cache.add(new Request(scopeUrl(rel), { cache: "reload" })).catch(() => {})
        )
      ))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys
          .filter((k) => k.indexOf("community-hot-") === 0 && k !== SHELL_CACHE && k !== DATA_CACHE)
          .map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

async function networkFirst(req, cacheName) {
  const cache = await caches.open(cacheName);
  const key = cleanKey(req.url);
  try {
    const fresh = await fetch(req, { cache: "no-store" });
    if (fresh && fresh.ok) {
      cache.put(key, fresh.clone()).catch(() => {});
    }
    return fresh;
  } catch (err) {
    const cached = await cache.match(key);
    if (cached) return cached;
    return new Response(JSON.stringify({ items: [], offline: true }), {
      status: 503,
      headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" }
    });
  }
}

async function navigationHandler(req, noStore) {
  const cache = await caches.open(SHELL_CACHE);
  const key = cleanKey(req.url);
  try {
    const fresh = await fetch(req, noStore ? { cache: "no-store" } : undefined);
    if (fresh && fresh.ok) {
      cache.put(key, fresh.clone()).catch(() => {});
    }
    return fresh;
  } catch (err) {
    const cached = (await cache.match(key)) ||
      (await cache.match(scopeUrl("./index.html"))) ||
      (await cache.match(scopeUrl("./")));
    if (cached) return cached;
    return new Response("오프라인 상태예요. 연결되면 다시 열어 주세요.", {
      status: 503,
      headers: { "Content-Type": "text/plain; charset=utf-8" }
    });
  }
}

async function staleWhileRevalidate(req) {
  const cache = await caches.open(SHELL_CACHE);
  const key = cleanKey(req.url);
  const cached = await cache.match(key);
  const network = fetch(req)
    .then((res) => {
      if (res && res.ok) cache.put(key, res.clone()).catch(() => {});
      return res;
    })
    .catch(() => null);
  if (cached) return cached;
  const fresh = await network;
  return fresh || new Response("", { status: 504 });
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.indexOf(new URL("./", self.location.href).pathname) !== 0) return;
  // 무료 도구(/apps/)는 서비스워커 캐시를 거치지 않고 브라우저가 항상 최신 파일을 직접 불러온다
  if (url.pathname === "/apps" || url.pathname.indexOf("/apps/") === 0) return;

  if (/\/data\/posts\.json$/.test(url.pathname)) {
    event.respondWith(networkFirst(req, DATA_CACHE));
    return;
  }
  // admin.html · index.html · privacy.html은 항상 최신본을 보여 주도록 Network-First + no-store
  if (/\/(admin|index|privacy)\.html$/.test(url.pathname)) {
    event.respondWith(navigationHandler(req, true));
    return;
  }
  if (req.mode === "navigate") {
    event.respondWith(navigationHandler(req, false));
    return;
  }
  event.respondWith(staleWhileRevalidate(req));
});
