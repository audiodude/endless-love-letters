const COOKIE_NAME = "elg_auth";
const COOKIE_TTL_SECONDS = 60 * 60 * 24 * 30; // 30 days

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.protocol === "http:") {
      url.protocol = "https:";
      return Response.redirect(url.href, 302);
    }

    // Gmail sync. The app checks its token.
    if (request.method === "POST" && url.pathname === "/api/ingest") {
      return proxyToOrigin(request, env);
    }

    const authed = await hasValidCookie(request, env);

    if (!authed && request.method === "POST") {
      return handleLogin(request, env);
    }

    if (authed) {
      return proxyToOrigin(request, env);
    }

    return loginPage(url, false);
  },
};

// The origin rejects anything without this header, so it can't be reached by
// connecting to Railway directly.
function proxyToOrigin(request, env) {
  const proxied = new Request(request);
  proxied.headers.set("X-Origin-Secret", env.ORIGIN_SECRET);
  return fetch(proxied);
}

async function handleLogin(request, env) {
  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  const { success } = await env.LOGIN_LIMITER.limit({ key: ip });
  if (!success) {
    return new Response("Too many attempts. Try again in a minute.", {
      status: 429,
      headers: { "Retry-After": "60", "Cache-Control": "no-store" },
    });
  }

  const form = await request.formData();
  const submitted = form.get("password") || "";
  if (!timingSafeEqual(String(submitted), env.GATE_PASSWORD)) {
    return loginPage(new URL(request.url), true);
  }
  const cookie = await mintCookie(env.COOKIE_SECRET);
  return new Response(null, {
    status: 303,
    headers: {
      Location: safeNext(form.get("next"), request.url),
      "Set-Cookie":
        `${COOKIE_NAME}=${cookie}; Path=/; HttpOnly; Secure; SameSite=Lax; ` +
        `Max-Age=${COOKIE_TTL_SECONDS}`,
    },
  });
}

// Resolve `next` the way a browser would and only allow our own origin. Returns
// an absolute URL, so a path like `//evil.com` can't be read as another host.
function safeNext(next, base) {
  const { origin } = new URL(base);
  const target = URL.canParse(String(next || "/"), origin)
    ? new URL(String(next || "/"), origin)
    : null;
  return target?.origin === origin ? target.href : `${origin}/`;
}

async function hasValidCookie(request, env) {
  const header = request.headers.get("Cookie") || "";
  const match = header.match(new RegExp(`(?:^|;\\s*)${COOKIE_NAME}=([^;]+)`));
  if (!match) return false;
  return verifyCookie(match[1], env.COOKIE_SECRET);
}

async function mintCookie(secret) {
  const expires = Math.floor(Date.now() / 1000) + COOKIE_TTL_SECONDS;
  const payload = `v1.${expires}`;
  const sig = await hmac(secret, payload);
  return `${payload}.${sig}`;
}

async function verifyCookie(value, secret) {
  const parts = value.split(".");
  if (parts.length !== 3) return false;
  const [v, expStr, sig] = parts;
  if (v !== "v1") return false;
  const exp = parseInt(expStr, 10);
  if (!Number.isFinite(exp) || exp < Math.floor(Date.now() / 1000)) return false;
  const expected = await hmac(secret, `${v}.${expStr}`);
  return timingSafeEqual(sig, expected);
}

async function hmac(secret, data) {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const buf = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(data));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function timingSafeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string") return false;
  if (a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}

function loginPage(url, failed) {
  const next = url.pathname + url.search;
  const body = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>endless love letters</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: system-ui, sans-serif; display: grid; place-items: center;
         min-height: 100vh; margin: 0; background: #fdf6f0; color: #333; }
  form { background: #fff; padding: 2rem 2.25rem; border-radius: 12px;
         box-shadow: 0 4px 24px rgba(0,0,0,0.08); width: min(320px, 90vw); }
  h1 { margin: 0 0 1rem; font-size: 1.25rem; font-weight: 500; }
  input[type=password] { width: 100%; padding: 0.6rem 0.75rem; font-size: 1rem;
         border: 1px solid #ccc; border-radius: 6px; box-sizing: border-box; }
  button { margin-top: 0.75rem; width: 100%; padding: 0.6rem;
         font-size: 1rem; border: 0; border-radius: 6px; background: #c0506b;
         color: #fff; cursor: pointer; }
  button:hover { background: #a8425a; }
  .err { margin-top: 0.75rem; color: #b00020; font-size: 0.9rem; }
</style>
</head>
<body>
<form method="POST" action="/">
  <h1>password required</h1>
  <input type="hidden" name="next" value="${escapeHtml(next)}">
  <input type="password" name="password" autofocus required autocomplete="current-password">
  <button type="submit">enter</button>
  ${failed ? '<div class="err">incorrect password</div>' : ""}
</form>
</body>
</html>`;
  return new Response(body, {
    status: failed ? 401 : 200,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}
