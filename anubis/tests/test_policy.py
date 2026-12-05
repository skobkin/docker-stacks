"""Regression tests for the shipped Anubis policy. Run through ./run.sh.

Every request goes client -> Traefik -> Anubis -> backend. Outcomes:
  allow      the request reached the backend
  deny       Anubis answered 403
  challenge  Anubis redirected to its challenge page
  limited    Traefik answered 429
"""

import base64
import hashlib
import http.client
import json
import re
import ssl
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

GIT, GTS, APP = "git.domain.tld", "gts.domain.tld", "app.domain.tld"
AUTH = "Basic " + base64.b64encode(b"tester:Test-pass-123456").decode()

BROWSER = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
UNKNOWN = "acme-sync/1.0"
CURL = "curl/8.14.1"
GO = "Go-http-client/1.1"
GATUS = "Gatus/1.0"
GITUA = "git/2.47.0"
CLAUDE = "Claude-User (claude-code/2.0; +https://support.anthropic.com/)"
CHATGPT = "Mozilla/5.0 (compatible; ChatGPT-User/1.0; +https://openai.com/bot)"
PERPLEXITY = "Mozilla/5.0 (compatible; Perplexity-User/1.0; +https://perplexity.ai/perplexity-user)"
MISTRAL = "Mozilla/5.0 (compatible; MistralAI-User/1.0; +https://docs.mistral.ai/robots)"
CCBOT = "CCBot/2.0 (https://commoncrawl.org/faq/)"

# Addresses claimed through the trusted "sim" network. Taken from the range
# lists shipped with Anubis v1.28.2; refresh them if an upgrade moves them.
IP_ALIBABA = "8.208.0.10"
IP_HUAWEI = "1.178.32.10"
IP_OPENAI = "13.65.138.113"
IP_PERPLEXITY = "44.208.221.197"
IP_MISTRAL = "20.240.160.161"
IP_CCBOT = "3.41.188.33"
IP_OTHER = "93.184.216.34"

ctx = ssl._create_unverified_context()
passed = 0
failures = []


def request(path, ua, host=GIT, method="GET", net="public", ip=None, headers=None, body=None):
    if ip:  # only the sim network is trusted to say who it is
        net = "sim"
    h = {"Host": host}
    if ua is not None:
        h["User-Agent"] = ua
    if ip:
        h["X-Real-Ip"] = ip
        h["X-Forwarded-For"] = ip
    h.update(headers or {})
    conn = http.client.HTTPSConnection("tf-" + net, 443, context=ctx, timeout=30)
    try:
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in h.items():
            conn.putheader(k, v)
        if body is not None:
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        r = conn.getresponse()
        return r.status, dict(r.getheaders()), r.read()
    finally:
        conn.close()


def outcome(status, headers):
    if status in (302, 307) and "/.within.website/" in headers.get("Location", ""):
        return "challenge"
    if status == 403:
        return "deny"
    if status == 429:
        return "limited"
    if status >= 500 or status == 401:
        return "error-%d" % status
    return "allow"


