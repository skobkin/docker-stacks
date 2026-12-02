# Anubis

This stack runs [Anubis](https://anubis.techaro.lol/) as a shared AI-bot firewall. Anubis sits in front of any Traefik-proxied service and issues a proof-of-work challenge to suspicious clients before they reach the application. It is exposed as a Traefik [`forwardAuth`](https://doc.traefik.io/traefik/reference/routing-configuration/http/middlewares/forwardauth/) middleware called `anubis@file`, so any stack in this repository can opt into bot protection with a one-line `TRAEFIK_ACCESS_POLICY` change.

## How the integration works

The default flow is **in-site**: Anubis is not exposed on a public hostname of its own. The Traefik file-provider config in [`traefik/config/dynamic/anubis.yml.dist`](../traefik/config/dynamic/anubis.yml.dist) defines three objects:

- `anubis@file` — the `forwardAuth` middleware that calls Anubis on the shared `traefik` network at `http://anubis:8923/.within.website/x/cmd/anubis/api/check`.
- `anubis-static@file` — a high-priority (`10000`) router that matches `PathPrefix("/.within.website/")` on `websecure` and serves the Anubis challenge page and its static assets. The Anubis 401 response body is HTML that references same-origin assets under `/.within.website/` (CSS, JS for the PoW solver); this router sends those requests, and the challenge page itself, straight to Anubis. It must outrank every protected stack's router: a stack router would otherwise match the same path, run it through `forwardAuth`, and answer with another redirect instead of the challenge page.
- `anubis@file` (service) — the upstream that both the forwardAuth middleware and the catch-all router talk to.

When a request hits a protected stack, Traefik runs the middlewares in the order they appear in the router's `middlewares:` list. The `forwardAuth` middleware proxies the request to Anubis, which inspects the policy file. If the policy says `ALLOW`, Traefik forwards the original request to the application. If the policy says `CHALLENGE`, Anubis's `api/check` endpoint behaviour depends on `PUBLIC_URL`. With `PUBLIC_URL` set, the endpoint returns HTTP 302 to `<PUBLIC_URL>/.within.website/?redir=...` and Traefik follows the redirect through the `anubis-static` catch-all, which serves the Anubis challenge page and its same-origin static assets. With `PUBLIC_URL` unset, the endpoint returns HTTP 401 with a 22-byte `Authorization required` body, and the user is stuck on a bare 401 with no path to the challenge page — this is the failure mode that the `PUBLIC_URL` env var exists to avoid. See the "Required env vars" section below.

The challenge HTML uses **relative URLs** for its form `action=` and asset references. The browser resolves them to the protected host the user is actually on (`forgejo.example.com`, `woodpecker.example.com`, etc.), so a single Anubis instance works for an arbitrary number of protected hosts without per-host config. Each protected host is its own origin from the cookie's perspective, which means the user solves the challenge once per host. This is by design: it keeps the cookie scoped to a single origin and avoids any cross-host trust surface.

Middleware order matters: ALL middlewares in the list run on every request. The existing `default-access@file` middleware in this repo is an `ipAllowList`; when it returns 403, Traefik short-circuits the request and Anubis never sees it. Anubis only ever sees requests that pass the `ipAllowList`. A request from a client in the allow list still goes through both Anubis and the application — there is no implicit "LAN clients skip the challenge" behaviour. The Anubis policy file is the only place to express that kind of exemption.

## Quick start

```shell
cp .env.dist .env
cp config/policy.yml.dist config/policy.yml
nano -w .env
docker compose up -d
```

The default `.env` requires `PUBLIC_URL` (and `COOKIE_DOMAIN` + `REDIRECT_DOMAINS` for multi-subdomain deployments). See the "Required env vars" section below for the full list and the consequences of leaving them unset. After `docker compose up -d`, Anubis is reachable on the shared `traefik` network as `anubis:8923` and on `127.0.0.1:8923` on the host for direct verification and debugging.

## Required env vars

The default in-site flow is not zero-config. Three Anubis container env vars are required to make the challenge work end-to-end; one more is required only for the `traefik_exposed` cross-origin variant. They are commented out in `.env.dist` so operators see them when editing the file, but they are not optional.

### Always required (in-site and cross-origin flows)

- `PUBLIC_URL` — the absolute origin the Anubis challenge page is served from. The Anubis container uses it to build the form `action=` URL and the success redirect target. In a single-host in-site deployment, this is the protected application's public origin. In a cross-origin deployment, this is the `anubis.example.com` origin. **Without `PUBLIC_URL` the api/check endpoint returns a 22-byte 401 body for every CHALLENGE and the browser is stuck on a bare 401.** Set it to the public origin (scheme + host, no trailing slash), for example `https://app.example.com` or `https://anubis.example.com`.
- `COOKIE_DOMAIN` — scopes the Anubis cookie across subdomains. A leading dot means the cookie is shared across all subdomains of the parent domain, for example `.example.com` covers `app.example.com` and `ci.example.com`. Required whenever Anubis protects more than one subdomain of the same registrable domain. Without it, the cookie is scoped to a single origin and the user has to re-solve the challenge on every other subdomain.
- `REDIRECT_DOMAINS` — security allowlist for the post-challenge redirect. After a successful challenge, Anubis only redirects the browser to a hostname that appears in this list. **Without it, Anubis behaves as an open redirector and can be abused for phishing.** Must list every public hostname Anubis protects, comma-separated, for example `app.example.com,ci.example.com,woodpecker.example.com`.

### Only required for the `traefik_exposed` cross-origin variant

- `TRAEFIK_HOST` — the public hostname Anubis itself is reachable on, for example `anubis.example.com`. Traefik issues a Let's Encrypt certificate for this host. Has no default in `compose.features.yml`; an unset value produces a Traefik router configuration error rather than a silently broken deployment.

These are documented in the `compose.features.yml` comments and the "Using the `traefik_exposed` variant" section below. The diagnostic context (why the 22-byte body happens, what `status_codes` actually controls) is in the basic-memory note `docker-stacks/anubis/anubis-v1-25-gist`.

## Enabling Anubis on a Traefik-proxied stack

Anubis is shared by every stack that uses the shared Traefik. The forwardAuth middleware that calls Anubis lives in the Traefik file-provider config and is only loaded when the operator copies the template into the live file-provider path:

1. Copy `traefik/config/dynamic/anubis.yml.dist` to `traefik/config/dynamic/anubis.yml` in the Traefik stack.
2. Make sure the Anubis stack is running on the same external `traefik` network as the Traefik stack.
3. In the target stack's `.env`, append `anubis@file` to the existing `TRAEFIK_ACCESS_POLICY`:

    ```dotenv
    # Default for private-by-default or public-by-default stacks.
    TRAEFIK_ACCESS_POLICY=default-access@file,anubis@file
    # Use this form for selectively-public stacks.
    # TRAEFIK_ACCESS_POLICY=public-access@file,anubis@file
    ```

4. Recreate the target stack:

    ```shell
    docker compose up -d
    ```

Stacks that already use `TRAEFIK_ACCESS_POLICY=public-auth-access@file` for Authelia can stack Anubis on top of it in the same comma-separated list:

```dotenv
TRAEFIK_ACCESS_POLICY=public-auth-access@file,anubis@file
```

The order in the list is the order the middlewares run, and all of them run on every request that reaches the router. `default-access@file` is an `ipAllowList`; when it returns 403, Anubis is never consulted. For requests that pass the allow list, Anubis runs next and either allows the request through or returns 401 with the challenge page.

## Excluding paths from Anubis (per stack)

The Anubis instance is shared, so path exemptions are expressed as policy-file rules that match the request's host against the protected stack's `TRAEFIK_HOST`. Behind the Traefik `forwardAuth` middleware Anubis evaluates the *auth request*: `path` is restored from `X-Forwarded-Uri` (the default `TARGET=" "` enables this "subrequest mode"), but `host` is the auth address (`anubis:8923`) and `method` is always `GET`. Match the original host with `headers["X-Forwarded-Host"]` and the original method with `headers["X-Forwarded-Method"]` instead. A rule written with `host == "..."` never matches. To exempt a path for a specific stack:

1. Find the stack's `TRAEFIK_HOST` from its `.env` (for example `forgejo.example.com`) and the path prefixes you want to exempt (for example `/api/webhooks` and `/.well-known/acme-challenge`).
2. Edit `config/policy.yml` and add a rule under `bots:`, **above** the `import: (data)/meta/default-config.yaml` line (place it under the `Per-stack exemptions` block) so the exemption takes precedence over the bundled default:

    ```yaml
    bots:
      - name: forgejo-webhooks-exempt
        expression:
          all:
            - 'headers["X-Forwarded-Host"].matches("^forgejo\\.example\\.com(?::443)?$")'
            - path.startsWith("/api/webhooks")
        action: ALLOW
      - import: (data)/meta/default-config.yaml
    ```

    To exempt multiple path prefixes for the same host, add more `path.startsWith(...)` clauses under the `all:` block, or split the rule into two `action: ALLOW` rules. Only ALLOW and DENY rules may be keyed on host or path; a CHALLENGE rule must key on the client (see "Forgejo open collaboration paths" below).

3. Reload the policy by recreating the Anubis container. Anubis reads the policy file only at start, and editing a bind-mounted file does not change the service definition, so a plain `docker compose up -d` leaves the running container (and its old policy) in place:

    ```shell
    docker compose up -d --force-recreate
    ```

4. Verify with `curl`:

    ```shell
    curl -I https://forgejo.example.com/api/webhooks
    ```

    The response should come from the application, not the Anubis challenge page. A request that the policy challenges on the same host (for example `curl -I https://forgejo.example.com/explore` with the bundled policy) should still return the Anubis challenge redirect, which proves the exemption is scoped to the chosen paths only.

Common exemption patterns:

- Webhook receivers (`/api/webhooks`, `/hooks`) for GitHub, Stripe, or other third-party callbacks.
- ACME HTTP-01 challenges (`/.well-known/acme-challenge`) so Let's Encrypt validation does not get challenged.
- Health-check endpoints (`/healthz`, `/readyz`) for uptime monitors that do not solve challenges.
- Matrix federation endpoints (`/_matrix/federation/*`) for server-to-server traffic.

The Anubis policy expression language supports more conditions than `host ==` and `path.startsWith(...)`. See the [Anubis policy expressions documentation](https://anubis.techaro.lol/docs/admin/policy/expressions/) for the full reference, including `path_regex`, `user_agent_regex`, `remote_address`, and nested `any`/`all`/`not` blocks.

## Forgejo open collaboration paths and AI assistants

The bundled `config/policy.yml.dist` opens Forgejo's collaboration surfaces — repo home, user profiles, issues, pull requests (conversation and commit list), releases, release feeds, wiki (including subpaths: threads, attachments, release downloads, wiki pages) — to **every client except known bad actors**, plus the static assets and avatars those pages need (`/assets/`, `/avatars/`, `/repo-avatars/`, `/user/avatar/`). "Known bad actors" is the DENY block evaluated *before* the open rule: the upstream pathological-bot and AI-crawler lists plus the local internet-wide-scanner, abusive-cloud-scraper, extra-AI-scraper, exploit-path, and CF-Worker denies. Anonymous browsers and unknown bots can read the open pages without solving a proof-of-work.

Not open, so still behind the generic challenge: `/explore`; the account and admin flows (`/user/login`, `/user/sign_up`, `/user/forgot_password`, `/admin`, `/org/create`, `/repo/create`, `/notifications`, `/login/...`); paths whose first segment starts with a dot (this keeps Anubis' own `/.within.website/` challenge page out of the open rule); the expensive source/history routes (`src`, `raw`, `blame`, `commits`, `commit`, `compare`, `archive`, `activity`, `graph`); pull request diffs and patches (`pulls/N/files`, `pulls/N.diff`, `pulls/N.patch`, `pulls/N/commits/<sha>`). Images embedded in a README or wiki are served from `raw/` and `media/`, so anonymous visitors who have not solved a challenge see them as broken until they do.

Anubis rules are first-match-wins with terminal actions, so the rule order is load-bearing. The contract, top to bottom:

1. `forgejo-api` — machine API access. It also defines the `&forgejo-host` YAML anchor reused by every other Forgejo rule, so the hostname is changed in one place.
2. `(data)/crawlers/_allow-good.yaml`, the Gatus and Go-client allows, and `(data)/common/keep-internet-working.yaml` — good crawlers, infrastructure clients and the public routes (`robots.txt`, `/.well-known/*`, favicon, sitemap). They stay above the deny block so clients the deny rules catch can still read `robots.txt` and the well-known routes.
3. The known-bad DENY block, plus a local CHALLENGE for `Custom-AsyncHttpClient` (upstream only adds a weight for it, which the terminal ALLOW rules below would otherwise skip).
4. User-directed AI assistants, above `ai-block-aggressive` because upstream `clients/ai.yaml` denies those user agents and its header comment recommends per-deployment positive entries:
    - `ChatGPT-User`, `Perplexity-User` and `MistralAI-User` use the upstream entries that require both the user agent and the vendor's published source ranges, so they cannot be spoofed. They are allowed on every host and path behind this Anubis, as upstream intends. These files exist in Anubis v1.28.2; an older image that lacks them fails to start.
    - `Claude-User` publishes no source ranges, so a local rule allows it on the Forgejo open paths only, for `GET`/`HEAD`. The token is spoofable, but it sits below the scanner, exploit-path and cloud-IP denies, and spoofing it only skips the AI user-agent denies on pages the open rule already serves to every browser.
5. `(data)/meta/ai-block-aggressive.yaml` — AI training crawlers and indexers stay denied everywhere.
6. `gotosocial-activitypub-and-api` — below the deny block on purpose, so scanners and AI crawlers stay denied there too.
7. `forgejo-open-static` and `forgejo-open-collab` — the open ALLOW rules. The latter excludes the reserved paths above with separate negated expressions (`&forgejo-not-reserved`, `&forgejo-not-expensive-pr`) because the RE2 engine Anubis uses has no negative lookahead; the Claude-User rule reuses the same anchors.
8. The generic UA-based CHALLENGE rules and the thresholds.

**Why there is no path-keyed challenge rule.** Anubis only accepts a solved challenge when the rule that matches the solve request (path = the original URL) is the rule that matched when the challenge page was issued (path = `/.within.website/`). A CHALLENGE rule keyed on host or path matches at the first point but not the second, so the browser solves the challenge and Anubis answers 403 at `/pass-challenge`. CHALLENGE rules must therefore key on the client itself (user agent, IP, headers); ALLOW and DENY rules may key on anything. Expensive Forgejo routes are consequently challenged by the generic browser and HTTP-library rules rather than by Forgejo-specific rules. To make them harder, raise the difficulty of the `generic-browser` rule, or uncomment the DENY-based emergency rule in the policy.

**Host and method matching.** Forgejo and GoToSocial rules read `headers["X-Forwarded-Host"]` rather than `host` (see "Excluding paths from Anubis"), and Traefik overwrites client-supplied `X-Forwarded-*` headers unless the entrypoint trusts the sender. If Traefik sits behind another proxy or CDN that you trust, that proxy must overwrite them too. `X-Forwarded-Method` exists only on forwardAuth checks, so rules that read it guard with `"X-Forwarded-Method" in headers`.

**Known limitations.**

- Header-based upstream rules (Cloudflare Workers/kitesurf `Cf-*`, `Sec-Ch-Ua` for Lightpanda, and the local `cloudflare-workers` rule) only work if the header is added to `authRequestHeaders` in `traefik/config/dynamic/anubis.yml`; the shipped template forwards a fixed list that does not include them.
- Assistant web fetchers that send a plain browser user agent (for example Claude's web fetch) pass on the open paths as any browser would; the primary agent path remains the Forgejo API and MCP, already allowed by `forgejo-api`. To add an assistant token later (GLM, MiniMax, and Kimi publish none at the time of writing; `ChatGLM-Spider` is a training scraper and is denied by `extra-ai-scrapers`), add it to the `forgejo-claude-user` rule's `userAgent.matches(...)`, or import an upstream entry if the vendor publishes source ranges.

Federation: the enabled `gotosocial-activitypub-and-api` rule exempts the GoToSocial host's ActivityPub and Mastodon-API endpoints from all challenges — server-to-server senders use arbitrary HTTP-library user agents (`curl`, `undici`, `okhttp`) that the generic rules would otherwise challenge. It covers the Mastodon API, `/oauth/token` and `/oauth/revoke` (browser OAuth pages such as `/oauth/authorize` stay behind the normal challenge), actors (`/users/{name}`) with their inbox, outbox, collections, `main-key` and statuses, the shared inbox, nodeinfo, custom emoji and the media fileserver. Forgejo needs no equivalent rule: its ActivityPub surface lives under `/api/` (covered by `forgejo-api`) and its WebFinger under `/.well-known/` (covered sitewide by `keep-internet-working`).

## Customization recommendations

- **Tune challenge difficulty.** The `DIFFICULTY` environment variable (4 by default) controls the proof-of-work cost. Increase it to slow down scrapers further; decrease it when legitimate users complain about slow challenges. See the [Anubis configuration documentation](https://anubis.techaro.lol/docs/).
- **Use the policy file for known-good bots.** The default `policy.yml.dist` already allows Kagi (search engine) and Gatus (status checker) by user-agent. To allow other known-good bots, uptime monitors, or RSS readers, add `user_agent_regex` matches with `action: ALLOW` near the top of the policy file. See the [Anubis policy documentation](https://anubis.techaro.lol/docs/admin/policy/).
- **The bundled default already denies the common DDoS source clouds.** The Anubis project's `_deny-pathological.yaml` (imported by the default-config in this dist) ships flat `remote_addresses` lists for Alibaba Cloud (AS45102) and Huawei Cloud (AS136907), so the deny fires without a Thoth subscription. The dist inherits this deny for free. If your backend or a trusted partner is hosted on one of those networks, add an explicit `ALLOW` rule above the default-config import for the affected ranges. To ban additional networks, use the `iplist2rule` workflow documented in the dist's header comment.
- **Allowlist trusted subnets.** Office, VPN, or monitoring subnets can be exempt from the challenge entirely by adding a `default-access@file` `ipAllowList` rule in the Anubis policy, or by combining Anubis with the existing `default-access@file` middleware (which already runs first when `TRAEFIK_ACCESS_POLICY=default-access@file,anubis@file`).
- **Pin the image tag for reproducibility.** The default `IMAGE_TAG=latest` rolls forward. Set a specific version in `.env` if you want reproducible builds.
- **Watch the Anubis logs.** Anubis logs challenge decisions to stdout. Increase the log retention by raising `LOG_MAX_FILE` or `LOG_MAX_SIZE` in `.env` when investigating.
- **Forward only the headers Anubis needs.** The included `anubis.yml.dist` forwards the same set of request headers as the Authelia forwardAuth middleware. Do not forward `Authorization`; Anubis does not consume it and leaking it can interfere with Traefik's normal auth handling.

## Verifying the setup

After the Anubis stack is up and the Traefik file-provider config is in place, check the wiring:

```shell
# Anubis forwardAuth endpoint is reachable from the host (returns 401).
curl -I http://127.0.0.1:8923/.within.website/x/cmd/anubis/api/check
# A protected stack returns the Anubis challenge instead of the application
# for a path the policy challenges (/explore with the bundled policy).
curl -I https://forgejo.example.com/explore
# A path exempt in policy.yml returns the application response.
curl -I https://forgejo.example.com/api/webhooks

# (traefik_exposed only) The Anubis challenge is served from the
# Anubis host's own origin rather than the protected host's origin.
curl -I https://anubis.example.com/
```

## Using the `traefik_exposed` variant (cross-origin / separate-host)

The default in-site flow is sufficient for the vast majority of deployments. The `traefik_exposed` compose variant exposes Anubis on a public hostname of its own (for example `anubis.example.com`), serves the challenge page from that origin, and redirects the browser back to the protected host on success. Use it when the protected applications sit on hostnames that are not suitable as the challenge origin (different registrable domain, no way to share cookies across origins, or you simply prefer a clean separation between the bot firewall and the apps it fronts).

### When to use it

- The protected applications span multiple registrable domains and you want a single Anubis cookie domain that scopes cleanly across them.
- You want the challenge served from a recognisable origin (`anubis.example.com`) rather than the application origin.
- You are willing to maintain a `REDIRECT_DOMAINS` allowlist of every public hostname Anubis protects.

If the protected applications all share a single registrable domain and the in-site cookie behaviour is fine, the default in-site flow is simpler and has a smaller security surface (no open-redirector allowlist to maintain).

### How the wiring works

The `traefik_exposed` service block in `compose.features.yml` adds the standard 7-label Traefik set to the Anubis container. The new host router (priority inherited from `Host(\`${TRAEFIK_HOST}\`)`) handles every path on the Anubis host except `/.within.website/*`, which the high-priority `anubis-static` router in `traefik/config/dynamic/anubis.yml.dist` sends to the same Anubis service anyway. The same router serves the in-site flow's challenge page and assets on the protected hosts. No change to it is required.

The Anubis image, the `anubis@file` forwardAuth middleware, the policy file, and the `anubis-static` catch-all are unchanged. The only thing the new variant adds is the host router and the `TRAEFIK_HOST` env var that wires up the cross-origin challenge.

### Variables you must set (cross-origin specific)

| Variable | Purpose | Example |
|---|---|---|
| `COMPOSE_VARIANT` | Selects the variant block in `compose.features.yml`. | `traefik_exposed` |
| `TRAEFIK_HOST` | Public hostname Anubis itself is reachable on. Has no default; Traefik fails to start the router if unset. | `anubis.example.com` |

`PUBLIC_URL`, `COOKIE_DOMAIN`, and `REDIRECT_DOMAINS` are also required — see the "Required env vars" section above. `TRAEFIK_NETWORK` and `TRAEFIK_ENTRYPOINTS` keep their existing defaults (`traefik` and `websecure`).

### `TRAEFIK_ACCESS_POLICY` for the new router

The `default-access@file` middleware in this repo is whatever is uncommented in `traefik/config/dynamic/default-access.yml.dist` — either a private `ipAllowList` (LAN ranges you trust) or a public `ipAllowList` (`0.0.0.0/0`, `::/0`). For a public Anubis challenge host you almost certainly want the **public** variant of `default-access` active in that file, or a different middleware (e.g. `public-access@file`). A private `default-access` on the Anubis router would 403 every browser before the challenge can run. This is the most common footgun when adopting `traefik_exposed` — check the active variant of `default-access` in your Traefik dynamic config before flipping the Anubis variant on.

### DNS and certificates

Create an A/AAAA record for `TRAEFIK_HOST` pointing at the Traefik instance, the same way you would for any other stack. Traefik's `websecure` entrypoint will issue a Let's Encrypt certificate for the new host using the entrypoint's default certresolver; no per-host TLS labels are needed (and adding them would conflict with the entrypoint default per the repo's Traefik conventions).

### Risks specific to this variant

- **Open redirector surface.** A misconfigured `REDIRECT_DOMAINS` (empty, or missing a host) makes the Anubis challenge a phishing redirector. The `REDIRECT_DOMAINS` line in `.env.dist` is intentionally commented to force operators to think about it.
- **Cookie scope.** A too-broad `COOKIE_DOMAIN` (for example `.com`) would share the Anubis cookie across unrelated properties you may own. Use the narrowest scope that covers every protected hostname.
- **`TRAEFIK_ACCESS_POLICY` footgun.** A private `default-access` on the Anubis router 403s every browser before the challenge can run. Check which variant of `default-access` is active in your Traefik dynamic config.
- **Reverse-proxy loops.** Do not add `anubis@file` (the forwardAuth middleware) to the Anubis host router's middleware list. Anubis would forwardAuth against itself. The `traefik_exposed` service block deliberately omits it.

Tracking issue: <https://git.skobk.in/skobkin/docker-stacks/issues/333>.

## References

- [Anubis project home](https://anubis.techaro.lol/)
- [Anubis Traefik integration](https://anubis.techaro.lol/docs/admin/environments/traefik/)
- [Anubis policy reference](https://anubis.techaro.lol/docs/admin/policy/)
- [Anubis policy expressions](https://anubis.techaro.lol/docs/admin/policy/expressions/)
- [Traefik forwardAuth middleware](https://doc.traefik.io/traefik/reference/routing-configuration/http/middlewares/forwardauth/)
