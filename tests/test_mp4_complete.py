from museai.core.media import mp4_complete

FTYP = b"\x00\x00\x00\x10ftypisom\x00\x00\x02\x00"
MOOV = b"\x00\x00\x00\x08moov"
MDAT = b"\x00\x00\x00\x0cmdat1234"


def test_whole_file_is_complete():
    assert mp4_complete(FTYP + MDAT + MOOV)


def test_cut_off_mdat_is_incomplete():
    assert not mp4_complete(FTYP + MOOV + MDAT[:-2])


def test_missing_moov_is_incomplete():
    assert not mp4_complete(FTYP + MDAT)


def test_empty_and_garbage_are_incomplete():
    assert not mp4_complete(b"")
    assert not mp4_complete(b"<html>error</html>")
