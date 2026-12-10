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

The shipped policy needs Anubis v1.27.0 or newer (tested with v1.28.2); an older image lacks files it imports and fails to start.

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

The Anubis instance is shared, so path exemptions are expressed as policy-file rules that match the request's host against the protected stack's `TRAEFIK_HOST`. Behind the Traefik `forwardAuth` middleware Anubis evaluates the *auth request*: `path` is restored from `X-Forwarded-Uri` (the default `TARGET=" "` enables this "subrequest mode"), but `host` is the auth address (`anubis:8923`) and `method` is always `GET`. Match the original host with `headers["X-Forwarded-Host"]` and the original method with `headers["X-Forwarded-Method"]` instead. A rule written with `host == "..."` never matches.

`X-Forwarded-Host` is the `Host` header exactly as the client sent it, while Traefik's `Host()` rule ignores letter case, any port, one trailing dot and brackets. Match it with the pattern below and change only the hostname. A stricter pattern lets a request for `FORGEJO.example.com` or `forgejo.example.com.` reach the application while skipping your rule, which for a DENY rule is a bypass.

```text
(?i)^\\[?forgejo\\.example\\.com\\.?\\]?(?::[^:]*)?$
```

To exempt a path for a specific stack:

1. Find the stack's `TRAEFIK_HOST` from its `.env` (for example `forgejo.example.com`) and the path prefixes you want to exempt (for example `/api/webhooks` and `/.well-known/acme-challenge`).
2. Edit `config/policy.yml` and add a rule under `bots:` in the "Per-host / per-service machine endpoint bypasses" block. That is below the abusive-network denies (so the exemption does not reopen your service to them) and above the AI, generic-browser and HTTP-library rules:

    ```yaml
    bots:
      - name: forgejo-webhooks-exempt
        expression:
          all:
            - 'headers["X-Forwarded-Host"].matches("(?i)^\\[?forgejo\\.example\\.com\\.?\\]?(?::[^:]*)?$")'
            - path.startsWith("/api/webhooks")
        action: ALLOW
    ```

    To exempt multiple path prefixes for the same host, add more `path.startsWith(...)` clauses under the `all:` block, or split the rule into two `action: ALLOW` rules. Only ALLOW and DENY rules may be keyed on host or path; a CHALLENGE rule must key on the client (see "Forgejo access policy" below).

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

## Forgejo access policy

The goal of the Forgejo rules in `config/policy.yml.dist` is to keep aggressive crawlers, particularly from abusive cloud networks, from exhausting the server. Keeping content away from LLM training is not a goal in itself.

| Client | Collaboration pages | Source, history, diffs, `/explore/code` | Archives | `/explore`, login, account pages | API |
|---|---|---|---|---|---|
| Alibaba and Huawei Cloud ranges, scanners, listed crawlers | 403 | 403 | 403 | 403 | 403 |
| Good search crawlers, including Common Crawl | allow | allow | allow | allow | allow |
| `ChatGPT-User`, `Perplexity-User`, `MistralAI-User` from published ranges, `GET`/`HEAD` | allow | allow | 403 | 403 | allow |
| `Claude-User`, `GET`/`HEAD` | allow | 403 | 403 | 403 | allow |
| Other AI crawlers and agents | 403 | 403 | 403 | 403 | allow |
| Browsers | allow | challenge | challenge | challenge | allow |
| `curl`, `python-requests`, `okhttp` and similar | allow | 403 | 403 | challenge | allow |
| Unrecognised User-Agents, `Go-http-client`, Gatus | allow | 403 | 403 | allow | allow |

Collaboration pages are the repository home, profiles, issues, pull requests (conversation and commit list), releases, release and tag feeds, wiki, plus the static assets and avatars they need and the requests they send without loading a page (comment preview, star and watch, topics, the issue reference search, notification and stopwatch polling). Git over HTTP (`info/refs`, `git-upload-pack`, `git-receive-pack`, LFS), release downloads and the package registry are not affected by the expensive-route rule.

Rules are first-match-wins, so the order is load-bearing:

