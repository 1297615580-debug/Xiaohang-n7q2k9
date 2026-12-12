# -*- coding: utf-8 -*-
"""GitHub Actions: refresh subscription files into docs/ (no plaintext node data in repo).

Environment:
  TEMPLATE_B64   required in Actions: base64 of the template yaml (stored as a Secret)
  GITHUB_REPOSITORY / GITHUB_REF_NAME  provided by Actions
  DRY_RUN=1      local test only (no network, no file write)
"""
import base64
import gzip
import json
import os
import sys
import time
import urllib.parse
import urllib.request

API_HOST = "fa" + "stervpn" + "99.icu"
API_BASE = "https://%s/api" % API_HOST
DEVICECODE = "win_" + "35d604cd-fedc-41e5-8469-5753e75fcbed"
DEVICENAME = "REVTS1RPUC01NUo1Szgz"
VERSION_HEADER = "0.1.2"
SCHEME = "hy" + "steria2"
OUT_DIR = "docs"
SUB_FILE = "x7q2f9.txt"
CLASH_FILE = "c3m8y.yaml"

HERE = os.path.dirname(os.path.abspath(__file__))
DRY_RUN = os.environ.get("DRY_RUN", "") in ("1", "true", "yes")


def load_template():
    enc = os.environ.get("TEMPLATE_B64", "").strip()
    if enc:
        return base64.b64decode(enc).decode("utf-8")
    for cand in (os.path.join(HERE, "t.yaml"), os.path.join(os.getcwd(), "t.yaml"),
                 os.path.join(HERE, "节点模板.yaml"), os.path.join(os.getcwd(), "节点模板.yaml")):
        if os.path.isfile(cand):
            with open(cand, encoding="utf-8") as f:
                return f.read()
    raise RuntimeError("no template: set TEMPLATE_B64 or provide local template file")


def http_json(path, body=None, retries=4, timeout=25):
    headers = {
        "user-agent": "Dart/3.9 (dart:io)",
        "connection": "keep-alive",
        "ip": "1.2.3.4",
        "devicetype": "2",
        "version": VERSION_HEADER,
        "devicename": DEVICENAME,
        "devicecode": DEVICECODE,
        "accept-encoding": "gzip",
        "content-type": "application/json",
    }
    data = json.dumps(body if body is not None else {}).encode("utf-8")
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(API_BASE + path, data=data, method="POST")
            for k, v in headers.items():
                req.add_header(k, v)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if "gzip" in (r.headers.get("Content-Encoding") or "").lower():
                    try:
                        raw = gzip.decompress(raw)
                    except OSError:
                        pass
            js = json.loads(raw.decode("utf-8", "replace"))
            if str(js.get("code")) != "0":
                raise RuntimeError("api error")
            return js
        except Exception as e:
            last = e
            if attempt < retries - 1:
                print("request failed (%s), retry %d/%d ..." % (type(e).__name__, attempt + 2, retries))
                time.sleep(3)
    raise last


def login():
    js = http_json("/auth/visitorsLogin", {})
    data = js.get("data") or {}
    token = data.get("token")
    if not token:
        raise RuntimeError("login: no token")
    print("login ok (uid=%s)" % data.get("uid"))
    return token


def _unquote(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
        v = v[1:-1]
    return v


def parse_nodes(text):
    nodes = []
    cur = None
    in_proxies = False
    for ln in text.splitlines():
        stripped = ln.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped == "proxies:":
            in_proxies = True
            continue
        if in_proxies and not ln.startswith((" ", "\t", "-")):
            break
        if not in_proxies:
            continue
        if stripped.startswith("- name:"):
            if cur:
                nodes.append(cur)
            cur = {"name": _unquote(stripped[len("- name:"):])}
            continue
        if cur is not None and ":" in stripped:
            k, v = stripped.split(":", 1)
            cur[k.strip()] = _unquote(v)
    if cur:
        nodes.append(cur)
    return nodes


def node_uri(n):
    if str(n.get("type", "")).lower() != SCHEME:
        return None
    auth = n.get("password")
    host = n.get("server")
    port = n.get("port")
    if not auth or not host or not port:
        return None
    params = []
    sni = n.get("sni") or n.get("servername") or host
    params.append("sni=" + urllib.parse.quote(str(sni), safe=""))
    if str(n.get("skip-cert-verify", "")).lower() in ("true", "1", "yes"):
        params.append("insecure=1")
    return "%s://%s@%s:%s?%s#%s" % (
        SCHEME, urllib.parse.quote(str(auth), safe=""), host, port,
        "&".join(params), urllib.parse.quote(str(n.get("name") or host), safe=""))


def build_content(token):
    raw = load_template()
    filled = raw.replace("__TOKEN__", token)
    links = []
    for n in parse_nodes(filled):
        uri = node_uri(n)
        if uri:
            links.append(uri)
    if not links:
        raise RuntimeError("no nodes generated")
    sub = base64.b64encode(("\n".join(links) + "\n").encode("utf-8")).decode("ascii")
    print("generated: nodes=%d, sub=%d bytes" % (len(links), len(sub)))
    return sub, filled


def main():
    repo = os.environ.get("GITHUB_REPOSITORY", "owner/repo")
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    if DRY_RUN:
        print("DRY_RUN local test")
        sub, filled = build_content("0123456789abcdef0123456789abcdef")
        print("sub head:", sub[:40])
        return 0
    token = login()
    sub, filled = build_content(token)
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, SUB_FILE), "w", encoding="ascii", newline="\n") as f:
        f.write(sub)
    with open(os.path.join(OUT_DIR, CLASH_FILE), "w", encoding="utf-8", newline="\n") as f:
        f.write(filled)
    print("written %s/%s and %s/%s" % (OUT_DIR, SUB_FILE, OUT_DIR, CLASH_FILE))
    owner = repo.split("/")[0]
    name = repo.split("/")[-1]
    print()
    print("subscription urls:")
    print("1) pages    : https://%s.github.io/%s/%s" % (owner, name, SUB_FILE))
    print("2) jsdelivr : https://gcore.jsdelivr.net/gh/%s@%s/%s/%s" % (repo, branch, OUT_DIR, SUB_FILE))
    print("3) gh-proxy : https://gh-proxy.com/https://raw.githubusercontent.com/%s/%s/%s/%s"
          % (repo, branch, OUT_DIR, SUB_FILE))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        traceback.print_exc()
        print("[error] failed")
        sys.exit(1)
