#!/usr/bin/env python3
"""
auto_login.py — Log muse.ai accounts in with their email code, save the cookies and import them into museai.

Each account logs in from a fresh Chromium profile: muse.ai asks for the email, sends a 6-digit code, the
script reads the code from the account's inbox API, enters it and waits for the hatch_sess cookie. The
muse.ai cookies go to data/cookies/<label>.json (git-ignored), then scripts/import_account.py adds them to the
running museai server (--replace: an account with the same label is swapped only after the new session checks ok).
The admin key comes from MUSE2API_ADMIN_KEY, else from the .env / data/api_key of the server listening on --base.

Accounts file, one account per line (blank lines and # comments skipped):
    user@monteam.net|https://m1.monteam.net/?email=user@monteam.net

Before it starts, the script fetches origin/main. A detached checkout with no local changes (like ~/dev/museai-main)
moves to origin/main and the script restarts on the new code; a branch only gets a warning when it is behind.

Usage:
    python scripts/auto_login.py accounts.txt [--only user@monteam.net] [--headless] [--no-import] [--no-update]
                                              [--base http://127.0.0.1:18610]

Cookie values and codes are never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from museai.drivers.browser.cdp import CDPSession  # noqa: E402
from museai.drivers.browser.chromium import ChromiumProcess, find_chromium  # noqa: E402

SITE = "https://muse.ai/"
CODE_RE = re.compile(r"(?<![#\w])(\d{6})(?!\w)")
LOGIN_TIMEOUT = 240

# One step of the login page per call: returns what it did, so the loop knows which state the page is in.
STEP_JS = r"""
(() => {
  const visible = el => el && el.offsetParent !== null && !el.disabled;
  const inputs = [...document.querySelectorAll('input')].filter(visible);
  const code = inputs.find(i => /code/i.test((i.getAttribute('aria-label') || '') + (i.placeholder || '') + (i.autocomplete || '') + (i.name || '')));
  if (code) { code.focus(); return code.value ? 'code-filled' : 'code'; }
  const email = inputs.find(i => /email|mobile/i.test((i.getAttribute('aria-label') || '') + (i.placeholder || '') + (i.name || '') + (i.type || '')));
  if (email) { email.focus(); return email.value ? 'email-filled' : 'email'; }
  const clickText = re => {
    const el = [...document.querySelectorAll('button, a, [role=button]')].filter(visible)
      .find(b => re.test((b.innerText || b.getAttribute('aria-label') || '').trim()));
    if (el) { el.click(); return true; }
    return false;
  };
  if (clickText(/^use another account$/i)) return 'another';
  if (clickText(/^log ?in$/i)) return 'login';
  return 'wait';
})()
"""

SUBMIT_JS = r"""
(() => {
  const b = [...document.querySelectorAll('button[type=submit]')].find(b => b.offsetParent !== null && !b.disabled);
  if (b) { b.click(); return true; }
  return false;
})()
"""


def read_accounts(path: str) -> list[tuple[str, str]]:
    accounts = []
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        email, _, inbox = line.partition("|")
        accounts.append((email.strip(), inbox.strip()))
    return accounts


def inbox_api(email: str, inbox_url: str) -> str:
    """The inbox page https://host/?email=a@b reads its mail from https://host/api/email/b/a/."""
    local, _, domain = email.partition("@")
    host = urlparse(inbox_url).netloc if inbox_url else f"m1.{domain}"
    return f"https://{host}/api/email/{domain}/{local}/?page=1&limit=20"


def extract_code(message: dict) -> str | None:
    """The 6-digit code of a mail: subject first, then the text, then the HTML without tags and colours."""
    fields = [str(message.get(k) or "") for k in ("subject", "text", "body", "content", "html")]
    fields.append(json.dumps(message))
    for field in fields:
        plain = html.unescape(re.sub(r"<[^>]+>", " ", field))
        if m := CODE_RE.search(plain):
            return m.group(1)
    return None


def message_id(message: dict) -> str:
    return str(message.get("id") or message.get("_id") or json.dumps(message, sort_keys=True)[:200])


async def fetch_mail(client: httpx.AsyncClient, api: str) -> list[dict]:
    r = await client.get(api)
    r.raise_for_status()
    data = r.json()
    if isinstance(data, dict):
        return data.get("emails") or data.get("data") or []
    return data


async def wait_for_code(client: httpx.AsyncClient, api: str, seen: set[str], timeout: float = 120) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for message in await fetch_mail(client, api):
            if message_id(message) not in seen and (code := extract_code(message)):
                seen.add(message_id(message))
                return code
        await asyncio.sleep(3)
    raise TimeoutError("no login code arrived in the inbox")


async def page_session(chromium: ChromiumProcess) -> CDPSession:
    async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
        targets = (await client.get(f"{chromium.http_base}/json")).json()
    page = next(t for t in targets if t.get("type") == "page")
    cdp = await CDPSession.connect(page["webSocketDebuggerUrl"])
    for domain in ("Page", "Runtime", "Network"):
        await cdp.send(f"{domain}.enable")
    return cdp


async def muse_cookies(cdp: CDPSession) -> list[dict]:
    cookies = (await cdp.send("Network.getAllCookies"))["cookies"]
    return [c for c in cookies if c["domain"].lstrip(".").endswith("muse.ai")]