1. Good crawlers, then `robots.txt` and the other well-known routes.
2. **Abusive networks and crawlers** (Alibaba and Huawei Cloud source ranges, Lyrenth, scanners, a short list of crawler tokens). These precede every other ALLOW, including the API.
3. `forgejo-api`: `/api/` and the OAuth endpoints that clients call without a browser. Anonymous access stays possible. No credential is required, and an `Authorization` header earns no trust: Traefik does not pass it to Anubis. This rule also defines the `&forgejo-host` YAML anchor.
4. The remaining known-bad denies. Exploit paths whose name could also be a Forgejo user or organisation (`solr`, `cgi-bin`, `vendor/phpunit` and the like) are denied on every host but Forgejo; `.env`, `.git` and `_profiler` everywhere.
5. User-directed AI assistants, then `ai-block-aggressive`.
6. `gotosocial-activitypub-and-api` and the optional `bookwyrm-*` rules, then the `cloudflare-workers` deny, which sits below them so that federating servers running on Workers still get through.
7. `forgejo-open-static`, `forgejo-open-collab` and `forgejo-open-page-requests`. The last one covers writes inside a repository (except on the expensive routes) and a few `GET` endpoints the page scripts call.
8. `forgejo-expensive-non-browsers`: anything still unmatched on a source, history, diff or archive route is denied unless its User-Agent looks like a browser.
9. Gatus and `Go-http-client`, then the generic challenge rules and thresholds.

Replace **every** `git\\.domain\\.tld` in the live policy: the anchor in `forgejo-api` and the copies in `forgejo-assistants-scope` and `exploit-paths-outside-forgejo`.

### AI assistants

Access differs by whether a client can be **verified**, not by vendor preference. ChatGPT, Perplexity and Mistral publish the source ranges their user-directed fetchers use. Anubis allows them only when User-Agent and address both match, so a crawler cannot borrow the name. They get Forgejo collaboration and source browsing, read-only. The upstream range lists ship inside the Anubis image (present in v1.28.2), so an outdated image fails closed: the assistant is denied.

Anthropic publishes no ranges for `Claude-User`, so anyone can send that name. It gets the collaboration pages only, which every client may read anyway. To add another vendor's token, append it to `forgejo-claude-user`; import an upstream entry instead if the vendor publishes ranges, and add its token to `forgejo-assistants-scope`.

Local coding agents are not restricted by these rules when they work through Git or the API, including Forgejo MCP.

### Expensive routes and automation

Denied rather than challenged, because Anubis only accepts a solved challenge when the rule matching the solve request is the rule that matched when the page was issued. A rule keyed on host or path cannot satisfy that, so CHALLENGE rules must key on the client (User-Agent, IP, headers). ALLOW and DENY rules may key on anything.

This blocks tools that download raw files or archives over the **web** routes with a non-browser User-Agent: install scripts using `curl` or `wget`, build tools fetching `/archive/...`, link previews of source files. Options:

- use the API (`/api/v1/repos/{owner}/{repo}/raw/{path}` and `.../archive/{ref}`);
- uncomment `forgejo-trusted-automation` and list the source addresses of your runners or build hosts.

`go get` of a module is unaffected unless a package directory in its path is named like one of those routes (for example `search`).

### Known limitations

