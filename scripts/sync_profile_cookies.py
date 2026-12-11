#!/usr/bin/env python3
"""
sync_profile_cookies.py — Pull fresh muse.ai session cookies out of each /profiles browser's
own already-logged-in Chromium profile (read over its CDP debug port, never a new login) and
push them into the matching account in museai's pool; a profile with no matching account yet
becomes a new one. Stops any browser it had to launch itself to read it.

Usage:
    uv run python scripts/sync_profile_cookies.py [--base-url http://127.0.0.1:18610]
                                                    [--profile NAME ...]
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import urllib.parse
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from museai.drivers.browser.cdp import CDPSession  # noqa: E402
from museai.upstream.muse import SESSION_COOKIES, parse_cookie_export  # noqa: E402


async def _cookies_from_cdp(cdp_url: str, http: httpx.AsyncClient) -> list[dict]:
    targets = (await http.get(f"{cdp_url}/json/list")).json()
    page = next(
        (t for t in targets if t.get("type") == "page" and "muse.ai" in t.get("url", "")), None
    )
    page = page or next((t for t in targets if t.get("type") == "page"), None)
    if page is None:
        raise RuntimeError("no open page in this profile's browser")
    session = await CDPSession.connect(page["webSocketDebuggerUrl"])
    try:
        await session.send("Network.enable")
        res = await session.send("Network.getCookies", {"urls": ["https://muse.ai"]})
        return res["cookies"]
    finally:
        await session.close()


async def sync_one(
    http: httpx.AsyncClient,
    base_url: str,
    admin_headers: dict,
    name: str,
    profile: dict,
    accounts_by_label: dict,
) -> str:
    quoted = urllib.parse.quote(name, safe="")
    started = False
    cdp_url = profile["cdp_url"]
    if not profile["running"]:
        r = await http.post(f"{base_url}/profiles/{quoted}/launch")
        r.raise_for_status()
        cdp_url = r.json()["cdp_url"]
        started = True
        await asyncio.sleep(4)  # let the tab finish loading muse.ai before reading cookies

    try:
        raw_cookies = await _cookies_from_cdp(cdp_url, http)
    finally:
        if started:
            await http.post(f"{base_url}/profiles/{quoted}/stop")

    cookies, expires = parse_cookie_export(raw_cookies)
    missing = [c for c in SESSION_COOKIES if not cookies.get(c)]
    if missing:
        return f"{name}: still not logged in (missing {', '.join(missing)})"

    acc = accounts_by_label.get(name)
    if acc is not None:
        await http.patch(
            f"{base_url}/admin/accounts/{acc['id']}",
            headers=admin_headers,
            json={"cookies": cookies, "cookie_expires": expires},
        )
        check = (
            await http.post(f"{base_url}/admin/accounts/{acc['id']}/renew", headers=admin_headers)
        ).json()
        result = f"{name}: refreshed {acc['id']} -> {check}"
    else:
        r = await http.post(
            f"{base_url}/dashboard/accounts", params={"label": name}, json=raw_cookies
        )
        r.raise_for_status()
        body = r.json()
        check = body["check"]
        result = f"{name}: added new account {body['account']['id']} -> {check}"

    if check.get("ok"):
        # The renew check against muse.ai itself just confirmed this: correct the Login
        # status column to match, the same way it corrects itself to "No" on expiry.
        await http.put(
            f"{base_url}/profiles/data/{quoted}",
            json={
                "label": profile.get("label", ""),
                "logged_in": True,
                "verified": profile.get("verified", False),
            },
        )
    return result


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-url", default="http://127.0.0.1:18610")
    ap.add_argument("--profile", action="append", help="sync only this profile (repeatable)")
    args = ap.parse_args()

    admin_key = (ROOT / "data" / "api_key").read_text(encoding="utf-8").strip()
    admin_headers = {"Authorization": f"Bearer {admin_key}"}

    async with httpx.AsyncClient(timeout=30) as http:
        profiles = (await http.get(f"{args.base_url}/profiles/data")).json()["profiles"]
        accounts = (
            await http.get(f"{args.base_url}/admin/accounts", headers=admin_headers)
        ).json()["data"]
        accounts_by_label = {a["label"]: a for a in accounts if a["label"]}

        wanted = set(args.profile) if args.profile else None
        for p in profiles:
            if wanted is not None and p["name"] not in wanted:
                continue
            try:
                print(
                    await sync_one(
                        http, args.base_url, admin_headers, p["name"], p, accounts_by_label
                    )
                )
            except Exception as exc:  # noqa: BLE001
                print(f"{p['name']}: FAILED - {exc}")


if __name__ == "__main__":
    asyncio.run(main())
