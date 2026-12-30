"""Read a .torrent file's info hash without any third-party library.

Arcadarr downloads .torrent files itself (see download/qbittorrent.py), so it
needs the info hash that qBittorrent will use as the torrent's id. For a v1 or hybrid torrent that is
the SHA-1 of the bencoded "info" dictionary, byte for byte as it appears in
the file. A pure v2 torrent (no "pieces" key, "meta version" 2) is identified
by the first 40 hex digits of the SHA-256 instead, as qBittorrent does.
"""

from __future__ import annotations

import hashlib


def _skip(data: bytes, i: int) -> int:
    """Return the index just past the bencoded value that starts at i."""
    c = data[i : i + 1]
    if c == b"i":
        return data.index(b"e", i) + 1
    if c in (b"l", b"d"):
        i += 1
        while data[i : i + 1] != b"e":
            if i >= len(data):
                raise ValueError("unterminated list or dictionary")
            i = _skip(data, i)
        return i + 1
    if c.isdigit():
        colon = data.index(b":", i)
        end = colon + 1 + int(data[i:colon])
        if end > len(data):
            raise ValueError("string runs past the end")
        return end
    raise ValueError(f"not bencode at byte {i}")


def _info_span(data: bytes) -> tuple[int, int]:
    if data[:1] != b"d":
        raise ValueError("not a bencoded dictionary")
    i = 1
    while data[i : i + 1] != b"e":
        if i >= len(data):
            raise ValueError("unterminated top-level dictionary")
        colon = data.index(b":", i)
        key_end = colon + 1 + int(data[i:colon])
        key = data[colon + 1 : key_end]
        start = key_end
        i = _skip(data, start)
        if key == b"info":
            return start, i
    raise ValueError("no info dictionary")


def torrent_info_hash(data: bytes) -> str:
    """Info hash (lower-case hex) of a .torrent file. Raises ValueError if the
    bytes are not a torrent file."""
    start, end = _info_span(data)
    info = data[start:end]
    is_pure_v2 = b"6:pieces" not in info and b"12:meta versioni2e" in info
    if is_pure_v2:
        return hashlib.sha256(info).hexdigest()[:40]
    # (a v1 torrent's info hash is SHA-1 by the BitTorrent spec; clients look it up by that)
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    return hashlib.sha1(info, usedforsecurity=False).hexdigest()


def looks_like_torrent(data: bytes) -> bool:
    try:
        torrent_info_hash(data)
        return True
    except (ValueError, IndexError):
        return False


def torrent_name(data: bytes) -> str | None:
    """The torrent's "name" (its file or top folder name), or None."""
    try:
        start, end = _info_span(data)
    except (ValueError, IndexError):
        return None
    info = data[start:end]
    i = 1
    while i < len(info) and info[i : i + 1] != b"e":
        colon = info.index(b":", i)
        key_end = colon + 1 + int(info[i:colon])
        key = info[colon + 1 : key_end]
        value_end = _skip(info, key_end)
        if key == b"name" and info[key_end : key_end + 1].isdigit():
            vcolon = info.index(b":", key_end)
            return info[vcolon + 1 : value_end].decode("utf-8", "replace")
        i = value_end
    return None
