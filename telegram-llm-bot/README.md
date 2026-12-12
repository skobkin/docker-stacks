# Telegram LLM bot

[Telegram LLM bot](https://git.skobk.in/skobkin/telegram-ollama-reply-bot) is a Telegram bot which uses an OpenAI-compatible LLM backend to participate in discussions, summarize text, describe and generate images, use tools, and manage reminders.

## Prerequisites

By default, the container uses only the stack's default Docker network.

Set `COMPOSE_VARIANT=ai_tools` when the bot needs to reach repo-local LLM backends such as `llama-swap` or `ollama` on the shared `ai-tools` network. Create the network as documented in the [ai-tools](../_docs/ai_tools_network.md) guide.

Set `COMPOSE_VARIANT=proxy` when the bot needs the external `proxy` network. Create the network as documented in the [proxy](../_docs/proxy_network.md) guide.

Set `COMPOSE_VARIANT=ai_tools_proxy` when both external networks are needed.

Each of these has a Traefik counterpart (`traefik`, `traefik_ai_tools`, `traefik_proxy`, `traefik_ai_tools_proxy`) for the web admin UI, see below.

When using the repo-local llama-swap stack, set `LLM__BACKENDS__OPENAI_COMPAT__BASE_URL=http://llama-swap:8080/v1`.
When using the repo-local Ollama stack directly, set `LLM__BACKENDS__OPENAI_COMPAT__BASE_URL=http://ollama:11434/v1`.

## Data directory and container user

The bot stores settings, prompts, reminders and statistics in SQLite under `HOST_DATA_DIR` (`./data` by default).

Since 0.35.0 the container runs as `10001:10001` (`PUID`/`PGID`), so the data directory must be writable by that user:

```shell
sudo chown -R 10001:10001 ./data
```

Otherwise the bot stops at boot with `persistent store is not writable`. Setting `PUID=0` and `PGID=0` keeps running as root, with a warning at every start.

## Admin and runtime settings

Set `BOT__ADMIN_IDS` to your Telegram user ID: models and most runtime settings (timeouts, history, search providers, image recognition, log level) are no longer environment variables. After the first start, send `/admin` to the bot in a DM and select the generation model in 🌍 Global settings ▸ 🤖 Models; the bot cannot reply until one is selected. The upstream [README](https://git.skobk.in/skobkin/telegram-ollama-reply-bot/src/branch/main/README.md#runtime-settings) lists where each former variable lives now.

## Web admin UI via Traefik

The bot can serve a web admin UI next to the Telegram `/admin` menu. Admins sign in with Telegram and must be listed in `BOT__ADMIN_IDS`.

1. Create the external `traefik` network as documented in the [traefik network](../_docs/traefik_network.md) guide and see [common Traefik usage](../_docs/traefik.md).
2. Pick a `traefik*` variant in `.env` and set `TRAEFIK_HOST`. These variants make the bot listen on `:8080`, add a Docker health check and publish no host port.
3. Choose `TRAEFIK_ACCESS_POLICY`:
   - `default-access@file` (default): the Traefik stack's default policy;
   - `default-access@file,public-auth-access@file`: the same, plus Authelia forward auth. It needs the [authelia](../authelia/README.md) stack and `traefik/config/dynamic/public-access.yml`.

   The UI has its own sign-in, sessions and CSRF checks, so Authelia is an extra layer, not a requirement. The sign-in callback is opened by the admin's browser, so no forward-auth exception is needed.
4. In @BotFather, open the bot's Login Widget settings and add `https://<TRAEFIK_HOST>/auth/callback` to Redirect URIs; it must match exactly. Trusted Origins can stay empty, as the bot exchanges the sign-in code from the server. Keep the signing algorithm at its default, `RS256`: the bot refuses ID tokens signed with any other. Copy the Client Secret shown there.
5. Set `WEB__ENABLED=true`, `WEB__PUBLIC_URL=https://<TRAEFIK_HOST>` and `WEB__OIDC__CLIENT_SECRET`. With the UI enabled, the bot refuses to start when the URL or the secret is missing.
6. Set `WEB__TRUSTED_PROXIES` to the `traefik` network subnet (comma-separated if there are several) so failed sign-ins are rate limited per client and not shared by everyone behind Traefik:

   ```shell
   docker network inspect traefik -f '{{range $i, $c := .IPAM.Config}}{{if $i}},{{end}}{{$c.Subnet}}{{end}}'
   ```

   Any container on that network can pick its own rate-limit key, so this only fits a network shared with trusted stacks.
7. Recreate the stack and open `https://<TRAEFIK_HOST>`.

Both the admin's browser and the bot must reach `oauth.telegram.org`; with a `proxy` variant the bot uses `HTTPS_PROXY` for it. Sessions are kept in memory and end when the bot restarts.

For general setup instructions, please refer to the [root README](../README.md).
