"""Read-only access to 7-Zip archives (.pk7), with the parts of zipfile.ZipFile that archive.py uses.

Python's own lzma, bz2 and zlib do the decompression. Files packed with PPMd, BCJ2 or a password are left out of the
list, as if they weren't there. In a "solid" archive many files share one compressed block, and reaching one of them
means unpacking everything ahead of it.
"""
from __future__ import annotations

import bz2
import io
import lzma
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from zipfile import BadZipFile

EXTS = {".pk7", ".ipk7", ".7z"}
MAGIC = b"7z\xbc\xaf\x27\x1c"
_HEADER_LIMIT = 64 * 1024 * 1024
_DICT_LIMIT = 512 * 1024 * 1024  # what unpacking may take in memory; 7-Zip's "ultra" uses 64 MB
_KEEP_BLOCK = 64 * 1024 * 1024  # a block up to this size is unpacked once and kept while the archive is open
_CHUNK = 256 * 1024
_STEP = 4 * 1024 * 1024  # unpacked at a time: a few bytes can hold gigabytes of zeros


@dataclass
class _Block:
    """A 7-Zip "folder": one packed stream and how to unpack it."""

    coders: list[tuple[bytes, bytes]] = field(default_factory=list)  # (method, properties), from the output inwards
    linear: bool = True  # False when several streams are mixed, as BCJ2 does
    sizes: list[int] = field(default_factory=list)
    main: int = 0  # which of the sizes is the finished one
    offset: int = 0
    packed: int = 0

    @property
    def size(self) -> int:
        return self.sizes[self.main]


@dataclass(frozen=True)
class Info:
    filename: str
    file_size: int
    CRC: int | None
    block: _Block | None
    start: int = 0