async def login(email: str, inbox_url: str, headless: bool) -> list[dict]:
    profile = Path(tempfile.mkdtemp(prefix="muse-login-", dir=os.environ.get("TMPDIR")))
    chromium = ChromiumProcess(find_chromium(os.environ.get("MUSE2API_CHROMIUM_PATH", "")), _free_port(),
                               profile, headless=headless)
    await chromium.start()
    cdp = await page_session(chromium)
    api = inbox_api(email, inbox_url)
    try:
        async with httpx.AsyncClient(timeout=20) as mail:
            seen = {message_id(m) for m in await fetch_mail(mail, api)}
            await cdp.send("Page.navigate", {"url": SITE})
            deadline = time.monotonic() + LOGIN_TIMEOUT
            code_sent, state = False, "start"
            while time.monotonic() < deadline:
                await asyncio.sleep(2)
                cookies = await muse_cookies(cdp)
                if any(c["name"] == "hatch_sess" and c["value"] for c in cookies):
                    return cookies
                state = await cdp.evaluate(STEP_JS)
                if state == "email":
                    await cdp.send("Input.insertText", {"text": email})
                    await asyncio.sleep(0.5)
                    await cdp.evaluate(SUBMIT_JS)
                    print(f"[.] {email}: code requested")
                elif state == "code" and not code_sent:
                    code = await wait_for_code(mail, api, seen)
                    await cdp.evaluate(STEP_JS)  # focus the code box again after the wait
                    await cdp.send("Input.insertText", {"text": code})
                    await asyncio.sleep(0.5)
                    await cdp.evaluate(SUBMIT_JS)
                    code_sent = True
                    print(f"[.] {email}: code entered")
                elif state in ("email-filled", "code-filled"):
                    await cdp.evaluate(SUBMIT_JS)
            raise TimeoutError(f"not logged in after {LOGIN_TIMEOUT}s (last page state: {state})")
    finally:
        await cdp.close()
        await chromium.stop()
        shutil.rmtree(profile, ignore_errors=True)


def _free_port() -> int:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def save_cookies(label: str, cookies: list[dict]) -> Path:
    out = ROOT / "data" / "cookies" / f"{label}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    export = [{"name": c["name"], "value": c["value"], "domain": c["domain"], "path": c["path"],
               "expirationDate": c.get("expires", -1)} for c in cookies]
    out.write_text(json.dumps(export, indent=1))
    out.chmod(0o600)
    return out


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, timeout=60)


def update_checkout() -> None:
    """Bring this checkout to origin/main and restart on the new code, when that cannot lose work."""
    if os.environ.get("AUTO_LOGIN_UPDATED"):
        return
    try:
        fetched = git("fetch", "-q", "origin", "main")
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[!] git fetch failed ({exc}); running the current code")
        return
    if fetched.returncode:
        print(f"[!] git fetch failed ({fetched.stderr.strip()[:200]}); running the current code")
        return
    head, target = git("rev-parse", "HEAD").stdout.strip(), git("rev-parse", "origin/main").stdout.strip()
    if head == target or git("merge-base", "--is-ancestor", "origin/main", "HEAD").returncode == 0:
        return
    detached = git("symbolic-ref", "-q", "HEAD").returncode != 0
    dirty = bool(git("status", "--porcelain", "--untracked-files=no").stdout.strip())
    if not detached or dirty:
        print("[!] this checkout is behind origin/main (on a branch or with local changes, so not updated)")
        return
    if (res := git("checkout", "-q", "origin/main")).returncode:
        print(f"[!] git checkout origin/main failed ({res.stderr.strip()[:200]}); running the current code")
        return
    print(f"[.] updated {ROOT.name} to origin/main {target[:7]}; restarting", flush=True)
    os.environ["AUTO_LOGIN_UPDATED"] = "1"
    os.execv(sys.executable, [sys.executable, *sys.argv])


async def main() -> int:
    parser = argparse.ArgumentParser(description="Log muse.ai accounts in by email code and import their cookies.")
    parser.add_argument("accounts", help="file with 'email|inbox url' lines")
    parser.add_argument("--only", action="append", help="log in only this email (repeatable)")
    parser.add_argument("--headless", action="store_true", help="hide the browser window")
    parser.add_argument("--no-import", action="store_true", help="only save data/cookies/<label>.json")
    parser.add_argument("--base", default="http://127.0.0.1:18610", help="museai server URL")
    parser.add_argument("--no-update", action="store_true", help="skip fetching origin/main")
    args = parser.parse_args()
    if not args.no_update:
        update_checkout()

    failed = []
    for email, inbox_url in read_accounts(args.accounts):
        if args.only and email not in args.only:
            continue
        label = email.partition("@")[0]
        try:
            cookies = await login(email, inbox_url, args.headless)
        except Exception as exc:  # one bad account must not stop the others
            print(f"[!] {email}: {exc}")
            failed.append(email)
            continue
        path = save_cookies(label, cookies)
        print(f"[+] {email}: logged in, cookies saved to {path.relative_to(ROOT)}")
        if not args.no_import:
            res = await asyncio.to_thread(subprocess.run, [sys.executable, str(ROOT / "scripts" / "import_account.py"), str(path),
                                  "--label", label, "--base", args.base, "--replace"])
            if res.returncode:
                failed.append(email)
    if failed:
        print(f"[!] failed: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
