"""Regression tests for the shipped Anubis policy. Run through ./run.sh.

Every request goes client -> Traefik -> Anubis -> backend. Expected outcomes:
  allow      the backend gave its real answer for that endpoint (see FORGEJO)
  deny       Anubis answered 403
  challenge  Anubis redirected to its challenge page
  withheld   challenge, or Anubis refused to build one for this Host (400)
  limited    Traefik answered 429
Anything else, such as a 404 from Traefik or the backend, matches none of them.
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

GIT, GTS, BOOKS, APP = "git.domain.tld", "gts.domain.tld", "books.domain.tld", "app.domain.tld"
PASSWORD = "Test-pass-123456"
AUTH = "Basic " + base64.b64encode(("tester:" + PASSWORD).encode()).decode()
CALLBACK = "https://app.domain.tld/callback"
MANIFEST_TYPE = "application/vnd.oci.image.manifest.v1+json"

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
# Huawei handsets: ordinary people, not Huawei Cloud.
HUAWEI_BROWSER = ("Mozilla/5.0 (Linux; Android 10; ELE-L29; HMSCore 6.12.0.302) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/114.0.0.0 HuaweiBrowser/14.0.5.303 Mobile Safari/537.36")
HUAWEI_CHROME = ("Mozilla/5.0 (Linux; Android 9; HUAWEI VOG-L29) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) Chrome/88.0.4324.93 Mobile Safari/537.36")
HUAWEI_APP = "Dalvik/2.1.0 (Linux; U; Android 10; ELE-L29 Build/HUAWEIELE-L29)"

# Addresses claimed through the trusted "sim" network. Taken from the range
# lists shipped with Anubis v1.28.2; refresh them if an upgrade moves them.
IP_ALIBABA = "8.208.0.10"
IP_HUAWEI = "1.178.32.10"
IP_OPENAI = "13.65.138.113"
IP_PERPLEXITY = "44.208.221.197"
IP_MISTRAL = "20.240.160.161"
IP_CCBOT = "3.41.188.33"
IP_OTHER = "93.184.216.34"

# What Forgejo answers when a request gets through: path -> (status, body marker).
# {sha} is filled in by setup(). An "allow" for a path not listed here fails.
FORGEJO = {
    "/": (200, b"<title>Forgejo"),
    "/tester": (200, b"<title>tester - "),
    "/tester/demo": (200, b"<title>tester/demo - "),
    "/tester/demo?go-get=1": (200, b'name="go-import"'),
    "/tester/demo.rss": (200, b"<rss"),
    "/tester/demo/issues": (200, b"<title>Issues - tester/demo"),
    "/tester/demo/issues/1": (200, b"<title>#1 - first issue"),
    "/tester/demo/pulls": (200, b"<title>Pull requests - tester/demo"),
    "/tester/demo/pulls/2.diff": (200, b"diff --git"),
    "/tester/demo/pulls/2.patch": (200, b"Subject: "),
    "/tester/demo/pulls/2/files": (200, b"<title>#2 - first pr"),
    "/tester/demo/releases": (200, b"<title>Releases - tester/demo"),
    "/tester/demo/releases/download/v1/src": (200, b"release asset"),
    "/tester/demo/src/branch/main": (200, b"<title>tester/demo - "),
    "/tester/demo/raw/branch/main/README.md": (200, b"# demo"),
    "/tester/demo/media/branch/main/README.md": (200, b"# demo"),
    "/tester/demo/blame/branch/main/README.md": (200, b"<title>tester/demo - "),
    "/tester/demo/render/branch/main/README.md": (200, b"user-content-demo"),
    "/tester/demo/find/branch/main": (200, b"<title>tester/demo - "),
    "/tester/demo/search?q=demo": (200, b"<title>tester/demo - "),
    "/tester/demo/commits/branch/main": (200, b"<title>tester/demo - "),
    "/tester/demo/commit/{sha}": (200, b"<title>Initial commit"),
    "/tester/demo/compare/main...main": (200, b"<title>Comparing "),
    "/tester/demo/graph": (200, b"<title>Commit graph - "),
    "/tester/demo/activity": (200, b"<title>Activity - "),
    "/tester/demo/archive/main.tar.gz": (200, b"\x1f\x8b"),
    "/explore/code?q=demo": (200, b"<title>Explore - "),
    "/explore/repos": (200, b"<title>Explore - "),
    "/user/login": (200, b'name="password"'),
    "/user/avatar/tester/64": (303, b"/avatars/"),
    "/assets/css/index.css": (200, b".CodeMirror"),
    "/robots.txt": (200, b"robots.txt"),
    "/tester/demo.git/HEAD": (200, b"ref: refs/heads/main"),
    "/tester/demo.git/info/refs?service=git-upload-pack": (200, b"# service=git-upload-pack"),
    "/tester/demo/info/refs?service=git-upload-pack": (200, b"# service=git-upload-pack"),
    "/v2/tester/search/manifests/latest": (200, b'"schemaVersion"'),
    "/login/oauth/access_token": (200, b'"access_token"'),
    "/login/oauth/userinfo": (200, b'"preferred_username":"tester"'),
    "/login/oauth/keys": (200, b'"keys"'),
    "/login/oauth/introspect": (200, b'"active":true'),
    "/api/v1/version": (200, b'"version"'),
    "/api/forgejo/v1/version": (200, b'"version"'),
    "/api/v1/repos/tester/demo": (200, b'"full_name":"tester/demo"'),
    "/api/v1/repos/tester/demo/releases": (200, b'"tag_name":"v1"'),
    "/api/v1/repos/tester/demo/raw/README.md": (200, b"# demo"),
    "/api/v1/repos/tester/demo/archive/main.tar.gz": (200, b"\x1f\x8b"),
    "/api/v1/users/searchlight": (200, b'"login":"searchlight"'),
    # an owner whose name is also an exploit-path token
    "/solr": (200, b"<title>solr - "),
    # what the open pages call in the background; anonymous, so Forgejo
    # redirects to the login page or answers without data
    "/tester/demo/markup": (303, b"/user/login"),
    "/tester/demo/action/star": (303, b"/user/login"),
    "/tester/demo/pull/2/target_branch": (303, b"/user/login"),
    "/notifications/new": (303, b"/user/login"),
    "/user/stopwatches": (303, b"/user/login"),
    "/repo/search?q=demo": (303, b"/user/login"),
    "/user/events": (200, b"event: close"),
    "/explore/topics/search?q=x": (200, b'"topics"'),
}

ctx = ssl._create_unverified_context()
passed = 0
failures = []


def send(path, ua, host=GIT, method="GET", net="public", ip=None, headers=None, body=None):
    """Send a request and return the connection, without reading the response."""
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
    except BaseException:
        conn.close()
        raise
    return conn


def request(path, ua, **kw):
    conn = send(path, ua, **kw)
    try:
        r = conn.getresponse()
        reply = dict(r.getheaders())
        reply["All-Cookies"] = r.headers.get_all("Set-Cookie") or []
        return r.status, reply, r.read()
    finally:
        conn.close()


def outcome(status, headers, body=b""):
    if status in (302, 307) and "/.within.website/" in headers.get("Location", ""):
        return "challenge"
    # Anubis clears its cookie on a deny; a 403 from the backend does not count
    if status == 403 and "techaro.lol-anubis" in headers.get("Set-Cookie", ""):
        return "deny"
    if status == 400 and b"Redirect domain not allowed" in body:
        return "refused"
    if status == 429:
        return "limited"
    return "status-%d" % status


def verdict(path, host, method, status, headers, body):
    """Like outcome(), but "allow" if this is the backend's real answer."""
    got = outcome(status, headers, body)
    if not got.startswith("status-"):
        return got
    if host.lower().lstrip("[").startswith("git."):
        want_status, marker = FORGEJO.get(path, (None, None))
    else:  # whoami echoes the request line it received
        want_status, marker = 200, ("%s %s HTTP/1.1" % (method, path)).encode()
    if status == want_status and (method == "HEAD" or marker in body
                                  or marker.decode("latin-1") in headers.get("Location", "")):
        return "allow"
    return got


