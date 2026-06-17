# Docker Stacks Port Documentation

This document tracks all exposed ports across Docker stacks to prevent conflicts during deployment.

## All Exposed Ports

| Stack                   | Service           | Default Host Port   | Container Port | Is HTTP | Protocol | Notes                               |
|-------------------------|-------------------|---------------------|----------------|---------|----------|-------------------------------------|
| amdgputop-web           | amdgputop-web     | 8399                | 8080           | ✅       | TCP      | AMD GPU telemetry UI                |
| anubis                  | anubis            | 8923                | 8923           | ✅       | TCP      | AI-bot firewall forwardAuth, localhost-bound |
| ark-server              | server            | 7777                | 7777           | ❌       | TCP/UDP  | Game server                         |
| ark-server              | server            | varies              | varies         | ❌       | TCP/UDP  | Query/RCON ports                    |
| authelia                | authelia          | 9091                | 9091           | ✅       | TCP      | SSO portal and forward-auth API     |
| beszel                  | beszel            | 8391                | 8090           | ✅       | TCP      | Monitoring hub web UI               |
| BookLore                | booklore          | 6060                | 6060           | ✅       | TCP      | Book collection manager               |
| bookwyrm                | bookwyrm-web      | 8430                | 8000           | ✅       | TCP      | Social reading platform              |
| bookwyrm                | bookwyrm-flower   | 8440                | 8888           | ✅       | TCP      | Celery monitor, localhost-bound      |
| beszel-agent            | beszel-agent      | disabled by default | 45876          | ❌       | TCP      | Enable by setting DISABLE_SSH=false |
| bifrost                 | bifrost           | 8422                | 8080           | ✅       | TCP      | LLM gateway UI/APIs, localhost-bound (no port in the Traefik variant) |
| castopod                | castopod          | 8393                | 8000           | ✅       | TCP      | Podcast hosting                     |
| continuwuity            | continuwuity      | 6167                | 6167           | ✅       | TCP      | Matrix homeserver                   |
| matrix-calls            | livekit           | 7880                | 7880           | ✅       | TCP      | LiveKit HTTP/API, localhost-bound   |
| matrix-calls            | livekit           | 7881                | 7881           | ❌       | TCP      | LiveKit ICE over TCP                |
| matrix-calls            | livekit           | 50100-50200         | 50100-50200    | ❌       | UDP      | LiveKit ICE media transport         |
| matrix-calls            | lk-jwt-service    | 8411                | 8411           | ✅       | TCP      | MatrixRTC JWT service, localhost-bound |
| econumo                 | econumo           | 8421                | 80             | ✅       | TCP      | Personal finance, localhost-bound (no port in Traefik variants) |
| element-web             | element-web       | varies              | 80             | ✅       | TCP      | Matrix client                       |
| emby                    | emby              | 8096                | 8096           | ✅       | TCP      | Media server                        |
| esphome                 | esphome           | 6052                | 6052           | ✅       | TCP      | ESP device builder                  |
| faster-whisper          | faster-whisper    | 10300               | 10300          | ✅       | TCP      | Speech-to-text API                  |
| firefly-iii             | firefly-iii       | 8392                | 8080           | ✅       | TCP      | Personal finance                    |
| folding-at-home         | foldingathome     | 7396                | 7396           | ✅       | TCP      | Distributed computing               |
| forgejo                 | forgejo           | 3000                | 3000           | ✅       | TCP      | Git hosting                         |
| forgejo                 | server            | 222                 | 22             | ❌       | TCP      | SSH Git access                      |
| mcp-basic-memory        | mcp-basic-memory | 8415                | 8000           | ✅       | TCP      | Basic Memory MCP HTTP endpoint, localhost-bound |
| mcp-forgejo             | mcp-forgejo       | 8412                | 8080           | ✅       | TCP      | Forgejo MCP HTTP endpoint, localhost-bound |
| mcp-mastodon            | mcp-mastodon      | 8416                | 8080           | ✅       | TCP      | Mastodon MCP HTTP endpoint, localhost-bound |
| mcp-miniflux            | mcp-miniflux      | 8417                | 8080           | ✅       | TCP      | Miniflux MCP HTTP endpoint, localhost-bound |
| mcp-obscura             | mcp-obscura       | 8413                | 3000           | ✅       | TCP      | Obscura MCP HTTP endpoint, localhost-bound |
| frigate                 | frigate           | 8971                | 8971           | ✅       | TCP      | Authenticated UI/API                |
| frigate                 | frigate           | 8554                | 8554           | ❌       | TCP      | RTSP restream                       |
| frigate                 | frigate           | 8555                | 8555           | ❌       | TCP      | WebRTC signaling/two-way talk       |
| frigate                 | frigate           | 8555                | 8555           | ❌       | UDP      | WebRTC media transport              |
| gatus                   | gatus             | 8080                | 8080           | ✅       | TCP      | Status page                         |
| gotosocial              | gotosocial        | 8080                | 8080           | ✅       | TCP      | Mastodon-compatible                 |
| hedgedoc                | hedgedoc          | 8394                | 8394           | ✅       | TCP      | Collaborative editor                |
| hermes                  | hermes            | 8410                | 9119           | ✅       | TCP      | Authenticated dashboard             |
| hermes                  | hermes            | 8642                | 8642           | ✅       | TCP      | API server, disabled unless API variant is selected |
| hindsight               | hindsight         | 8419                | 8888           | ✅       | TCP      | Memory API and MCP, localhost-bound |
| hindsight               | hindsight         | 8418                | 9999           | ✅       | TCP      | Control Plane UI, localhost-bound   |
| home-assistant          | homeassistant     | *host mode*         | *host mode*    | ✅       | -        | IoT hub                             |
| i2pd                    | i2pd              | 7070                | 7070           | ✅       | TCP      | Web interface                       |
| i2pd                    | i2pd              | 4444                | 4444           | ❌       | TCP      | HTTP proxy                          |
| i2pd                    | i2pd              | 4447                | 4447           | ❌       | TCP      | SOCKS proxy                         |
| i2pd                    | i2pd              | 7656                | 7656           | ❌       | TCP      | SAM bridge                          |
| i2pd                    | i2pd              | 7654                | 7654           | ❌       | TCP      | I2CP server                         |
| i2pd                    | i2pd              | 7650                | 7650           | ❌       | TCP      | I2P control                         |
| immich                  | immich-server     | 2283                | 2283           | ✅       | TCP      | Photo management                    |
| inbucket                | inbucket          | 8389                | 9000           | ✅       | TCP      | Email testing                       |
| inbucket                | inbucket          | 8389                | 2500           | ❌       | TCP      | SMTP server                         |
| inbucket                | inbucket          | 8389                | 1100           | ❌       | TCP      | POP3 server                         |
| ip-detect               | ip-detect         | 8396                | 8080           | ✅       | TCP      | IP address resolver                 |
| invokeai                | invokeai          | 9090                | 9090           | ✅       | TCP      | Stable Diffusion UI                 |
| Jellyfin                | jellyfin          | 8096                | 8096           | ✅       | TCP      | Media server, localhost-bound       |
| kf2-server              | kf2-server        | 8080                | 8080           | ✅       | TCP      | Web admin                           |
| kf2-server              | kf2-server        | 7777                | 7777           | ❌       | UDP      | Game port                           |
| kf2-server              | kf2-server        | 20560               | 20560          | ❌       | UDP      | Query port                          |
| kf2-server              | kf2-server        | 27015               | 27015          | ❌       | UDP      | Steam port                          |
| lanquiry                | lanquiry          | 8420                | 8080           | ✅       | TCP      | LAN inventory monitor, localhost-bound; host variants bind 127.0.0.1:8420 directly |
| lidarr                  | lidarr            | varies              | 8686           | ✅       | TCP      | Music management                    |
| llama-swap              | llama-swap        | 8011                | 8080           | ✅       | TCP      | OpenAI-compatible model router      |
| luanti                  | luanti            | 30000               | 30000          | ❌       | UDP      | Game server (Luanti protocol)       |
| magnetico-web           | magnetico-web     | 8080                | 8080           | ✅       | TCP      | Torrent search UI/API, localhost-bound (no port in Traefik variants) |
| magnetico-web           | magnetico-ingest  | 8081                | 8081           | ✅       | TCP      | Crawler ingest API, localhost-bound (no port in Traefik variants) |
| magnetico-web-crawler   | magnetico-web-crawler | 64879           | 64879          | ❌       | UDP      | DHT crawler, public                 |
| mariadb                 | mariadb           | 3306                | 3306           | ❌       | TCP      | Shared MariaDB server               |
| marinara                | marinara          | 7860                | 7860           | ✅       | TCP      | AI chat/roleplay frontend, localhost-bound (no port in the Traefik variant) |
| mastodon-fe-gts         | masto-fe          | 8398                | 80             | ✅       | TCP      | Mastodon frontend                   |
| meshtastic-web          | meshtastic-web    | 8397                | 8080           | ✅       | TCP      | LoRa mesh UI                        |
| meshmap-lite            | meshmap-lite      | 8401                | 8080           | ✅       | TCP      | Meshtastic map/chat UI              |
| metacubexd              | metacubexd        | 8404                | 80             | ✅       | TCP      | Mihomo web dashboard                |
| mihomo                  | mihomo            | 1050                | 1050           | ❌       | TCP      | SOCKS proxy, matches v2fly defaults |
| mihomo                  | mihomo            | 1080                | 1080           | ❌       | TCP      | HTTP proxy, matches v2fly defaults  |
| mihomo                  | mihomo            | 12345               | 12345          | ❌       | TCP/UDP  | TProxy, matches v2fly defaults      |
| mihomo                  | mihomo            | 9092                | 9090           | ✅       | TCP      | Mihomo controller API               |
| miniflux                | miniflux          | 8390                | 8080           | ✅       | TCP      | Minimalist RSS reader               |
| minimax-openai-image-proxy | minimax-openai-image-proxy | 8407     | 8080           | ✅       | TCP      | OpenAI-compatible image-generation proxy |
| mosquitto               | mosquitto         | 1883                | 1883           | ❌       | TCP      | MQTT broker                         |
| mosquitto               | mosquitto         | 1884                | 1884           | ❌       | TCP      | WebSocket                           |
| mox                     | mox               | *host mode*         | *host mode*    | ✅       | -        | Mail server (host network)          |
| murmur                  | murmur            | 64738               | 64738          | ❌       | TCP/UDP  | Voice chat                          |
| ntfy                    | ntfy              | 8405                | 8080           | ✅       | TCP      | Notification service web UI/API     |
| ollama                  | ollama            | 11434               | 11434          | ✅       | TCP      | AI API server                       |
| openhands               | openhands         | 3000                | 3000           | ✅       | TCP      | AI coding assistant                 |
| open-webui              | webui             | 8010                | 8080           | ✅       | TCP      | AI chat interface                   |
| openwebrxplus           | openwebrxplus     | 8402                | 8073           | ✅       | TCP      | WebSDR receiver UI                  |
| owncast                 | owncast           | varies              | 8080           | ✅       | TCP      | Live streaming                      |
| phanpy                  | phanpy            | 8403                | 80             | ✅       | TCP      | Static Phanpy web UI                |
| piper                   | piper             | 10200               | 10200          | ✅       | TCP      | Text-to-speech                      |
| portainer               | portainer         | 9000                | 9000           | ✅       | TCP      | Docker management                   |
| proxy-socks5            | proxy             | 2080                | 1080           | ❌       | TCP      | SOCKS5 proxy                        |
| qbittorrent             | qbittorrent       | 8090                | varies         | ✅       | TCP      | Torrent client web UI               |
| qbittorrent             | qbittorrent       | 6881                | 6881           | ❌       | TCP/UDP  | BitTorrent                          |
| radarr                  | radarr            | 7878                | 7878           | ✅       | TCP      | Movie management                    |
| redis                   | redis             | 6379                | 6379           | ❌       | TCP      | Database                            |
| remark42                | remark            | 8388                | 8080           | ✅       | TCP      | Comment engine                      |
| restreamer              | restreamer        | 8406                | 8080           | ✅       | TCP      | Local web UI                        |
| restreamer              | restreamer        | 1935                | 1935           | ❌       | TCP      | RTMP ingest                         |
| restreamer              | restreamer        | 6000                | 6000           | ❌       | UDP      | SRT ingest                          |
| samba                   | samba             | *host mode*         | *host mode*    | ❌       | TCP      | SMB/CIFS over host networking (TCP 445) |
| sish                    | sish              | 8395                | 8395           | ✅       | TCP      | HTTP tunneling                      |
| sish                    | sish              | 2222                | 2222           | ❌       | TCP      | SSH tunneling                       |
| sonarr                  | sonarr            | 8989                | 8989           | ✅       | TCP      | TV show management                  |
| speedtest               | speedtest         | 8888                | 8080           | ✅       | TCP      | LibreSpeed web speed test           |
| synapse                 | synapse           | 8008                | 8008           | ✅       | TCP      | Matrix server                       |
| syncthing               | syncthing         | 8384                | 8384           | ✅       | TCP      | File sync UI                        |
| syncthing               | syncthing         | 22000               | 22000          | ❌       | TCP/UDP  | File sync                           |
| syncthing               | syncthing         | 21027               | 21027          | ❌       | UDP      | Discovery                           |
| tor-obfs4-bridge        | tor               | varies              | varies         | ❌       | TCP      | Tor bridge                          |
| traefik                 | traefik           | 80                  | 80             | ✅       | TCP      | HTTP entrypoint / ACME HTTP-01      |
| traefik                 | traefik           | 443                 | 443            | ✅       | TCP      | HTTPS entrypoint / dashboard        |
| traefik                 | traefik           | 443                 | 443            | ✅       | UDP      | HTTP/3 on HTTPS entrypoint          |
| traefik                 | traefik           | 8448                | 8448           | ✅       | TCP      | Matrix federation entrypoint        |
| traefik                 | traefik           | 9443                | 9443           | ✅       | TCP      | Shared gRPC-over-HTTPS entrypoint   |
| tor-privoxy             | tor               | 8118                | 8118           | ❌       | TCP      | HTTP proxy                          |
| tor-privoxy             | tor               | 9050                | 9050           | ❌       | TCP      | SOCKS proxy                         |
| tor-privoxy             | tor               | 9040                | 9040           | ❌       | TCP      | Transparent proxy                   |
| tor-privoxy             | tor               | 5353                | 5353           | ❌       | TCP      | DNS                                 |
| transmission            | transmission      | 9091                | 9091           | ✅       | TCP      | Torrent client                      |
| transmission            | transmission      | 51413               | 51413          | ❌       | TCP/UDP  | BitTorrent                          |
| woodpecker              | woodpecker-server | 8400                | 8000           | ✅       | TCP      | CI web UI                           |
| woodpecker              | woodpecker-server | 9400                | 9000           | ❌       | TCP      | gRPC endpoint for agents            |
| webhook-tester          | webhook-tester    | 8414                | 8080           | ✅       | TCP      | Webhook testing                     |
| zerotier-one            | zerotier-one      | *host mode*         | *host mode*    | ❌       | UDP/TCP  | ZeroTier control/API, UDP 9993      |

## Notes for Stack Creators

1. **Check this file** before assigning default ports to new stacks
2. **Use environment variables** for all port configurations
3. **Default to localhost binding** (`127.0.0.1`) for security
4. **Update this file** when creating or modifying stacks
5. **Test for conflicts** before deploying multiple stacks

## Quick Conflict Check

Before starting multiple stacks, verify no port conflicts exist:

```bash
# Check currently used ports
docker ps --format "table {{.Names}}\t{{.Ports}}"

# Check if port is in use
netstat -tulpn | grep :PORT_NUMBER
```
