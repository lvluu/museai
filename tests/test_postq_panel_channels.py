"""The popup's channel filter offers every section of the dashboard, and files each postq account under its own."""
import json
import re
import shutil
import subprocess
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

from museai.api.routes import posting

ROOT = Path(__file__).parents[1]
PANEL = (ROOT / "tools/postq/ext/panel.js").read_text(encoding="utf-8")
postq = SourceFileLoader("postq_cli", str(ROOT / "tools/postq/postq")).load_module()


def _node(expr):
    src = "\n".join(re.search(rf"^const {name} = .*;$", PANEL, re.M)[0] for name in ("CHANS", "ACCOUNT_CHAN", "chanOf"))
    out = subprocess.run(["node", "-e", f"{src}\nconsole.log(JSON.stringify({expr}))"],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_the_filter_offers_every_dashboard_section():
    assert {c for c, _ in _node("CHANS")} == set(posting.CHANNELS)


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_an_item_without_a_channel_is_filed_by_its_account():
    for name, s in postq.SERIES.items():
        if s.get("channel") != "english":
            continue
        for account in (s["account"], s["tiktok_account"], s["meta"]["account"]):
            assert _node(f"chanOf({{ account: {json.dumps(account)} }})") == "english", (name, account)