def check(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
    else:
        failures.append("%s: %s" % (name, detail))


def expect(group, want, path, ua, **kw):
    status, headers, body = request(path, ua, **kw)
    got = verdict(path, kw.get("host", GIT), kw.get("method", "GET"), status, headers, body)
    ok = got in ("challenge", "refused") if want == "withheld" else got == want
    extra = " ".join("%s=%r" % (k, v) for k, v in kw.items() if k not in ("body", "headers"))
    check(group, ok, "%s %r %s: want %s, got %s (%d)" % (path, ua, extra, want, got, status))


def api(method, path, payload=None):
    return request(path, "setup/1.0", method=method, body=json.dumps(payload).encode() if payload else None,
                   headers={"Authorization": AUTH, "Content-Type": "application/json"})


def created(result, *also):
    status, _, body = result
    assert status in (200, 201, 202) + also, (status, body[:300])
    return body


def setup():
    """Create everything FORGEJO expects to exist. Safe to run again."""
    repo = "/api/v1/repos/tester/demo"
    status, _, _ = request(repo, "setup/1.0")
    if status == 404:
        created(api("POST", "/api/v1/user/repos", {"name": "demo", "auto_init": True, "default_branch": "main"}))
        created(api("POST", repo + "/issues", {"title": "first issue", "body": "hello"}))
        created(api("POST", repo + "/contents/new.txt",
                    {"content": base64.b64encode(b"new\n").decode(), "branch": "main", "new_branch": "feature"}))
        created(api("POST", repo + "/pulls", {"head": "feature", "base": "main", "title": "first pr"}))
        release = json.loads(created(api("POST", repo + "/releases", {"tag_name": "v1", "name": "v1"})))
        part = (b'--x\r\nContent-Disposition: form-data; name="attachment"; filename="src"\r\n\r\n'
                b"release asset\r\n--x--\r\n")
        created(request("%s/releases/%d/assets?name=src" % (repo, release["id"]), "setup/1.0", method="POST",
                        body=part, headers={"Authorization": AUTH,
                                            "Content-Type": "multipart/form-data; boundary=x"}))
        push_manifest()
        for name in ("searchlight", "solr"):
            created(api("POST", "/api/v1/admin/users", {"username": name, "email": name + "@example.com",
                                                         "password": PASSWORD, "must_change_password": False}))
    commits = json.loads(created(api("GET", repo + "/commits?limit=1&sha=main")))
    sha = commits[0]["sha"]
    for table_path in [p for p in FORGEJO if "{sha}" in p]:
        FORGEJO[table_path.format(sha=sha)] = FORGEJO[table_path]
    return sha


def push_manifest():
    """A minimal image in the container registry, tester/search:latest."""
    config = b"{}"
    digest = "sha256:" + hashlib.sha256(config).hexdigest()
    created(request("/v2/tester/search/blobs/uploads?digest=" + digest, "setup/1.0", method="POST", body=config,
                    headers={"Authorization": AUTH, "Content-Type": "application/octet-stream"}))
    entry = {"mediaType": "application/vnd.oci.image.config.v1+json", "digest": digest, "size": len(config)}
    manifest = json.dumps({"schemaVersion": 2, "mediaType": MANIFEST_TYPE, "config": entry, "layers": []})
    created(request("/v2/tester/search/manifests/latest", "setup/1.0", method="PUT", body=manifest.encode(),
                    headers={"Authorization": AUTH, "Content-Type": MANIFEST_TYPE}))


def oauth_code(client_id):
    """Sign in and approve the application, as a browser user would."""
    jar = {}

    def call(path, data=None):
        headers = {"Cookie": "; ".join("%s=%s" % item for item in jar.items())}
        body = None
        if data:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        status, reply, content = request(path, "setup/1.0", method="POST" if data else "GET",
                                         headers=headers, body=body)
        for cookie in reply["All-Cookies"]:
            name, _, value = cookie.split(";", 1)[0].partition("=")
            jar[name] = value
        return status, reply, content

    call("/user/login", {"user_name": "tester", "password": PASSWORD})
    grant = {"client_id": client_id, "redirect_uri": CALLBACK, "response_type": "code",
             "scope": "openid profile", "state": "s"}
    status, headers, body = call("/login/oauth/authorize?" + urllib.parse.urlencode(grant))
    if status == 200:  # consent page, first time only
        status, headers, body = call("/login/oauth/grant", dict(grant, nonce="", granted="true"))
    location = headers.get("Location", "")
    assert location.startswith(CALLBACK), (status, location, body[:300])
    return urllib.parse.parse_qs(urllib.parse.urlsplit(location).query)["code"][0]


def oauth_tests():
    """The browserless OAuth endpoints, through a complete authorization code flow."""
    app = json.loads(created(api("POST", "/api/v1/user/applications/oauth2",
                                 {"name": "policy-test", "redirect_uris": [CALLBACK], "confidential_client": True})))
    client = {"client_id": app["client_id"], "client_secret": app["client_secret"]}
    form = {"Content-Type": "application/x-www-form-urlencoded"}
    data = dict(client, grant_type="authorization_code", redirect_uri=CALLBACK, code=oauth_code(app["client_id"]))
    status, headers, body = request("/login/oauth/access_token", "okhttp/4.12", method="POST", headers=form,
                                    body=urllib.parse.urlencode(data).encode())
    got = verdict("/login/oauth/access_token", GIT, "POST", status, headers, body)
    check("oauth", got == "allow", "access_token: %s %r" % (got, body[:200]))
    if got != "allow":
        return
    token = json.loads(body)["access_token"]
    expect("oauth", "allow", "/login/oauth/userinfo", "okhttp/4.12", headers={"Authorization": "Bearer " + token})
    expect("oauth", "allow", "/login/oauth/keys", "okhttp/4.12")
    basic = base64.b64encode(("%(client_id)s:%(client_secret)s" % client).encode()).decode()
    expect("oauth", "allow", "/login/oauth/introspect", "okhttp/4.12", method="POST",
           headers=dict(form, Authorization="Basic " + basic),
           body=urllib.parse.urlencode({"token": token}).encode())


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
              "/tester/demo/pulls/2.diff", "/tester/demo/pulls/2.patch", "/tester/demo/pulls/2/files"]
    archive = ["/tester/demo/archive/main.tar.gz"]
    # Spellings Forgejo serves as the same files.
    evasions = ["//tester/demo/raw/branch/main/README.md", "/tester//demo//raw/branch/main/README.md",
                "/tester/demo/%72aw/branch/main/README.md", "/tester/demo/issues/../raw/branch/main/README.md",
                "/tester/demo/issues/%2e%2e/raw/branch/main/README.md", "/./tester/demo/raw/branch/main/README.md",
                "/api/../tester/demo/raw/branch/main/README.md", "/tester/demo.git/raw/branch/main/README.md",
                "/tester/demo/raw/branch/main/README.md/", "//tester/demo/pulls//2/files"]

    # --- anonymous API access ---
    api_paths = ["/api/v1/version", "/api/forgejo/v1/version", "/api/v1/repos/tester/demo",
                 "/api/v1/repos/tester/demo/releases", "/api/v1/repos/tester/demo/raw/README.md",
                 "/api/v1/repos/tester/demo/archive/main.tar.gz"]
    for path in api_paths:
        for ua in (CURL, "python-requests/2.32", "okhttp/4.12", GO, UNKNOWN, BROWSER, CLAUDE, None):
            expect("api-anonymous", "allow", path, ua)
        expect("api-private-client", "allow", path, CURL, net="private")
    expect("api-huawei-handset", "allow", "/api/v1/version", "Dalvik/2.1.0 (Linux; Android 10; HUAWEI)")
    oauth_tests()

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
    for ua in ("AliyunSecBot", "Mozilla/5.0 (compatible; Alibaba)", "HuaweiCloud-Spider/1.0",
               "Mozilla/5.0 (compatible; Tencent)"):
        expect("vendor-agent-web", "deny", "/tester/demo", ua)

    # --- Huawei handsets are ordinary clients ---
    for ua in (HUAWEI_BROWSER, HUAWEI_CHROME):
        expect("handset-open", "allow", "/tester/demo", ua)
        expect("handset-source", "challenge", "/tester/demo/src/branch/main", ua)
        expect("handset-login", "challenge", "/user/login", ua)
        expect("handset-app", "challenge", "/", ua, host=APP)
    expect("handset-app-client", "allow", "/tester/demo", HUAWEI_APP)
    expect("handset-app-client-source", "deny", "/tester/demo/src/branch/main", HUAWEI_APP)
    for ua in (HUAWEI_BROWSER, HUAWEI_APP):
        expect("handset-from-cloud-network", "deny", "/tester/demo", ua, ip=IP_HUAWEI)

    # --- open pages ---
    for path in open_paths:
        for ua in (BROWSER, CURL, UNKNOWN, CLAUDE, GO, GATUS):
            expect("open", "allow", path, ua)

    # --- requests the open pages send without loading a page ---
    for method, path in (("POST", "/tester/demo/markup"), ("POST", "/tester/demo/action/star"),
                         ("POST", "/tester/demo/pull/2/target_branch"), ("GET", "/user/events"),
                         ("GET", "/notifications/new"), ("GET", "/user/stopwatches"),
                         ("GET", "/repo/search?q=demo"), ("GET", "/explore/topics/search?q=x")):
        for ua in (BROWSER, CURL, UNKNOWN):
            expect("open-page-requests", "allow", path, ua, method=method, body=b"")
        expect("open-page-requests-claude", "deny", path, CLAUDE, method=method, body=b"")
        expect("open-page-requests-abusive", "deny", path, BROWSER, method=method, body=b"", ip=IP_ALIBABA)
    # writes to expensive routes and account pages stay behind the usual rules
    for path in ("/tester/demo/archive/main.tar.gz", "//tester//demo//archive/main.zip",
                 "/tester/demo/compare/main...feature", "/tester/demo/src/branch/main"):
        expect("open-page-requests-expensive", "challenge", path, BROWSER, method="POST", body=b"")
        expect("open-page-requests-expensive", "deny", path, CURL, method="POST", body=b"")
    for path in ("/user/login", "/user/sign_up", "/user/forgot_password", "/repo/create", "/org/create"):
        expect("open-page-requests-account", "challenge", path, BROWSER, method="POST", body=b"")
    # other GET pages still need a challenge
    for path in ("/tester/demo/branches", "/tester/demo/action/star", "/user/settings", "/explore/topics"):
        expect("open-page-requests-get", "challenge", path, BROWSER)

    # --- exploit paths ---
    for host in (GIT, GTS, APP):
        for path in ("/.env", "/.git/config", "/.GIT/HEAD", "/_profiler/phpinfo"):
            expect("exploit-path", "deny", path, BROWSER, host=host)
    for path in ("/solr/admin/cores", "/cgi-bin/luci", "/wp-admin/install.php", "/vendor/phpunit/x", "/HNAP1"):
        for host in (GTS, APP):
            expect("exploit-path-other-host", "deny", path, BROWSER, host=host)
        # on Forgejo these are possible owner names, so the usual rules apply
        status, headers, body = request(path, CURL)
        got = outcome(status, headers, body)
        check("exploit-path-forgejo", got in ("status-404", "challenge"), "%s: %s" % (path, got))
    for ua in (BROWSER, CURL, UNKNOWN):
        expect("exploit-path-forgejo-owner", "allow", "/solr", ua)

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
        auth = {"Authorization": AUTH} if path.startswith("/v2/") else {}
        expect("not-expensive", "allow", path, ua, headers=auth)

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
                         ("GET", "/nodeinfo/2.0"), ("GET", "/fileserver/a/b"),
                         ("GET", "/users/someone/accepts/01ABC"), ("GET", "/users/someone/authorizations/01ABC"),
                         ("GET", "/users/someone/like_requests/01ABC"),
                         ("GET", "/users/someone/reply_requests/01ABC"),
                         ("GET", "/users/someone/announce_requests/01ABC")):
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
    bookwyrm_tests()


