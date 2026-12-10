#!/usr/bin/env python3
"""
import_account.py — Add a muse.ai account to a running museai server, then check its session.

Reads a cookie export (Cookie-Editor JSON, Netscape cookies.txt or a raw "a=b; c=d" header),
keeps only the session cookies, posts them to /admin/accounts and calls /renew on the new account.
Cookie values are never printed.

Usage:
    python scripts/import_account.py muse.ai_cookies.json --label muse-2 [--base http://127.0.0.1:18610] [--replace]

--replace: once the new account's session checks ok, delete the accounts it replaces: the ones with the same
label and the ones upstream marked invalid (logged out or banned). A new account whose check fails is deleted
again, so a bad export leaves the pool as it was.
"""

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_cookies import parse_cookies_file  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUIRED = ("hatch_sess", "hatch_native_auth_device")


def read_env(path: str) -> dict[str, str]:
    env = {}
    if os.path.exists(path):
        for line in open(path):
            if "=" in line and not line.lstrip().startswith("#"):
                name, value = line.strip().split("=", 1)
                env[name.strip()] = value.strip().strip("'\"")
    return env


def key_in(folder: str) -> str:
    """The admin key a server started in this folder uses: .env admin key, else its api key, else data/api_key."""
    env = read_env(os.path.join(folder, ".env"))
    key = env.get("MUSE2API_ADMIN_KEY") or env.get("MUSE2API_API_KEY")
    if key:
        return key
    data_dir = os.path.join(folder, env.get("MUSE2API_DATA_DIR", "data"))
    key_file = os.path.join(os.path.expanduser(data_dir), "api_key")
    return open(key_file).read().strip() if os.path.exists(key_file) else ""


def server_folder(base: str) -> str | None:
    """Working folder of the local process listening on the base URL's port (.env and data/ are relative to it)."""
    url = urllib.parse.urlparse(base)
    if url.hostname not in ("127.0.0.1", "localhost", "::1"):
        return None
    port = url.port or (443 if url.scheme == "https" else 80)
    try:
        pids = subprocess.run(["lsof", "-nP", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"],
                              capture_output=True, text=True, timeout=10).stdout.split()
        if not pids:
            return None
        if os.path.exists(f"/proc/{pids[0]}/cwd"):
            return os.readlink(f"/proc/{pids[0]}/cwd")
        out = subprocess.run(["lsof", "-a", "-p", pids[0], "-d", "cwd", "-Fn"],
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return next((line[1:] for line in out.splitlines() if line.startswith("n")), None)


def admin_key(base: str) -> str:
    """MUSE2API_ADMIN_KEY if set, else the key of the server running on base, else the key of this checkout."""
    key = os.environ.get("MUSE2API_ADMIN_KEY")
    if not key and (folder := server_folder(base)):
        key = key_in(folder)
    key = key or key_in(ROOT)
    if not key:
        sys.exit("[!] Error: no admin key (set MUSE2API_ADMIN_KEY or start the server once to create data/api_key)")
    return key


def call(base: str, key: str, method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        base + path,
        method=method,
        data=json.dumps(body or {}).encode() if method != "GET" else None,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as res:
            return json.loads(res.read())
    except urllib.error.HTTPError as exc:
        sys.exit(f"[!] {method} {path} failed: HTTP {exc.code} {exc.read()[:300].decode(errors='replace')}")
    except urllib.error.URLError as exc:
        sys.exit(f"[!] museai server not reachable at {base}: {exc.reason}")


def main():
    parser = argparse.ArgumentParser(description="Add a muse.ai account to a running museai server.")
    parser.add_argument("input", help="Cookie export file")
    parser.add_argument("--label", required=True, help="Account label, e.g. muse-2")
    parser.add_argument("--base", default="http://127.0.0.1:18610", help="museai server URL")
    parser.add_argument("--replace", action="store_true",
                        help="after a good session check, delete accounts with this label and invalid accounts")
    args = parser.parse_args()

    # Session cookies only: UI cookies (theme, wd, dpr, ps_*) don't matter upstream.
    cookies = {k: v for k, v in parse_cookies_file(args.input).items() if k.startswith(("hatch_", "datr"))}
    missing = [name for name in REQUIRED if not cookies.get(name)]
    if missing:
        sys.exit(f"[!] Error: missing {', '.join(missing)}; export the cookies from a logged-in https://muse.ai tab")

    base = args.base.rstrip("/")
    key = admin_key(base)
    account = call(base, key, "POST", "/admin/accounts", {"label": args.label, "cookies": cookies})["account"]
    print(f"[+] Imported {account['label']} ({account['id']}) with cookies: {', '.join(sorted(cookies))}")

    renewed = call(base, key, "POST", f"/admin/accounts/{account['id']}/renew")
    meta = renewed.get("meta") or {}
    if not renewed.get("ok"):
        if args.replace:
            call(base, key, "DELETE", f"/admin/accounts/{account['id']}")
        sys.exit(f"[!] Session check failed for {account['id']}; log in again, re-export the cookies and re-import")
    print(f"[+] Session check: ok session={meta.get('session_status')} vm={meta.get('vm_state')}")
    if args.replace:
        listed = call(base, key, "GET", "/admin/accounts").get("data", [])
        for old in replaced(listed, account["id"], args.label):
            call(base, key, "DELETE", f"/admin/accounts/{old['id']}")
            print(f"[+] Removed {old.get('label') or old['id']} ({old.get('status')})")


def replaced(accounts: list[dict], new_id: str, label: str) -> list[dict]:
    """The accounts a good new import replaces: same label, or marked invalid upstream."""
    return [a for a in accounts if a["id"] != new_id and (a.get("label") == label or a.get("status") == "invalid")]


if __name__ == "__main__":
    main()
