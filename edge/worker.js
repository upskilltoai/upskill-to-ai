// Serves upskilltoai.ca: forwards every request to the Cloud Run service and
// returns its response. Deliberately thin (docs/tech-stack.md, "Custom
// domain"): no application logic and no dependencies. Everything the site
// does happens in the app; this only changes the address it's reached at.

// The Cloud Run service's own address comes from the Worker's `ORIGIN`
// setting in Cloudflare, not from this file: it stays out of the public repo,
// and a cloud move changes that one setting, not code.

export default {
  async fetch(request, env) {
    const ORIGIN = new URL(env.ORIGIN);
    const visitor = new URL(request.url);

    // The same path and query, sent to the service instead. Building the new
    // request from the incoming one keeps its method, headers, cookies and
    // body; the Host header follows the new address, which is how Cloud Run
    // knows which service is meant. "manual" hands any redirect back to the
    // browser rather than following it here. It's set explicitly because
    // Workers reject redirects by default from 2026-12-22.
    //
    // Start from ORIGIN and set only the path and query, never
    // `new URL(path, ORIGIN)`: that reads a path like "//evil.com/" as another
    // host, and would send the visitor's session cookie there.
    const target = new URL(ORIGIN);
    target.pathname = visitor.pathname;
    target.search = visitor.search;
    const forwarded = new Request(target, request);
    // Tells the app which domain the visitor asked for. Cloud Run is always
    // called at its own address, so without this the app can't tell a visit
    // to upskilltoai.ca from a direct visit to run.app; it marks the direct
    // ones `noindex` (app/middleware.py).
    forwarded.headers.set("X-Forwarded-Host", visitor.host);
    const upstream = await fetch(forwarded, { redirect: "manual" });

    // The app writes redirect addresses using the host it was called on,
    // which is the service's own address. Point those back at the visitor's
    // domain, so nobody lands on run.app.
    const location = upstream.headers.get("Location");
    if (location === null) {
      return upstream;
    }
    const destination = new URL(location, ORIGIN);
    if (destination.host !== ORIGIN.host) {
      return upstream;
    }
    const response = new Response(upstream.body, upstream);
    response.headers.set(
      "Location",
      visitor.origin + destination.pathname + destination.search,
    );
    return response;
  },
};