def bookwyrm_tests():
    """The optional BookWyrm rules, which run.sh uncomments."""
    machine = [("POST", "/inbox"), ("POST", "/user/mouse/inbox"), ("GET", "/user/mouse/outbox"),
               ("GET", "/nodeinfo/2.0"), ("GET", "/.well-known/webfinger?resource=acct:mouse@books.domain.tld"),
               ("GET", "/user/mouse/rss"), ("GET", "/user/mouse/rss-reviews"), ("GET", "/manifest.json")]
    for method, path in machine:
        for ua in (CURL, "okhttp/4.12", "undici", "python-requests/2.32", GO):
            expect("books-machine", "allow", path, ua, host=BOOKS, method=method, body=b"" if method == "POST" else None)
    pages = ["/user/mouse", "/book/1", "/user/mouse/review/2"]
    for path in pages:
        for accept in ("application/activity+json", 'application/ld+json; profile="https://www.w3.org/ns/activitystreams"'):
            for ua in (CURL, "undici", "okhttp/4.12"):
                expect("books-activitypub", "allow", path, ua, host=BOOKS, headers={"Accept": accept})
        for ua in (CURL, "undici", BROWSER):
            expect("books-web", "challenge", path, ua, host=BOOKS, headers={"Accept": "text/html"})
    expect("books-form-post", "allow", "/login", BROWSER, host=BOOKS, method="POST", body=b"")
    ap = {"Accept": "application/activity+json"}
    for ip in (IP_ALIBABA, IP_HUAWEI):
        expect("books-abusive-network", "deny", "/user/mouse", CURL, host=BOOKS, ip=ip, headers=ap)
        expect("books-abusive-network", "deny", "/inbox", CURL, host=BOOKS, ip=ip, method="POST", body=b"")
    for ua in ("Mozilla/5.0 (compatible; GPTBot/1.2; +https://openai.com/gptbot)",
               "Mozilla/5.0 (compatible; Bytespider)", "sqlmap/1.8", CHATGPT):
        expect("books-denied-agent", "deny", "/user/mouse", ua, host=BOOKS, headers=ap)
    expect("books-exploit-path", "deny", "/.env", CURL, host=BOOKS, headers=ap)
    expect("books-lightpanda", "deny", "/user/mouse", BROWSER, host=BOOKS,
           headers=dict(ap, **{"Sec-Ch-Ua": '"Lightpanda";v="1"'}))
    worker = {"CF-Worker": "x.example"}
    expect("books-from-worker", "allow", "/inbox", "undici", host=BOOKS, method="POST", body=b"", headers=worker)
    expect("books-from-worker", "allow", "/user/mouse", "undici", host=BOOKS, headers=dict(ap, **worker))
    expect("books-web-from-worker", "deny", "/user/mouse", BROWSER, host=BOOKS, headers=worker)
    # the Accept header opens nothing on other hosts
    expect("books-accept-elsewhere", "challenge", "/", CURL, host=APP, headers=ap)
    for host in host_variants(BOOKS):
        expect("books-variant-machine", "allow", "/inbox", "undici", host=host, method="POST", body=b"")
        expect("books-variant-activitypub", "allow", "/user/mouse", CURL, host=host, headers=ap)
        expect("books-variant-web", "withheld", "/user/mouse", CURL, host=host)


