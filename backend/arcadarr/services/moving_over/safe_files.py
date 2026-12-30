"""Reading another app's files safely: zips and XML.

A zip someone uploads is unpacked into a folder of its own, with limits:
- the total unpacked size and the number of files are capped (a small zip
  can unpack to terabytes);
- a name that would land outside the folder (``../``, an absolute path, a
  drive letter) or a link is refused;
- only the files an importer reads are unpacked (``wanted``).

XML is read with Python's own parser, and a file with a DOCTYPE or an
ENTITY is refused: none of these apps write one, and they're how XML bombs
and outside-file tricks work.
"""

from __future__ import annotations

import stat
import xml.etree.ElementTree as ET
import xml.parsers.expat as expat
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from ...words import tr

MAX_TOTAL_BYTES = 2 * 1024**3  # 2 GB unpacked
MAX_FILES = 50_000
# One gamelist or LaunchBox platform file. The biggest real ones (a full
# arcade set in LaunchBox) are tens of MB; reading streams, so memory follows
# what is kept (MAX_XML_ENTRIES games of a few fields), not the file.
MAX_XML_BYTES = 128 * 1024**2
MAX_XML_ELEMENTS = 5_000_000
MAX_XML_DEPTH = 32
MAX_XML_ENTRIES = 200_000
MAX_FIELD_CHARS = 2_000
MAX_XML_NAMES = 2_000  # different tag names, and different attribute names, a file
MAX_XML_ATTRS_PER_TAG = 16
MAX_XML_FIELDS = 500  # fields in one game
MAX_XML_UNHANDLED = 1024**2  # bytes fed with no tag, text or comment ending


class UnsafeFile(ValueError):
    """A file this importer won't read; the message is shown as is."""