- Anything not on the abusive list can use the API, including to read source. The [rate limit](#rate-limiting-expensive-forgejo-routes) is the only load control there.
- Collaboration pages are open to distributed crawlers with ordinary or unknown User-Agents.
- A browser-like User-Agent gets a proof-of-work, which a determined crawler can solve.
- Branch and file history feeds (`/rss/branch/...`, `/atom/branch/...`) stay reachable for feed readers.
- Only Alibaba and Huawei Cloud are blocked by address. Tencent Cloud is available as a commented import.
- Unrecognised User-Agents still reach `/explore` (except code search) and the login pages.
- `abusive-cloud-vendor-agents` does not match a bare `Huawei`, so that Huawei phones are not blocked. A Huawei Cloud client outside the listed ranges is only caught by name if it says `HuaweiCloud`.
- Anubis refuses to build a challenge for some unusual `Host` spellings, such as a trailing dot or an explicit port, and answers 400 `Redirect domain not allowed`. Nothing is let through; a browser using such an address has to switch to the normal one.
- Images embedded in a README or wiki are served from `raw/` and `media/`, so anonymous browsers see them as broken until they have solved a challenge, and `curl`-like clients cannot fetch them.
- Requests sent by Cloudflare Workers (`CF-Worker` header) are denied everywhere except the Forgejo API, the GoToSocial federation and API paths, the BookWyrm federation paths and form posts when those optional rules are enabled, and the well-known routes. If a Worker on a Cloudflare-proxied site forwards visitors to a protected host, they are denied too: remove the `cloudflare-workers` rule or allow that case above it.
- Assistant fetchers that send a plain browser User-Agent are treated as browsers.
- Writes inside a repository (any method but `GET`/`HEAD`, outside the expensive routes) skip the challenge for every client not denied, so that comment preview, star and watch keep working for a signed-in user whose Anubis cookie has expired. Forgejo's own session and CSRF checks are the gate there; an anonymous write gets a redirect to the login page.
- On the Forgejo host, exploit probes such as `/wp-admin/...` or `/cgi-bin/...` are not denied, because a user or organisation may have that name. They get the usual treatment for their path, usually a 404 from Forgejo.

### GoToSocial

`gotosocial-activitypub-and-api` exempts the GoToSocial host's ActivityPub and Mastodon-API endpoints from all challenges, because federation senders use arbitrary HTTP-library User-Agents. It covers the Mastodon API, `/oauth/token` and `/oauth/revoke` (browser OAuth pages such as `/oauth/authorize` stay behind the normal challenge), actors with their inbox, outbox, collections, `main-key` and statuses, the interaction approvals other servers fetch (`accepts`, `authorizations`, like, reply and announce requests), the shared inbox, nodeinfo, custom emoji and the media fileserver. Forgejo needs no equivalent: its ActivityPub surface is under `/api/` and its WebFinger under `/.well-known/`.

### BookWyrm

The optional `bookwyrm-*` rules, commented out in `policy.yml.dist`, do for BookWyrm what upstream's bundled Anubis does: they let ActivityPub requests (inbox delivery, and JSON fetches marked by their `Accept` header), RSS feeds, the web app manifest and form posts through without a challenge. They stay below the deny block, because any client can send that `Accept` header. See [`bookwyrm/README.md`](../bookwyrm/README.md) for enabling them.

## Client addresses and proxies

The cloud-network denies and assistant verification depend on Anubis seeing the real client address. It reads `X-Real-Ip`, which Traefik sets to the connecting address, overwriting whatever an untrusted client sends. `X-Forwarded-Host` and `X-Forwarded-Method` are protected the same way.

If another proxy or CDN sits in front of Traefik and is listed in `forwardedHeaders.trustedIPs`:

- it **must set** `X-Real-IP` to the client address, replacing any value the client sent. Traefik keeps a trusted sender's header as it is, so a proxy that passes it through lets anyone claim to be a verified assistant;
- `X-Forwarded-For` alone is not enough: without `X-Real-IP`, Anubis sees the proxy's address and no address-based rule applies.

A TCP pass-through in front of Traefik (such as the SNI split in [`traefik/NGINX.md`](../traefik/NGINX.md)) hides the client address entirely unless you set up PROXY protocol on both ends.

Rules may only ALLOW based on the headers Traefik controls. The others in `authRequestHeaders` are client-supplied and are used only to deny or add suspicion.

## Rate limiting expensive Forgejo routes

Anubis decides who gets in, not how often. The opt-in `traefik_ratelimit` and `traefik_databases_ratelimit` variants of the [`forgejo`](../forgejo) stack add Traefik limits that also apply to clients Anubis exempts, such as the API, search crawlers and assistants. They are off by default.

```dotenv
# forgejo/.env
COMPOSE_VARIANT=traefik_ratelimit
```

| Routes | Per client address | All clients together |
|---|---|---|
| Web source, history, diffs, archives, code search | 2 requests/s, burst 60 | 32 concurrent |
| API file contents, git objects, commits, compare, archives, searches | 20 requests/s, burst 200 | 64 concurrent |

The all-clients column is one counter for web and one for API, however the client writes the hostname. For this, Traefik sets an `X-Forgejo-Limit-Bucket` header on these requests, replacing any value the client sent.

Git over HTTP, other pages, release downloads and other API calls (including update checks) are not limited. Tune with the `FORGEJO_*` variables in [`forgejo/.env.dist`](../forgejo/.env.dist). The defaults are a starting point, not measured against your hardware: watch for `429` in the Traefik access log.

Trade-offs:

- The per-client limit does little against a crawler spread over many addresses. The concurrency cap does, but while it is full everyone gets `429` on those routes, including you.
- Clients behind one NAT address, such as CI runners, share a bucket.
- Behind a trusted proxy, set `FORGEJO_RATE_IP_DEPTH` or all clients share the proxy's bucket.
- Counters live in each Traefik instance.
- `git clone` over HTTP, which can also be expensive, is deliberately not limited.

The limiter runs after `TRAEFIK_ACCESS_POLICY`, so requests that the allow list or Anubis reject do not use up the limits.

## Customization recommendations

- **Tune challenge difficulty.** The `DIFFICULTY` environment variable (4 by default) controls the proof-of-work cost. Increase it to slow down scrapers further; decrease it when legitimate users complain about slow challenges. See the [Anubis configuration documentation](https://anubis.techaro.lol/docs/).
- **Use the policy file for known-good bots.** The default `policy.yml.dist` already allows Kagi (search engine) and Gatus (status checker) by user-agent. To allow other known-good bots, uptime monitors, or RSS readers, add `user_agent_regex` matches with `action: ALLOW` near the top of the policy file. See the [Anubis policy documentation](https://anubis.techaro.lol/docs/admin/policy/).
- **The bundled default already denies the common DDoS source clouds.** The Anubis project's Alibaba and Huawei Cloud files (imported by this dist) ship flat `remote_addresses` lists for Alibaba Cloud (AS45102) and Huawei Cloud (AS136907), so the deny fires without a Thoth subscription. The dist inherits this deny for free. If your backend or a trusted partner is hosted on one of those networks, add an explicit `ALLOW` rule for its addresses above those imports. To ban additional networks, add a `DENY` rule with `remote_addresses` next to them.
- **Allowlist trusted subnets.** Office, VPN, or monitoring subnets can be exempt from the challenge entirely by adding a `default-access@file` `ipAllowList` rule in the Anubis policy, or by combining Anubis with the existing `default-access@file` middleware (which already runs first when `TRAEFIK_ACCESS_POLICY=default-access@file,anubis@file`).
- **Pin the image tag for reproducibility.** The default `IMAGE_TAG=latest` rolls forward. Set a specific version in `.env` if you want reproducible builds.
- **Watch the Anubis logs.** Anubis logs challenge decisions to stdout. Increase the log retention by raising `LOG_MAX_FILE` or `LOG_MAX_SIZE` in `.env` when investigating.
- **Forward only the headers Anubis needs.** The included `anubis.yml.dist` lists them and says which are trustworthy. Do not forward `Authorization`; Anubis does not consume it and leaking it can interfere with Traefik's normal auth handling.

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

## Regression tests

```shell
./tests/run.sh
```

Runs the shipped policy, Traefik middleware and Forgejo rate-limit labels against real Traefik, Anubis and Forgejo containers: rule order, client address handling and spoofing, alternative `Host` spellings, anonymous API access, a complete OAuth code flow, assistants, abusive networks, exploit paths, forwarded headers, GoToSocial and BookWyrm paths (the BookWyrm rules uncommented in a copy of the policy), the requests open Forgejo pages send, a scripted browser proof-of-work, a real `git clone` and `push`, and the limits, including that each concurrency cap is shared across `Host` spellings. Run it after editing the policy or upgrading Anubis (`TEST_ANUBIS_TAG=v1.x.y ./tests/run.sh`). A request counts as allowed only if the backend gave its real answer for that endpoint, listed in `tests/test_policy.py`.

It needs Docker with Compose, publishes no ports and removes its containers and networks afterwards. Do not run it on a host where a live Traefik reads Docker labels: the test Forgejo uses the real router names, and Traefik drops a router that is defined twice with different rules, which would take the live Forgejo offline for the run. The script stops if it finds another Traefik container; `ALLOW_OTHER_TRAEFIK=1` skips that check for a Traefik whose provider constraints ignore the test containers. While running, it mounts the Docker socket into a read-only socket proxy and creates networks in the documentation ranges `203.0.113.0/24` and `198.51.100.0/24`. It is not part of CI.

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
