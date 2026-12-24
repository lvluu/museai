"""The TikTok adapter finds the upload page's file input, whichever way TikTok writes its accept list."""
import re
from pathlib import Path

import pytest

TIKTOK = Path(__file__).parents[1] / "tools/postq/ext/adapters/tiktok.js"
FILES = ".mp4,.mov,.mkv,.webm,.m4v,.avi,.wmv,.mpg,.mpeg"  # TikTok Studio since 2026-12-24


def accepts(key):
    line = re.search(rf"^\s*{key}: \[(.*)\],", TIKTOK.read_text(encoding="utf-8"), re.M)[1]
    return [a or b for a, b in re.findall(r'accept\*=(?:"([^"]+)"|(\w+))\]', line)]


@pytest.mark.parametrize("accept", ["video/*", FILES])
def test_video_input_is_found(accept):
    assert any(part in accept for part in accepts("videoInput"))


def test_cover_input_does_not_match_the_video_input():
    assert accepts("coverInput") and not any(part in FILES for part in accepts("coverInput"))