def host_variants(name):
    """Other Host spellings that Traefik routes to the same service as `name`."""
    return [name + ":443", name.upper(), name.title(), name + ".", name + ".:443", name.upper() + ".:8443",
            name + ":80", name + ":8443", name + ":", name + ":abc", "[%s]:443" % name, "[%s.]:1" % name]


def host_variant_tests():
    raw = "/tester/demo/raw/branch/main/README.md"
    src_path = "/tester/demo/src/branch/main"
    expensive = [raw, src_path, "/tester/demo/archive/main.tar.gz", "/tester/demo/pulls/2.diff",
                 "/explore/code?q=demo"]
    for host in host_variants(GIT):
        for path in expensive:
            for ua in (UNKNOWN, CURL, GO, GATUS, CLAUDE, None):
                expect("variant-expensive", "deny", path, ua, host=host)
            expect("variant-expensive-browser", "withheld", path, BROWSER, host=host)
            expect("variant-good-crawler", "allow", path, CCBOT, ip=IP_CCBOT, host=host)
        expect("variant-evasion", "deny", "/" + raw, UNKNOWN, host=host)
        expect("variant-spoofed-ccbot", "deny", raw, CCBOT, host=host)
        for ua in (CURL, BROWSER, UNKNOWN):
            expect("variant-api", "allow", "/api/v1/version", ua, host=host)
        for ua in (BROWSER, UNKNOWN, CLAUDE):
            expect("variant-open", "allow", "/tester/demo", ua, host=host)
        expect("variant-assets", "allow", "/assets/css/index.css", BROWSER, host=host)
        expect("variant-forgejo-owner", "allow", "/solr", BROWSER, host=host)
        expect("variant-exploit-path", "deny", "/.git/config", BROWSER, host=host)
        expect("variant-open-page-request", "allow", "/tester/demo/markup", BROWSER, method="POST", body=b"",
               host=host)
        expect("variant-claude-write", "deny", "/tester/demo/issues", CLAUDE, method="POST", host=host)
        expect("variant-assistant-read", "allow", src_path, CHATGPT, ip=IP_OPENAI, host=host)
        expect("variant-assistant-scope", "deny", "/user/login", CHATGPT, ip=IP_OPENAI, host=host)
        expect("variant-assistant-write", "deny", "/tester/demo/issues", CHATGPT, ip=IP_OPENAI,
               method="POST", host=host)
    for host in host_variants(GTS):
        expect("variant-gts", "allow", "/inbox", "undici", method="POST", host=host)
        expect("variant-gts-worker", "allow", "/inbox", "undici", method="POST", host=host,
               headers={"CF-Worker": "x.example"})
    # Traefik 3.8 routes neither of these; whatever answers must not be the file.
    for host in (GIT + "..", "[%s]" % GIT):
        status, _, body = request(raw, UNKNOWN, host=host)
        check("variant-unrouted", status in (403, 404) and b"# demo" not in body, "%r: %d" % (host, status))


