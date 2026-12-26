"""Schedule picker: Studio sets the time back to 12:00 AM some seconds after a date change; the wanted time must win."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ADAPTER = Path(__file__).parent.parent / "tools" / "postq" / "ext" / "adapters" / "youtube.js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")

# setWhen on a fake picker with a fake clock: `delay` ms after a date change the time falls back to midnight.
HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [, file, shownDate, delay, stuck] = process.argv;
let now = 0, resets = [], dates = 0, stored = '12:00 AM'; // stored: what Studio saves, taken from the field on blur
const time = { value: '12:00 AM', focus() {}, blur() {}, dispatchEvent: (e) => { if (e.type === 'blur') stored = time.value; } };
const trigger = { innerText: shownDate, click() {} };
const dateInput = { closest: () => ({ dispatchEvent: () => { dates += 1; trigger.innerText = dateInput.value; resets.push(now + +delay); } }) };
const el = (sel) => { const s = String(sel); return s.includes('trigger') ? trigger : s.includes('time-of-day') ? time : s.includes('date-picker') ? dateInput : null; };
const lib = { visible: () => true, $: el, waitFor: async (s) => el(s), typeInto() {}, key() {}, takeFile() {}, attach() {},
  setValue: (e, v) => { if (!(stuck && e === time)) e.value = v; },
  sleep: async (ms) => { now += ms; resets = resets.filter((t) => t > now || (time.value = stored = '12:00 AM', false)); } };
const ctx = { console, Event: class {}, FocusEvent: class { constructor(type) { this.type = type; } }, postqLib: lib, postqAdapters: {}, document: { hasFocus: () => false, documentElement: { lang: 'en' }, querySelectorAll: () => [], querySelector: () => null } };
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(file, 'utf8'), ctx);
ctx.postqAdapters.youtube.setWhen(new Date(2027, 0, 1, 18, 30)).then(() => ({}), (e) => ({ error: e.message }))
  .then((r) => console.log(JSON.stringify({ ...r, date: trigger.innerText, time: time.value, stored, dates, late: resets.length })));
"""


def set_when(shown_date, delay, stuck=False):
    out = subprocess.run(["node", "-e", HARNESS, str(ADAPTER), shown_date, str(delay), "1" if stuck else ""],
                         capture_output=True, text=True, check=True, env={**os.environ, "TZ": "Asia/Ho_Chi_Minh"}).stdout
    return json.loads(out)


@pytest.mark.parametrize("delay", [100, 1400, 4500])
def test_the_time_survives_a_reset_that_lands_late(delay):
    res = set_when("Dec 27, 2026", delay)
    assert (res["date"], res["time"], res["stored"], res["late"]) == ("Jan 1, 2027", "6:30 PM", "6:30 PM", 0) and "error" not in res


def test_a_date_that_is_right_is_not_set_again():
    res = set_when("Jan 1, 2027", 100)
    assert res["dates"] == 0 and res["stored"] == "6:30 PM"


@pytest.mark.parametrize("shown", ["Jan 11, 2027", "Jan 21, 2027", "Jan 1, 2026"])
def test_another_date_is_set(shown):
    assert set_when(shown, 100)["date"] == "Jan 1, 2027"


def test_a_time_that_never_takes_fails():
    assert 'time reads back as "12:00 AM", wanted 6:30 PM' in set_when("Dec 27, 2026", 100, stuck=True)["error"]
