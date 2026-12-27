"""MessagePack as PES 2019 speaks it: the original spec, before str8/bin existed.

The game's decoder knows only raw strings (fixraw, raw16, raw32). A modern
library would emit 0xd9 / 0xc4 types that it cannot read, so this is separate.
Strings and bytes both encode to raw; raw decodes to str when valid UTF-8,
otherwise to bytes.

A map inside another value travels as raw too: it is packed on its own and those
bytes are the value. The game runs its unpacker again on each of them, and reads
stray memory if it finds a plain map there.
"""
import struct

MAX_DEPTH = 16


class MsgpackError(ValueError):
    pass


def pack(value):
    out = bytearray()
    _pack(value, out, 0)
    return bytes(out)


def _pack(v, out, depth):
    if depth > MAX_DEPTH:
        raise MsgpackError("nested too deeply")
    if v is None:
        out.append(0xC0)
    elif v is False:
        out.append(0xC2)
    elif v is True:
        out.append(0xC3)
    elif isinstance(v, int):
        _pack_int(v, out)
    elif isinstance(v, float):
        out += struct.pack(">Bd", 0xCB, v)
    elif isinstance(v, (str, bytes, bytearray)):
        raw = v.encode("utf-8") if isinstance(v, str) else bytes(v)
        _head(len(raw), out, 0xA0, 32, 0xDA, 0xDB)
        out += raw
    elif isinstance(v, (list, tuple)):
        _head(len(v), out, 0x90, 16, 0xDC, 0xDD)
        for item in v:
            _pack(item, out, depth + 1)
    elif isinstance(v, dict) and depth:
        inner = bytearray()
        _pack_map(v, inner, depth)
        _pack(inner, out, depth)
    elif isinstance(v, dict):
        _pack_map(v, out, depth)
    else:
        raise MsgpackError(f"cannot pack {type(v).__name__}")


def _pack_map(v, out, depth):
    _head(len(v), out, 0x80, 16, 0xDE, 0xDF)
    for key, item in v.items():
        _pack(key, out, depth + 1)
        _pack(item, out, depth + 1)


def _head(n, out, fix, fix_limit, tag16, tag32):
    if n < fix_limit:
        out.append(fix | n)
    elif n < 0x10000:
        out += struct.pack(">BH", tag16, n)
    else:
        out += struct.pack(">BI", tag32, n)


def _pack_int(v, out):
    if 0 <= v < 0x80:
        out.append(v)
    elif -32 <= v < 0:
        out.append(v & 0xFF)
    elif v >= 0:
        for tag, fmt, limit in ((0xCC, "B", 1 << 8), (0xCD, "H", 1 << 16),
                                (0xCE, "I", 1 << 32), (0xCF, "Q", 1 << 64)):
            if v < limit:
                out += struct.pack(">B" + fmt, tag, v)
                return
        raise MsgpackError("integer too large")
    else:
        for tag, fmt, limit in ((0xD0, "b", 1 << 7), (0xD1, "h", 1 << 15),
                                (0xD2, "i", 1 << 31), (0xD3, "q", 1 << 63)):
            if v >= -limit:
                out += struct.pack(">B" + fmt, tag, v)
                return
        raise MsgpackError("integer too small")


_SCALARS = {0xCA: "f", 0xCB: "d", 0xCC: "B", 0xCD: "H", 0xCE: "I", 0xCF: "Q",
            0xD0: "b", 0xD1: "h", 0xD2: "i", 0xD3: "q"}


def unpack(data):
    value, end = _unpack(data, 0, 0)
    if end != len(data):
        raise MsgpackError("trailing data")
    return value


def _inner_map(raw, depth):
    """A packed map is never valid UTF-8, so it always ends up here."""
    if raw[0] & 0xF0 == 0x80 or raw[0] in (0xDE, 0xDF):
        try:
            value, end = _unpack(raw, 0, depth + 1)
        except MsgpackError:
            return raw
        if end == len(raw):
            return value
    return raw


def _take(data, pos, n):
    if n > len(data) - pos:
        raise MsgpackError("truncated")
    return data[pos:pos + n], pos + n


def _length(data, pos, wide):
    raw, pos = _take(data, pos, 4 if wide else 2)
    return int.from_bytes(raw, "big"), pos


def _unpack(data, pos, depth):
    if depth > MAX_DEPTH:
        raise MsgpackError("nested too deeply")
    head, pos = _take(data, pos, 1)
    t = head[0]
    if t < 0x80:
        return t, pos
    if t >= 0xE0:
        return t - 256, pos
    if t in (0xC0, 0xC2, 0xC3):
        return {0xC0: None, 0xC2: False, 0xC3: True}[t], pos
    if t in _SCALARS:
        fmt = ">" + _SCALARS[t]
        raw, pos = _take(data, pos, struct.calcsize(fmt))
        return struct.unpack(fmt, raw)[0], pos
    if t & 0xE0 == 0xA0 or t in (0xDA, 0xDB):
        n = t & 0x1F
        if t >= 0xDA:
            n, pos = _length(data, pos, t == 0xDB)
        raw, pos = _take(data, pos, n)
        try:
            return raw.decode("utf-8"), pos
        except UnicodeDecodeError:
            return _inner_map(bytes(raw), depth), pos
    if t & 0xF0 == 0x90 or t in (0xDC, 0xDD):
        n = t & 0x0F
        if t >= 0xDC:
            n, pos = _length(data, pos, t == 0xDD)
        if n > len(data) - pos:
            raise MsgpackError("array longer than message")
        items = []
        for _ in range(n):
            item, pos = _unpack(data, pos, depth + 1)
            items.append(item)
        return items, pos
    if t & 0xF0 == 0x80 or t in (0xDE, 0xDF):
        n = t & 0x0F
        if t >= 0xDE:
            n, pos = _length(data, pos, t == 0xDF)
        if n > len(data) - pos:
            raise MsgpackError("map longer than message")
        result = {}
        for _ in range(n):
            key, pos = _unpack(data, pos, depth + 1)
            if isinstance(key, (list, dict)):
                raise MsgpackError("unsupported map key")
            result[key], pos = _unpack(data, pos, depth + 1)
        return result, pos
    raise MsgpackError(f"unknown type 0x{t:02x}")