def solve_challenge(path, net, ua=BROWSER):
    """Run the whole browser flow and return (final status, body, cookie)."""
    browser = {"Accept": "text/html"}
    status, headers, _ = request(path, ua, net=net, headers=browser)
    assert outcome(status, headers) == "challenge", "no challenge: %d %s" % (status, headers)
    location = urllib.parse.urlsplit(headers["Location"])
    page_path = location.path + "?" + location.query
    status, headers, body = request(page_path, ua, net=net, headers=browser)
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
    status, headers, body = request("/.within.website/x/cmd/anubis/api/pass-challenge?" + query, ua,
                                    net=net, headers=dict(browser, Cookie=cookies))
    assert status in (302, 303, 307), "pass-challenge: %d %s" % (status, body[:300])
    cookies = cookie_of(headers)
    status, headers, body = request(path, ua, net=net, headers=dict(browser, Cookie=cookies))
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
    try:
        status, body, _ = solve_challenge("/tester/demo/src/branch/main", "public", HUAWEI_BROWSER)
        check("browser-flow", status == 200 and b"README.md" in body, "Huawei handset: %d" % status)
    except AssertionError as e:
        check("browser-flow", False, "Huawei handset: %s" % e)


def burst(count, path, ua, parallel=1, **kw):
    def one(_):
        status, headers, body = request(path, ua, **kw)
        return verdict(path, kw.get("host", GIT), "GET", status, headers, body)

    with ThreadPoolExecutor(parallel) as pool:
        return list(pool.map(one, range(count)))