class _Cursor:
    def __init__(self, data: bytes) -> None:
        self.data, self.at = data, 0

    def take(self, count: int) -> bytes:
        if count < 0 or self.at + count > len(self.data):
            raise BadZipFile("7z header ends too soon")
        out = self.data[self.at:self.at + count]
        self.at += count
        return out

    def byte(self) -> int:
        return self.take(1)[0]

    def number(self) -> int:
        """The leading 1 bits of the first byte say how many more follow; its other bits are the highest ones."""
        first = self.byte()
        extra = 8 - (first ^ 0xFF).bit_length()
        low = int.from_bytes(self.take(extra), "little")
        return low if extra == 8 else low | ((first & (0x7F >> extra)) << (8 * extra))

    def count(self) -> int:
        n = self.number()
        if n > 1_000_000:
            raise BadZipFile("7z header lists too many items")
        return n

    def bits(self, count: int) -> list[bool]:
        raw = self.take((count + 7) // 8)
        return [bool(raw[i // 8] & (0x80 >> i % 8)) for i in range(count)]

    def crcs(self, count: int) -> list[int | None]:
        known = [True] * count if self.byte() else self.bits(count)
        return [struct.unpack("<I", self.take(4))[0] if k else None for k in known]


def _read_block(cur: _Cursor) -> _Block:
    block = _Block()
    coders, ins = [], []
    for _ in range(cur.count()):
        flags = cur.byte()
        method = cur.take(flags & 0x0F)
        n_in, n_out = (cur.count(), cur.count()) if flags & 0x10 else (1, 1)
        coders.append((method, cur.take(cur.count()) if flags & 0x20 else b""))
        ins.append(n_in)
        block.linear = block.linear and n_in == n_out == 1
        block.sizes += [0] * n_out
    if not coders or len(coders) > 32 or sum(ins) > 32 or len(block.sizes) > 32:
        raise BadZipFile("unexpected 7z methods")
    pairs = dict((cur.count(), cur.count()) for _ in range(len(block.sizes) - 1))  # input -> the output that feeds it
    streams = sum(ins) - len(pairs)
    if streams > 1:
        for _ in range(streams):
            cur.count()
    block.main = next((i for i in range(len(block.sizes)) if i not in pairs.values()), 0)
    if block.linear:
        at: int | None = block.main
        while at is not None and len(block.coders) < len(coders):
            if at >= len(coders):
                raise BadZipFile("unexpected 7z methods")
            block.coders.append(coders[at])
            at = pairs.get(at)
    block.packed = max(1, streams)  # how many packed streams it takes, until their sizes are known
    return block


def _read_streams(cur: _Cursor) -> tuple[list[_Block], list[list[tuple[int, int | None]]]]:
    """The blocks, and for each one the (size, CRC) of the files in it."""
    blocks: list[_Block] = []
    packed: list[int] = []
    crcs: list[int | None] = []
    start = 0
    files: list[list[tuple[int, int | None]]] | None = None
    while (kind := cur.byte()) != 0x00:
        if kind == 0x06:  # packed streams
            start, count = cur.number(), cur.count()
            while (part := cur.byte()) != 0x00:
                if part == 0x09:
                    packed = [cur.number() for _ in range(count)]
                elif part == 0x0A:
                    cur.crcs(count)
                else:
                    raise BadZipFile("unexpected 7z header")
        elif kind == 0x07:  # how to unpack them
            if cur.byte() != 0x0B:
                raise BadZipFile("unexpected 7z header")
            count = cur.count()
            if cur.byte():
                raise BadZipFile("unexpected 7z header")
            blocks = [_read_block(cur) for _ in range(count)]
            crcs = [None] * count
            while (part := cur.byte()) != 0x00:
                if part == 0x0C:
                    for block in blocks:
                        block.sizes = [cur.number() for _ in block.sizes]
                elif part == 0x0A:
                    crcs = cur.crcs(count)
                else:
                    raise BadZipFile("unexpected 7z header")
        elif kind == 0x08:  # the files in each block
            files = _read_substreams(cur, blocks, crcs)
        else:
            raise BadZipFile("unexpected 7z header")
    at, used = 32 + start, 0
    for block in blocks:
        streams = packed[used:used + block.packed]
        used += block.packed
        block.offset, block.packed = at, sum(streams)
        at += block.packed
    return blocks, files if files is not None else [[(b.size, c)] for b, c in zip(blocks, crcs)]


def _read_substreams(cur: _Cursor, blocks: list[_Block], crcs: list[int | None]) -> list[list[tuple[int, int | None]]]:
    counts = [1] * len(blocks)
    part = cur.byte()
    if part == 0x0D:
        counts = [cur.count() for _ in blocks]
        part = cur.byte()
    sizes: list[list[int]] = []
    for block, count in zip(blocks, counts):
        own = [cur.number() for _ in range(count - 1)] if part == 0x09 else []
        if count:
            own.append(block.size - sum(own))  # the last one isn't written down
        if len(own) != count or any(s < 0 for s in own):
            raise BadZipFile("7z file sizes don't add up")
        sizes.append(own)
    if part == 0x09:
        part = cur.byte()
    single = [c if count == 1 else None for c, count in zip(crcs, counts)]
    found: list[int | None] = []
    while part != 0x00:
        if part != 0x0A:
            raise BadZipFile("unexpected 7z header")
        found = cur.crcs(sum(n for n, c in zip(counts, single) if c is None))
        part = cur.byte()
    rest = iter(found)
    return [[(s, c if c is not None else next(rest, None)) for s in own] for own, c in zip(sizes, single)]


def _filters(coders: list[tuple[bytes, bytes]]) -> list[dict] | None:
    """The chain as liblzma wants it, or None when it can't do it."""
    out: list[dict] = []
    for i, (method, props) in enumerate(coders):
        last = i == len(coders) - 1
        if method == b"\x21" and last and len(props) == 1 and props[0] <= 40:
            bits = props[0]
            out.append({"id": lzma.FILTER_LZMA2, "dict_size": 0xFFFFFFFF if bits == 40 else (2 | bits & 1) << (bits // 2 + 11)})
        elif method == b"\x03\x01\x01" and last and len(props) == 5 and props[0] < 225:
            packed, size = struct.unpack("<BI", props)
            out.append({"id": lzma.FILTER_LZMA1, "dict_size": max(4096, size), "lc": packed % 9, "lp": packed // 9 % 5, "pb": packed // 45})
        elif method == b"\x03" and not last and len(props) == 1:
            out.append({"id": lzma.FILTER_DELTA, "dist": props[0] + 1})
        elif method in (b"\x04", b"\x03\x03\x01\x03") and not last:
            out.append({"id": lzma.FILTER_X86})
        else:
            return None
    return out if out and out[-1]["dict_size"] <= _DICT_LIMIT else None


def _readable(block: _Block) -> bool:
    if not block.linear or not block.coders:
        return False
    return (len(block.coders) == 1 and block.coders[0][0] in (b"\x00", b"\x04\x01\x08", b"\x04\x02\x02")) or _filters(block.coders) is not None


class _Copy:
    eof, needs_input = False, True

    def decompress(self, data: bytes, limit: int) -> bytes:
        return data


class _Deflate:
    """zlib with the interface of the other two."""

    def __init__(self) -> None:
        self.engine = zlib.decompressobj(-15)
        self.needs_input = True

    @property
    def eof(self) -> bool:
        return self.engine.eof

    def decompress(self, data: bytes, limit: int) -> bytes:
        out = self.engine.decompress(self.engine.unconsumed_tail + data, limit)
        self.needs_input = len(out) < limit
        return out


def _decompressor(block: _Block):
    method = block.coders[0][0]
    if len(block.coders) == 1:
        if method == b"\x00":
            return _Copy()
        if method == b"\x04\x01\x08":
            return _Deflate()
        if method == b"\x04\x02\x02":
            return bz2.BZ2Decompressor()
    return lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=_filters(block.coders))


class _BlockReader(io.RawIOBase):
    """A block's unpacked bytes, from front to back. Going back starts over."""

    def __init__(self, path: Path, block: _Block) -> None:
        self.f = path.open("rb")
        self.block = block
        self._start()

    def _start(self) -> None:
        self.f.seek(self.block.offset)
        self.left, self.at, self.ready, self.used = self.block.packed, 0, b"", 0
        self.engine = _decompressor(self.block)

    def readable(self) -> bool:
        return True

    def _more(self) -> bool:
        while not self.engine.eof:
            data = b""
            if self.engine.needs_input:
                data = self.f.read(min(_CHUNK, self.left))
                if not data:
                    return False
                self.left -= len(data)
            try:
                self.ready, self.used = self.engine.decompress(data, _STEP), 0
            except (lzma.LZMAError, zlib.error, OSError, ValueError) as exc:
                raise BadZipFile(f"damaged 7z data: {exc}") from exc
            if self.ready:
                return True
        return False

    def take(self, count: int, keep: bool = True) -> bytes:
        parts = []
        while count > 0 and (self.used < len(self.ready) or self._more()):
            part = self.ready[self.used:self.used + count] if keep else b""
            step = min(count, len(self.ready) - self.used)
            self.used += step
            self.at += step
            count -= step
            if keep:
                parts.append(part)
        return b"".join(parts)

    def move(self, target: int) -> None:
        if target < self.at:
            self._start()
        self.take(target - self.at, keep=False)

    def close(self) -> None:
        self.f.close()
        super().close()


class _Member(io.RawIOBase):
    """One file inside a block too big to keep in memory."""

    def __init__(self, path: Path, info: Info) -> None:
        self.reader, self.info, self.pos = _BlockReader(path, info.block), info, 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.pos, io.SEEK_END: self.info.file_size}[whence]
        self.pos = max(0, min(self.info.file_size, base + offset))
        return self.pos

    def read(self, size: int = -1) -> bytes:
        left = self.info.file_size - self.pos
        count = left if size is None or size < 0 else min(size, left)
        if count <= 0:
            return b""
        self.reader.move(self.info.start + self.pos)
        data = self.reader.take(count)
        self.pos += len(data)
        return data

    def close(self) -> None:
        self.reader.close()
        super().close()


class SevenZipFile:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._kept: tuple[_Block, bytes] | None = None
        self._reader: _BlockReader | None = None
        try:
            self._infos = {i.filename: i for i in self._read_list()}
        except (struct.error, IndexError, UnicodeDecodeError, MemoryError, OverflowError) as exc:
            raise BadZipFile(f"damaged 7z header: {exc}") from exc

    def _read_list(self) -> list[Info]:
        with self.path.open("rb") as f:
            head = f.read(32)
            if len(head) < 32 or head[:6] != MAGIC:
                raise BadZipFile("not a 7z file")
            offset, size, crc = struct.unpack("<QQI", head[12:32])
            if not size:
                return []
            if size > _HEADER_LIMIT:
                raise BadZipFile("7z header too big")
            f.seek(32 + offset)
            data = f.read(size)
        if len(data) != size or zlib.crc32(data) != crc:
            raise BadZipFile("damaged 7z header")
        cur = _Cursor(data)
        for _ in range(4):  # the list is usually packed too
            kind = cur.byte()
            if kind == 0x01:
                return self._read_files(cur)
            if kind != 0x17:
                break
            blocks, _files = _read_streams(cur)
            if len(blocks) != 1 or not _readable(blocks[0]) or blocks[0].size > _HEADER_LIMIT:
                break
            with _BlockReader(self.path, blocks[0]) as reader:
                cur = _Cursor(reader.take(blocks[0].size))
        raise BadZipFile("unexpected 7z header")

    @staticmethod
    def _read_files(cur: _Cursor) -> list[Info]:
        blocks: list[_Block] = []
        held: list[list[tuple[int, int | None]]] = []
        names: list[str] = []
        empty: list[bool] = []
        while (kind := cur.byte()) != 0x00:
            if kind == 0x04:
                blocks, held = _read_streams(cur)
            elif kind == 0x05:
                count = cur.count()
                empty = [False] * count
                while (part := cur.byte()) != 0x00:
                    data = _Cursor(cur.take(cur.number()))
                    if part == 0x0E:
                        empty = data.bits(count)
                    elif part == 0x11:
                        if data.byte():
                            raise BadZipFile("unexpected 7z header")
                        names = data.data[1:].decode("utf-16-le").split("\0")[:count]
            else:
                raise BadZipFile("unexpected 7z header")
        out: list[Info] = []
        stored = iter([(block, start, size, crc) for block, sizes in zip(blocks, held)
                       for start, (size, crc) in zip(_starts(sizes), sizes)])
        for name, nothing in zip(names, empty):
            if nothing:
                continue  # a folder, or a file without content
            block, start, size, crc = next(stored, (None, 0, 0, None))
            if block is not None and _readable(block):
                out.append(Info(name.replace("\\", "/"), size, crc, block, start))
        return out

    def namelist(self) -> list[str]:
        return list(self._infos)

    def getinfo(self, name: str) -> Info:
        return self._infos[name]

    def read(self, name: str) -> bytes:
        info = self._infos[name]
        block = info.block
        if block.size <= _KEEP_BLOCK:
            if self._kept is None or self._kept[0] is not block:
                with _BlockReader(self.path, block) as reader:
                    self._kept = (block, reader.take(block.size))
            data = self._kept[1][info.start:info.start + info.file_size]
        else:
            if self._reader is None or self._reader.block is not block:
                self._drop_reader()
                self._reader = _BlockReader(self.path, block)
            self._reader.move(info.start)
            data = self._reader.take(info.file_size)
        if len(data) != info.file_size or (info.CRC is not None and zlib.crc32(data) != info.CRC):
            raise BadZipFile(f"damaged file in 7z: {name}")
        return data

    def open(self, name: str) -> io.IOBase:
        info = self._infos[name]
        return io.BytesIO(self.read(name)) if info.block.size <= _KEEP_BLOCK else _Member(self.path, info)

    def _drop_reader(self) -> None:
        if self._reader is not None:
            self._reader.close()
            self._reader = None

    def close(self) -> None:
        self._kept = None
        self._drop_reader()

    def __enter__(self) -> SevenZipFile:
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def _starts(sizes: list[tuple[int, int | None]]) -> list[int]:
    out, at = [], 0
    for size, _ in sizes:
        out.append(at)
        at += size
    return out


def is_7z(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(6) == MAGIC
    except OSError:
        return False
