// Service worker for static hosts that cannot send headers: it adds the three that make the page
// cross-origin isolated, so SharedArrayBuffer works. Registered through ../coi-sw.js, because a service
// worker only controls the folder its script sits in.

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (event) => {
  const request = event.request;
  // Chrome throws on this combination.
  if (request.cache === "only-if-cached" && request.mode !== "same-origin") return;
  event.respondWith(
    fetch(request).then((response) => {
      // Opaque responses cannot be rewritten.
      if (response.status === 0) return response;
      const headers = new Headers(response.headers);
      headers.set("Cross-Origin-Opener-Policy", "same-origin");
      headers.set("Cross-Origin-Embedder-Policy", "require-corp");
      const sameOrigin = new URL(response.url || request.url).origin === self.location.origin;
      headers.set("Cross-Origin-Resource-Policy", sameOrigin ? "same-origin" : "cross-origin");
      return new Response(response.body, { status: response.status, statusText: response.statusText, headers });
    }),
  );
});