def ratelimit_tests():
    """run.sh sets average=1/s and burst=5 on both limiters for this phase."""
    raw = "/tester/demo/raw/branch/main/README.md"
    got = burst(20, raw, CCBOT, ip=IP_CCBOT)
    check("limit-web-exempt-client", got.count("allow") >= 3 and "limited" in got, str(got))
    # the limiter's router matches the same Host spellings as the Forgejo router
    for host in (GIT.upper() + ".:8443", "[%s]:443" % GIT):
        got = burst(20, raw, CCBOT, ip=IP_CCBOT, host=host)
        check("limit-host-variant", "limited" in got and set(got) <= {"allow", "limited"}, "%s %s" % (host, got))
    # Anubis runs before the limiter: denied requests stay 403, not 429
    got = burst(20, raw, UNKNOWN, ip=IP_CCBOT)
    check("limit-after-anubis", got == ["deny"] * 20, str(got))
    # another client address has its own bucket
    status, _, _ = solve_challenge(raw, "private")
    check("limit-per-client", status == 200, "other client got %d" % status)
    got = burst(20, "/api/v1/repos/tester/demo/raw/README.md", CURL)
    check("limit-api", got.count("allow") >= 3 and "limited" in got, str(got))
    for path, ua in (("/tester/demo", CURL), ("/tester/demo.git/info/refs?service=git-upload-pack", GITUA),
                     ("/api/v1/version", CURL), ("/api/v1/repos/tester/demo/releases", CURL),
                     # tester/search is an image; "search" is also an expensive route name
                     ("/v2/tester/search/manifests/latest", "docker/28.0"),
                     ("/api/v1/users/searchlight", CURL)):
        auth = {"Authorization": AUTH} if path.startswith("/v2/") else {}
        got = burst(20, path, ua, headers=auth)
        check("limit-not-applied", got == ["allow"] * 20, "%s %s" % (path, got))


