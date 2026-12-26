"""The time text of a scheduled TikTok row, with and without a year, reads back as the time that was set."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

TIKTOK = Path(__file__).parents[1] / "tools/postq/ext/adapters/tiktok.js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


def row_time(line, now="2026-12-26T15:00:00Z"):
    src = TIKTOK.read_text(encoding="utf-8")
    fn = re.search(r"^  function rowTime\(s\) \{.*?^  \}", src, re.M | re.S)[0]
    months = re.search(r"^  const MONTHS = .*$", src, re.M)[0]
    js = f"""{months}
      const Real = Date; const now = Real.parse({json.dumps(now)});
      globalThis.Date = class extends Real {{ constructor(...a) {{ super(...(a.length ? a : [now])); }} static now() {{ return now; }} }};
      {fn}
      const at = rowTime({json.dumps(line)});
      console.log(Number.isNaN(at) ? 'NaN' : new Real(at).toISOString());"""
    return subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout.strip()


@pytest.mark.parametrize("line, want", [
    ("Jan 1, 2027, 6:30 PM (GMT+7) Saigon", "2027-01-01T11:30:00.000Z"),  # next year: TikTok writes the year
    ("Dec 31, 6:30 PM (GMT+7) Saigon", "2026-12-31T11:30:00.000Z"),
    ("Jan 2, 7:00 AM (GMT+5:30) Kolkata", "2027-01-02T01:30:00.000Z"),  # no year: the nearest one
    ("Dec 30, 2027, 12:00 AM (GMT-5) New York", "2027-12-30T05:00:00.000Z"),
    ("Draft", "NaN"),
])
def test_row_time(line, want):
    assert row_time(line) == want