def _member_path(name: str) -> PurePosixPath | None:
    """Where a zip member goes, inside the folder; None to refuse it."""
    clean = name.replace("\\", "/")
    if clean.startswith("/") or (len(clean) > 1 and clean[1] == ":"):
        return None
    parts = [p for p in PurePosixPath(clean).parts if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    return PurePosixPath(*parts)


def unpack(
    zip_path: Path,
    dest: Path,
    wanted: Callable[[str], bool],
    *,
    max_total: int = MAX_TOTAL_BYTES,
    max_files: int = MAX_FILES,
) -> int:
    """Unpack the wanted members of ``zip_path`` into ``dest``. Returns how
    many files came out. Raises UnsafeFile on a bad zip or a broken limit."""
    try:
        zf = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as e:
        raise UnsafeFile(tr("That file isn't a zip Arcadarr can open.")) from e
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    total = 0
    count = 0
    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise UnsafeFile(
                    tr(
                        "The zip has a link ({filename}); Arcadarr doesn't unpack links.",
                        filename=info.filename,
                    )
                )
            rel = _member_path(info.filename)
            if rel is None:
                raise UnsafeFile(
                    tr(
                        "The zip has a file that points outside its folder ({filename}).",
                        filename=info.filename,
                    )
                )
            if not wanted(str(rel)):
                continue
            count += 1
            if count > max_files:
                raise UnsafeFile(
                    tr("The zip has more than {max_files} files to read.", max_files=f"{max_files:,}")
                )
            target = (root / rel).resolve()
            if root not in target.parents:
                raise UnsafeFile(
                    tr(
                        "The zip has a file that points outside its folder ({filename}).",
                        filename=info.filename,
                    )
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            # Count what really comes out, not what the zip claims.
            with zf.open(info) as src, open(target, "wb") as out:
                while chunk := src.read(1024 * 1024):
                    total += len(chunk)
                    if total > max_total:
                        raise UnsafeFile(
                            tr("The zip unpacks to more than {value} GB.", value=max_total // 1024**3)
                        )
                    out.write(chunk)
    return count


def _check_xml(path: Path) -> None:
    """One cheap pass with expat before the real read, refusing what a list
    of games never has: a DOCTYPE or an entity in any encoding (asked of
    the parser, not the bytes, so UTF-16 is caught too), deep nesting, too
    many elements, many different tag or attribute names (the parser keeps
    every name it has seen until it goes, however much is cleared), too
    many fields in one game or attributes on one tag, and one giant tag,
    comment or text (over 1 MB fed with nothing to show for it)."""

    def refuse(why: str = "has a DOCTYPE; Arcadarr doesn't read those"):
        raise UnsafeFile(f"{path.name} {why}.")

    names: set[str] = set()
    attr_names: set[str] = set()
    children: list[int] = []
    count = text = fed = 0

    def start(name, attrs):
        nonlocal count, text, fed
        fed = text = 0
        count += 1
        if len(children) >= MAX_XML_DEPTH:
            refuse("is nested too deep to be a list of games")
        if count > MAX_XML_ELEMENTS:
            refuse("has too many entries to be a list of games")
        names.add(name)
        if len(names) > MAX_XML_NAMES:
            refuse("has too many different tags to be a list of games")
        if len(attrs) > MAX_XML_ATTRS_PER_TAG:
            refuse("has a tag with too many attributes")
        attr_names.update(attrs)
        if len(attr_names) > MAX_XML_NAMES:
            refuse("has too many different attributes to be a list of games")
        if len(children) >= 2:  # inside a game (the root's children)
            children[-1] += 1
            if children[-1] > MAX_XML_FIELDS:
                refuse("has a game with too many fields")
        children.append(0)

    def end(_name):
        nonlocal text, fed
        fed = text = 0
        children.pop()

    def chars(data):
        nonlocal text, fed
        fed = 0
        text += len(data)
        if text > MAX_XML_UNHANDLED:
            refuse("has a field too long to be part of a list of games")

    def other(*_):
        nonlocal fed
        fed = 0

    p = expat.ParserCreate()
    p.StartDoctypeDeclHandler = lambda *_: refuse()
    p.EntityDeclHandler = lambda *_: refuse()
    p.StartElementHandler = start
    p.EndElementHandler = end
    p.CharacterDataHandler = chars
    p.CommentHandler = other
    p.ProcessingInstructionHandler = other
    with path.open("rb") as fh:
        while chunk := fh.read(64 * 1024):
            p.Parse(chunk, False)
            fed += len(chunk)
            if fed > MAX_XML_UNHANDLED:
                refuse("has a tag, comment or text too long to be part of a list of games")
        p.Parse(b"", True)


def check_xml(path: Path) -> None:
    """Raise UnsafeFile unless ``path`` is safe to hand to ElementTree whole:
    not over MAX_XML_BYTES, and nothing _check_xml refuses (a DOCTYPE or an
    entity, deep nesting, too many elements)."""
    try:
        size = path.stat().st_size
    except OSError as e:
        raise UnsafeFile(tr("Can't read {name}.", name=path.name)) from e
    if size > MAX_XML_BYTES:
        raise UnsafeFile(tr("{name} is too big to be a list of games.", name=path.name))
    try:
        _check_xml(path)
    except expat.ExpatError as e:
        raise ET.ParseError(str(e)) from e


def read_entries(path: Path, tags: set[str], fields: set[str]) -> list[ET.Element]:
    """Each ``tags`` element of an XML file, as a small copy holding only its
    ``fields`` children (text cut at MAX_FIELD_CHARS). The file is checked
    first (_check_xml), then streamed: each element is cleared once read, so
    memory follows what is kept, not the size of the file."""
    try:
        size = path.stat().st_size
    except OSError as e:
        raise UnsafeFile(tr("Can't read {name}.", name=path.name)) from e
    if size > MAX_XML_BYTES:
        raise UnsafeFile(tr("{name} is too big to be a list of games.", name=path.name))
    out: list[ET.Element] = []
    try:
        _check_xml(path)
        root = None
        depth = inside = 0
        for event, el in ET.iterparse(path, events=("start", "end")):
            if event == "start":
                depth += 1
                inside += el.tag in tags
                if root is None:
                    root = el
                continue
            depth -= 1
            if el.tag in tags:
                inside -= 1
                if len(out) >= MAX_XML_ENTRIES:
                    raise UnsafeFile(tr("{name} has too many entries to be a list of games.", name=path.name))
                copy = ET.Element(el.tag)
                for child in el:
                    if child.tag in fields:
                        ET.SubElement(copy, child.tag).text = (child.text or "")[:MAX_FIELD_CHARS]
                out.append(copy)
                el.clear()
            elif not inside:
                el.clear()  # nothing outside a game is kept
            if depth == 1 and root is not None:
                root.clear()  # the root's other children too
    except (ET.ParseError, expat.ExpatError) as e:
        raise UnsafeFile(tr("{name} isn't readable XML ({e}).", name=path.name, e=e)) from e
    except OSError as e:
        raise UnsafeFile(tr("Can't read {name}.", name=path.name)) from e
    return out