def inflight_tests():
    """run.sh sets MAX_INFLIGHT=1 and generous per-client limits for this phase."""
    inflight_bucket_tests()
    got = burst(60, "/tester/demo/archive/main.tar.gz", CCBOT, parallel=20, ip=IP_CCBOT)
    check("limit-inflight", "allow" in got and "limited" in got, str(sorted(set(got))))


def inflight_bucket_tests():
    """Each route class has one bucket, however the client spells the host."""
    web = ("/tester/demo/raw/branch/main/README.md", CCBOT, {"ip": IP_CCBOT})
    api_route = ("/api/v1/repos/tester/demo/raw/README.md", CURL, {})
    for name, (path, ua, kw), other in (("web", web, api_route), ("api", api_route, web)):
        for holder in (GIT, GIT.upper() + ".:8443"):
            # the body never arrives, so this request keeps the only slot
            held = send(path, ua, host=holder, headers={"Content-Length": "1"}, **kw)
            group = "inflight-%s held by %s" % (name, holder)
            try:
                time.sleep(1)
                for host in [GIT] + host_variants(GIT):
                    expect(group, "limited", path, ua, host=host, **kw)
                # a client cannot pick its own bucket
                for headers in ({"X-Forgejo-Limit-Bucket": "mine"},
                                {"X-Forgejo-Limit-Bucket": "mine", "Connection": "X-Forgejo-Limit-Bucket"}):
                    expect(group, "limited", path, ua, headers=headers, **kw)
                # the other route class has its own bucket
                expect(group, "allow", other[0], other[1], **other[2])
            finally:
                held.close()
            time.sleep(1)
            expect(group + ", released", "allow", path, ua, **kw)
    held = send(api_route[0], CURL, headers={"Content-Length": "1"})
    try:
        time.sleep(1)
        # shared by all clients, not one per address
        expect("inflight-other-client", "limited", api_route[0], CURL, net="private", host=GIT.upper())
    finally:
        held.close()
        time.sleep(1)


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
    if phase == "ratelimit":
        time.sleep(6)  # setup() used part of the API bucket
    if phase == "policy":
        access_table_tests()
        policy_tests(sha)
        host_variant_tests()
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
