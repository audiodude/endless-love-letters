# cf-password-gate

Cloudflare Worker that puts a cookie-based password login in front of
`endless-love-letters.com` and `www.endless-love-letters.com`.

## How it works

The Worker runs on Cloudflare's edge in front of the Railway origin via
two zone routes (`endless-love-letters.com/*` and
`www.endless-love-letters.com/*`).

Per request:

0. Plain `http://` → 302 to `https://`. `POST /api/ingest` (the Gmail
   sync) → proxied without a login; the Flask app checks its token.
1. Check for a valid `elg_auth` cookie (HMAC-signed with `COOKIE_SECRET`,
   30-day expiry).
2. **POST + no valid cookie** → treat as login attempt: read the
   `password` form field, compare to `GATE_PASSWORD` in constant time.
   Limited to about 5 attempts per minute per IP (429 after that).
   - Match → set `elg_auth` cookie (HttpOnly, Secure, SameSite=Lax,
     30-day Max-Age) and 303-redirect to the form's `next` field
     (defaults to `/`; other origins are ignored).
   - No match → re-render the login form with a 401 and an error.
3. **Cookie valid** → proxies the request to the Railway origin with an
   `X-Origin-Secret` header. The Flask app returns 403 without it, so
   the gate can't be skipped by connecting to Railway directly.
4. **Otherwise** → render the login form (200). The form posts to `/`
   and carries the originally-requested path in a hidden `next` field.

There's no separate login URL. The form posts to `/`; the Worker
disambiguates by looking at method + cookie state.

### Smoke

```sh
# Login form
curl -s https://endless-love-letters.com/ | grep '<title>'

# Wrong password
curl -s -o /dev/null -w '%{http_code}\n' -X POST -d 'password=nope' https://endless-love-letters.com/   # 401

# Right password
curl -i -X POST --data-urlencode "password=$GATE_PASSWORD" -d 'next=/' https://endless-love-letters.com/   # 303 + Set-Cookie: elg_auth=...
```

## Secrets

Set on the deployed Worker (Workers & Pages → endless-love-letters-gate
→ Settings → Variables, or via API):
- `GATE_PASSWORD` — the shared password. Never write it in this repo's
  tracked files; a copy is in the gitignored `.env` at the project root.
- `ORIGIN_SECRET` — must match the `ORIGIN_SECRET` variable on the Railway
  `web` service. If they differ, the whole site returns 403.
- `COOKIE_SECRET` — random hex string used to sign cookies. Rotating
  this invalidates all existing sessions.

## How to toggle the gate

### Disable temporarily (keep script + secrets)
Delete the two zone routes; traffic flows straight through to Railway:

```sh
source ~/.secrets
ZONE=31657fc4adc78f2aa873b14169c5e32f
for id in $(curl -s "https://api.cloudflare.com/client/v4/zones/$ZONE/workers/routes" \
    -H "Authorization: Bearer $CF_API_TOKEN" | jq -r '.result[] | select(.script=="endless-love-letters-gate") | .id'); do
  curl -s -X DELETE "https://api.cloudflare.com/client/v4/zones/$ZONE/workers/routes/$id" \
    -H "Authorization: Bearer $CF_API_TOKEN" | jq '.success'
done
```

### Re-enable
```sh
source ~/.secrets
ZONE=31657fc4adc78f2aa873b14169c5e32f
SCRIPT=endless-love-letters-gate
for pat in 'endless-love-letters.com/*' 'www.endless-love-letters.com/*'; do
  curl -s -X POST "https://api.cloudflare.com/client/v4/zones/$ZONE/workers/routes" \
    -H "Authorization: Bearer $CF_API_TOKEN" -H "Content-Type: application/json" \
    --data "{\"pattern\":\"$pat\",\"script\":\"$SCRIPT\"}" | jq '{pattern: .result.pattern, success}'
done
```

### Rotate the password
```sh
source ~/.secrets
ACCOUNT=059181f68081f9c0fb55c5c77a969c11
SCRIPT=endless-love-letters-gate
curl -s -X PUT "https://api.cloudflare.com/client/v4/accounts/$ACCOUNT/workers/scripts/$SCRIPT/secrets" \
  -H "Authorization: Bearer $CF_API_TOKEN" -H "Content-Type: application/json" \
  --data '{"name":"GATE_PASSWORD","text":"NEW_PASSWORD","type":"secret_text"}' | jq
```

Existing sessions are unaffected. To force every visitor to log in
again, rotate `COOKIE_SECRET` the same way.

### Redeploy after editing `src/worker.js`
```sh
source ~/.secrets
cd cf-password-gate
CLOUDFLARE_API_TOKEN=$CF_API_TOKEN npx wrangler@4 deploy
```

### Tear down completely
```sh
source ~/.secrets
ACCOUNT=059181f68081f9c0fb55c5c77a969c11
SCRIPT=endless-love-letters-gate
# (delete routes first — see "Disable temporarily")
curl -s -X DELETE "https://api.cloudflare.com/client/v4/accounts/$ACCOUNT/workers/scripts/$SCRIPT" \
  -H "Authorization: Bearer $CF_API_TOKEN" | jq
```

## Token permissions

Deploys require a Cloudflare API token with:
- Account · Workers Scripts · **Edit**
- Zone · Workers Routes · **Edit** (on the `endless-love-letters.com` zone)

Read alone is not enough — the upload needs Edit on Workers Scripts.