def check(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
    else:
        failures.append("%s: %s" % (name, detail))


def expect(group, want, path, ua, **kw):
    status, headers, _ = request(path, ua, **kw)
    got = outcome(status, headers)
    extra = " ".join("%s=%s" % (k, v) for k, v in kw.items() if k != "body")
    check(group, got == want, "%s %r %s: want %s, got %s (%d)" % (path, ua, extra, want, got, status))


def expect_passed_anubis(group, path, ua, **kw):
    """For endpoints where the backend itself answers 401."""
    status, headers, _ = request(path, ua, **kw)
    got = outcome(status, headers)
    check(group, got in ("allow", "error-401"), "%s %r: %s (%d)" % (path, ua, got, status))


def api(method, path, payload=None):
    return request(path, "setup/1.0", method=method, body=json.dumps(payload).encode() if payload else None,
                   headers={"Authorization": AUTH, "Content-Type": "application/json"})


def setup():
    status, _, body = api("POST", "/api/v1/user/repos", {"name": "demo", "auto_init": True, "default_branch": "main"})
    assert status in (201, 409), (status, body)
    api("POST", "/api/v1/repos/tester/demo/issues", {"title": "first issue", "body": "hello"})
    _, _, body = api("GET", "/api/v1/repos/tester/demo/commits?limit=1")
    return json.loads(body)[0]["sha"]


def access_table_tests():
    """The "Forgejo access policy" table in ../README.md, cell by cell."""
    columns = ["/tester/demo", "/tester/demo/src/branch/main", "/tester/demo/archive/main.tar.gz",
               "/explore/repos", "/user/login", "/api/v1/version"]
    a, d, c = "allow", "deny", "challenge"
    rows = [
        ("abusive network", BROWSER, IP_ALIBABA, [d, d, d, d, d, d]),
        ("good crawler", CCBOT, IP_CCBOT, [a, a, a, a, a, a]),
        ("verified assistant", CHATGPT, IP_OPENAI, [a, a, d, d, d, a]),
        ("claude-user", CLAUDE, None, [a, d, d, d, d, a]),
        ("other ai crawler", "Mozilla/5.0 (compatible; GPTBot/1.2; +https://openai.com/gptbot)", IP_OTHER,
         [d, d, d, d, d, a]),
        ("browser", BROWSER, None, [a, c, c, c, c, a]),
        ("curl", CURL, None, [a, d, d, c, c, a]),
        ("python-requests", "python-requests/2.32", None, [a, d, d, c, c, a]),
        ("okhttp", "okhttp/4.12", None, [a, d, d, c, c, a]),
        ("unrecognised", UNKNOWN, None, [a, d, d, a, a, a]),
        ("go client", GO, None, [a, d, d, a, a, a]),
        ("gatus", GATUS, None, [a, d, d, a, a, a]),
    ]
    for name, ua, ip, wanted in rows:
        for path, want in zip(columns, wanted):
            expect("table " + name, want, path, ua, ip=ip)


def policy_tests(sha):
    open_paths = ["/", "/tester", "/tester/demo", "/tester/demo/issues", "/tester/demo/issues/1",
                  "/tester/demo/pulls", "/tester/demo/releases", "/tester/demo.rss"]
    source = ["/tester/demo/src/branch/main", "/tester/demo/raw/branch/main/README.md",
              "/tester/demo/media/branch/main/README.md", "/tester/demo/blame/branch/main/README.md",
              "/tester/demo/render/branch/main/README.md",
              "/tester/demo/find/branch/main", "/tester/demo/search?q=demo", "/explore/code?q=demo",
              "/tester/demo/commits/branch/main", "/tester/demo/commit/" + sha,
              "/tester/demo/compare/main...main", "/tester/demo/graph", "/tester/demo/activity",
              "/tester/demo/pulls/1.diff", "/tester/demo/pulls/1.patch", "/tester/demo/pulls/1/files"]
    archive = ["/tester/demo/archive/main.tar.gz"]
    # Spellings Forgejo serves as the same files.
    evasions = ["//tester/demo/raw/branch/main/README.md", "/tester//demo//raw/branch/main/README.md",
                "/tester/demo/%72aw/branch/main/README.md", "/tester/demo/issues/../raw/branch/main/README.md",
                "/tester/demo/issues/%2e%2e/raw/branch/main/README.md", "/./tester/demo/raw/branch/main/README.md",
                "/api/../tester/demo/raw/branch/main/README.md", "/tester/demo.git/raw/branch/main/README.md",
                "/tester/demo/raw/branch/main/README.md/", "//tester/demo/pulls//1/files"]

    # --- anonymous API access ---
    api_paths = ["/api/v1/version", "/api/forgejo/v1/version", "/api/v1/repos/tester/demo",
                 "/api/v1/repos/tester/demo/releases", "/api/v1/repos/tester/demo/raw/README.md",
                 "/api/v1/repos/tester/demo/archive/main.tar.gz"]
    for path in api_paths:
        for ua in (CURL, "python-requests/2.32", "okhttp/4.12", GO, UNKNOWN, BROWSER, CLAUDE, None):
            expect("api-anonymous", "allow", path, ua)
        expect("api-private-client", "allow", path, CURL, net="private")
    expect("api-huawei-handset", "allow", "/api/v1/version", "Dalvik/2.1.0 (Linux; Android 10; HUAWEI)")
    for method, path in (("POST", "/login/oauth/access_token"), ("GET", "/login/oauth/userinfo"),
                         ("GET", "/login/oauth/keys"), ("POST", "/login/oauth/introspect")):
        expect_passed_anubis("oauth", path, "okhttp/4.12", method=method)

    # --- abusive networks and crawlers beat every allow ---
    for ip in (IP_ALIBABA, IP_HUAWEI):
        for path, ua in (("/api/v1/version", CURL), ("/tester/demo", BROWSER), ("/tester/demo/src/branch/main", BROWSER),
                         ("/tester/demo", GO), ("/tester/demo", GATUS), ("/tester/demo", CHATGPT),
                         ("/tester/demo", CLAUDE), ("/tester/demo.git/info/refs?service=git-upload-pack", GITUA)):
            expect("abusive-network", "deny", path, ua, ip=ip)
        expect("abusive-network-gts", "deny", "/api/v1/instance", CURL, ip=ip, host=GTS)
        expect("abusive-network-robots", "allow", "/robots.txt", CURL, ip=ip)
    for ua in ("sqlmap/1.8", "Mozilla/5.0 (compatible; Bytespider)", "Mozilla/5.0 (compatible; SemrushBot/7~bl)"):
        expect("abusive-agent-api", "deny", "/api/v1/version", ua)
        expect("abusive-agent-web", "deny", "/tester/demo", ua)
    expect("vendor-agent-web", "deny", "/tester/demo", "AliyunSecBot")

    # --- open pages ---
    for path in open_paths:
        for ua in (BROWSER, CURL, UNKNOWN, CLAUDE, GO, GATUS):
            expect("open", "allow", path, ua)

    # --- expensive routes ---
    for path in source + archive:
        # "" and None: upstream's no-User-Agent rule denies them first
        for ua in (UNKNOWN, CURL, GO, GATUS, "okhttp/4.12", "", None):
            expect("expensive-non-browser", "deny", path, ua)
        expect("expensive-browser", "challenge", path, BROWSER)
        expect("expensive-claude", "deny", path, CLAUDE)
        expect("expensive-good-crawler", "allow", path, CCBOT, ip=IP_CCBOT)
    for path in evasions:
        for ua in (UNKNOWN, CURL, GO, CLAUDE):
            expect("evasion", "deny", path, ua)
    expect("authorization-is-not-trust", "deny", "/tester/demo/src/branch/main", UNKNOWN,
           headers={"Authorization": "token 0123456789abcdef"})
    expect("spoofed-ccbot", "deny", "/tester/demo/src/branch/main", CCBOT)

    # --- things the expensive rule must not touch ---
    for path, ua in (("/tester/demo.git/info/refs?service=git-upload-pack", GITUA),
                     ("/tester/demo/info/refs?service=git-upload-pack", GO),
                     ("/tester/demo/releases/download/v1/src", UNKNOWN),
                     ("/v2/tester/search/manifests/latest", "docker/28.0"),
                     ("/tester/demo?go-get=1", GO),
                     ("/assets/css/index.css", UNKNOWN)):
        expect_passed_anubis("not-expensive", path, ua)

    # --- verifiable assistants: Forgejo, read-only, collaboration + source ---
    for ua, ip in ((CHATGPT, IP_OPENAI), (PERPLEXITY, IP_PERPLEXITY), (MISTRAL, IP_MISTRAL)):
        for path in open_paths + source:
            if path.startswith("/explore"):
                expect("assistant-explore", "deny", path, ua, ip=ip)
            else:
                expect("assistant-read", "allow", path, ua, ip=ip)
        expect("assistant-head", "allow", "/tester/demo/src/branch/main", ua, ip=ip, method="HEAD")
        expect("assistant-avatar", "allow", "/user/avatar/tester/64", ua, ip=ip)
        for path in archive + ["//tester/demo//archive/main.zip", "/explore/repos", "/user/login",
                               "/user/sign_up", "/admin", "/repo/create", "/notifications"]:
            expect("assistant-out-of-scope", "deny", path, ua, ip=ip)
        for method in ("POST", "PUT", "DELETE"):
            expect("assistant-write", "deny", "/tester/demo/issues", ua, ip=ip, method=method)
        expect("assistant-other-host", "deny", "/", ua, ip=ip, host=APP)
        expect("assistant-gts", "deny", "/users/someone", ua, ip=ip, host=GTS)
        # same User-Agent from an address outside the published ranges
        for path in ("/tester/demo", "/tester/demo/src/branch/main"):
            expect("assistant-unverified", "deny", path, ua, ip=IP_OTHER)

    # --- Claude-User stays limited ---
    expect("claude-head", "allow", "/tester/demo/issues/1", CLAUDE, method="HEAD")
    expect("claude-write", "deny", "/tester/demo/issues", CLAUDE, method="POST")
    expect("claude-explore", "deny", "/explore/repos", CLAUDE)

    # --- real client address ---
    claim = {"X-Real-Ip": IP_OPENAI, "X-Forwarded-For": IP_OPENAI}
    expect("spoof-vendor-ip", "deny", "/tester/demo/src/branch/main", CHATGPT, headers=claim)
    expect("spoof-vendor-ip-private", "deny", "/tester/demo/src/branch/main", CHATGPT, net="private", headers=claim)
    expect("spoof-abusive-ip-ignored", "allow", "/api/v1/version", CURL, headers={"X-Real-Ip": IP_ALIBABA})
    expect("spoof-forwarded-host", "deny", "/tester/demo/src/branch/main", UNKNOWN,
           headers={"X-Forwarded-Host": APP})
    # Documented limitation: from a trusted proxy only X-Real-Ip counts.
    expect("proxy-xff-alone-is-ignored", "allow", "/api/v1/version", CURL, net="sim",
           headers={"X-Forwarded-For": IP_ALIBABA})

    # --- forwarded headers ---
    expect("header-lightpanda", "deny", "/tester/demo", BROWSER, headers={"Sec-Ch-Ua": '"Lightpanda";v="1"'})
    expect("header-cf-worker", "deny", "/tester/demo", BROWSER, headers={"CF-Worker": "x.example"})
    expect("header-cf-worker-api", "allow", "/api/v1/version", CURL, headers={"CF-Worker": "x.example"})
    expect("header-cf-ray-not-forwarded", "allow", "/tester/demo.git/HEAD", GITUA,
           headers={"Cf-Ray": "1", "Cf-Visitor": "{}", "Cdn-Loop": "cloudflare"})

    # --- GoToSocial and unrelated services ---
    for method, path in (("GET", "/api/v1/instance"), ("GET", "/users/someone"), ("POST", "/users/someone/inbox"),
                         ("POST", "/inbox"), ("POST", "/oauth/token"), ("GET", "/.well-known/webfinger"),
                         ("GET", "/nodeinfo/2.0"), ("GET", "/fileserver/a/b")):
        for ua in (CURL, "okhttp/4.12", "undici", GO):
            expect("gts-machine", "allow", path, ua, host=GTS, method=method)
    expect("gts-web", "challenge", "/@someone", CURL, host=GTS)
    expect("gts-not-forgejo", "allow", "/a/b/src/c", UNKNOWN, host=GTS)
    # Federation software can itself run on Cloudflare Workers.
    worker = {"CF-Worker": "x.example"}
    expect("gts-from-worker", "allow", "/inbox", "undici", host=GTS, method="POST", headers=worker)
    expect("gts-web-from-worker", "deny", "/@someone", BROWSER, host=GTS, headers=worker)
    expect("app-from-worker", "deny", "/", BROWSER, host=APP, headers=worker)
    expect("app-unknown", "allow", "/a/b/src/c", UNKNOWN, host=APP)
    expect("app-curl", "challenge", "/", CURL, host=APP)
    expect("app-browser", "challenge", "/", BROWSER, host=APP)
    for ua in (GO, GATUS):
        expect("app-infra", "allow", "/", ua, host=APP)


def solve_challenge(path, net):
    """Run the whole browser flow and return (final status, body, cookie)."""
    browser = {"Accept": "text/html"}
    status, headers, _ = request(path, BROWSER, net=net, headers=browser)
    assert outcome(status, headers) == "challenge", "no challenge: %d %s" % (status, headers)
    location = urllib.parse.urlsplit(headers["Location"])
    page_path = location.path + "?" + location.query
    status, headers, body = request(page_path, BROWSER, net=net, headers=browser)
    assert status in (200, 401), "challenge page: %d %s" % (status, headers.get("Location"))
    cookies = cookie_of(headers)
    raw = re.search(rb'<script id="anubis_challenge" type="application/json">(.*?)</script>', body, re.S)
    data = json.loads(raw.group(1))
    challenge, rules = data["challenge"], data["rules"]
    nonce = 0
    while True:
        digest = hashlib.sha256((challenge["randomData"] + str(nonce)).encode()).hexdigest()
        if digest.startswith("0" * rules["difficulty"]):
            break
        nonce += 1
    redir = urllib.parse.parse_qs(location.query)["redir"][0]
    query = urllib.parse.urlencode({"id": challenge["id"], "response": digest, "nonce": nonce,
                                    "redir": redir, "elapsedTime": 1500})
    status, headers, body = request("/.within.website/x/cmd/anubis/api/pass-challenge?" + query, BROWSER,
                                    net=net, headers=dict(browser, Cookie=cookies))
    assert status in (302, 303, 307), "pass-challenge: %d %s" % (status, body[:300])
    cookies = cookie_of(headers)
    status, headers, body = request(path, BROWSER, net=net, headers=dict(browser, Cookie=cookies))
    return status, body, cookies


def cookie_of(headers):
    # dict() keeps only the last Set-Cookie, which is the one Anubis needs here
    return headers.get("Set-Cookie", "").split(";", 1)[0]


def browser_flow_tests():
    for net in ("public", "private"):
        for path, marker in (("/tester/demo/raw/branch/main/README.md", b"# demo"),
                             ("/tester/demo/src/branch/main", b"README.md"),
                             ("/user/login", b'name="password"'),
                             ("/explore/repos", b"demo")):
            try:
                status, body, cookie = solve_challenge(path, net)
            except AssertionError as e:
                check("browser-flow", False, "%s %s: %s" % (net, path, e))
                continue
            check("browser-flow", status == 200 and marker in body, "%s %s: %d" % (net, path, status))
            # the cookie does not open the route to a non-browser User-Agent
            expect("cookie-wrong-agent", "deny", "/tester/demo/src/branch/main", UNKNOWN,
                   net=net, headers={"Cookie": cookie})


def burst(count, path, ua, parallel=1, **kw):
    def one(_):
        status, headers, _body = request(path, ua, **kw)
        return outcome(status, headers)

    with ThreadPoolExecutor(parallel) as pool:
        return list(pool.map(one, range(count)))


def ratelimit_tests():
    """run.sh sets average=1/s and burst=5 on both limiters for this phase."""
    raw = "/tester/demo/raw/branch/main/README.md"
    got = burst(20, raw, CCBOT, ip=IP_CCBOT)
    check("limit-web-exempt-client", got.count("allow") >= 3 and "limited" in got, str(got))
    # Anubis runs before the limiter: denied requests stay 403, not 429
    got = burst(20, raw, UNKNOWN, ip=IP_CCBOT)
    check("limit-after-anubis", got == ["deny"] * 20, str(got))
    # another client address has its own bucket
    status, _, _ = solve_challenge(raw, "private")
    check("limit-per-client", status == 200, "other client got %d" % status)
    got = burst(20, "/api/v1/repos/tester/demo/raw/README.md", CURL)
    check("limit-api", got.count("allow") >= 3 and "limited" in got, str(got))
    for path, ua in (("/tester/demo", CURL), ("/tester/demo.git/info/refs?service=git-upload-pack", GITUA),
                     ("/api/v1/version", CURL), ("/api/v1/repos/tester/demo/releases", CURL)):
        got = burst(20, path, ua)
        check("limit-not-applied", got == ["allow"] * 20, "%s %s" % (path, got))


def inflight_tests():
    """run.sh sets MAX_INFLIGHT=1 and generous per-client limits for this phase."""
    got = burst(60, "/tester/demo/archive/main.tar.gz", CCBOT, parallel=20, ip=IP_CCBOT)
    check("limit-inflight", "allow" in got and "limited" in got, str(sorted(set(got))))


def main():
    phase = sys.argv[1]
    for _ in range(60):  # wait until Traefik routes to a ready Forgejo
        try:
            if request("/api/v1/version", CURL)[0] == 200:
                break
        except OSError:
            pass
        time.sleep(1)
    sha = setup()
    if phase == "policy":
        access_table_tests()
        policy_tests(sha)
        browser_flow_tests()
    elif phase == "ratelimit":
        ratelimit_tests()
    elif phase == "inflight":
        inflight_tests()
    else:
        sys.exit("unknown phase " + phase)
    for line in failures:
        print("FAIL", line)
    print("%s: %d passed, %d failed" % (phase, passed, len(failures)))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
