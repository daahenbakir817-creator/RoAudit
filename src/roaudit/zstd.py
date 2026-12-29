"""A small Zstandard decoder for Python versions without ``compression.zstd`` (before 3.14).

Implements RFC 8878 for single frames without dictionaries, which is what Roblox writes.
Checksums are skipped. It is slow, so callers pass a limit when they need only the start.
"""

from __future__ import annotations

_LL_BASE = [*range(16), 16, 18, 20, 22, 24, 28, 32, 40, 48, 64, 128, 256, 512, 1024, 2048, 4096, 8192,
            16384, 32768, 65536]  # fmt: skip
_LL_BITS = [*[0] * 16, 1, 1, 1, 1, 2, 2, 3, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
_ML_BASE = [*range(3, 35), 35, 37, 39, 41, 43, 47, 51, 59, 67, 83, 99, 131, 259, 515, 1027, 2051, 4099,
            8195, 16387, 32771, 65539]  # fmt: skip
_ML_BITS = [*[0] * 32, 1, 1, 1, 1, 2, 2, 3, 3, 4, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
_LL_DEFAULT = [4, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 3, 2, 1, 1, 1, 1,
               1, -1, -1, -1, -1]  # fmt: skip
_ML_DEFAULT = [1, 4, 3, 2, 2, 2, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
               1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1, -1, -1]  # fmt: skip
_OF_DEFAULT = [1, 1, 1, 1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1]


class _Backward:
    """Reads bits from the end of a buffer towards its start, through a small window."""

    __slots__ = ("data", "position", "window", "have", "left")

    def __init__(self, data: bytes) -> None:
        if not data or not data[-1]:
            raise ValueError("corrupt zstd bit stream")
        self.have = data[-1].bit_length() - 1
        self.window = data[-1] & ((1 << self.have) - 1)
        self.position = len(data) - 1
        self.data = data
        #: Unread bits. Negative after reading past the start, which yields zero bits.
        self.left = self.position * 8 + self.have

    def read(self, count: int) -> int:
        self.left -= count
        if self.have < count:
            take = min(self.position, 32)
            self.position -= take
            piece = self.data[self.position : self.position + take]
            self.window = (self.window << (take * 8)) | int.from_bytes(piece, "little")
            self.have += take * 8
            if self.have < count:
                self.window <<= count - self.have
                self.have = count
        self.have -= count
        value = self.window >> self.have
        self.window &= (1 << self.have) - 1
        return value


def _fse_table(counts: list[int], log: int) -> list[tuple[int, int, int]]:
    """Return ``(symbol, bits, baseline)`` for every state."""
    size = 1 << log
    symbols = [0] * size
    high = size
    for symbol, count in enumerate(counts):
        if count == -1:
            high -= 1
            symbols[high] = symbol
    step, mask, position = (size >> 1) + (size >> 3) + 3, size - 1, 0
    for symbol, count in enumerate(counts):
        for _ in range(count):
            symbols[position] = symbol
            position = (position + step) & mask
            while position >= high:
                position = (position + step) & mask
    if position:
        raise ValueError("corrupt zstd table")
    following = [1 if count == -1 else count for count in counts]
    table = []
    for symbol in symbols:
        state = following[symbol]
        following[symbol] += 1
        bits = log - state.bit_length() + 1
        table.append((symbol, bits, (state << bits) - size))
    return table


def _fse_header(data: bytes, start: int, max_log: int) -> tuple[list[tuple[int, int, int]], int, int]:
    """Read a table description. Returns the table, its log and the offset after it."""
    value, position = int.from_bytes(data[start : start + 256], "little"), 0

    def read(count: int) -> int:
        nonlocal position
        result = (value >> position) & ((1 << count) - 1)
        position += count
        return result

    log = read(4) + 5
    if log > max_log:
        raise ValueError("corrupt zstd table")
    remaining, counts = (1 << log) + 1, []
    while remaining > 1:
        width = remaining.bit_length()
        number = read(width)
        threshold = (1 << width) - 1 - remaining
        lower = number & ((1 << (width - 1)) - 1)
        if lower < threshold:
            position -= 1
            number = lower
        elif number >= 1 << (width - 1):
            number -= threshold
        count = number - 1
        counts.append(count)
        remaining -= abs(count)
        if count == 0:
            while True:
                repeat = read(2)
                counts += [0] * repeat
                if repeat != 3:
                    break
        if len(counts) > 256:
            raise ValueError("corrupt zstd table")
    if remaining != 1:
        raise ValueError("corrupt zstd table")
    return _fse_table(counts, log), log, start + (position + 7) // 8


def _huffman_table(data: bytes, start: int) -> tuple[list[tuple[int, int]], int, int]:
    """Return ``(symbol, bits)`` per prefix, the prefix width and the offset after the description."""
    header = data[start]
    start += 1
    weights = []
    if header >= 128:
        count = header - 127
        for index in range(count):
            byte = data[start + index // 2]
            weights.append(byte & 15 if index % 2 else byte >> 4)
        end = start + (count + 1) // 2
    else:
        end = start + header
        table, log, stream = _fse_header(data[:end], start, 6)
        bits = _Backward(data[stream:end])
        states = [bits.read(log), bits.read(log)]
        turn = 0
        while True:
            symbol, width, base = table[states[turn]]
            weights.append(symbol)
            if bits.left < width:
                weights.append(table[states[1 - turn]][0])
                break
            states[turn] = base + bits.read(width)
            turn = 1 - turn
            if len(weights) > 255:
                raise ValueError("corrupt zstd weights")
    total = sum(1 << (weight - 1) for weight in weights if weight)
    if not total:
        raise ValueError("corrupt zstd weights")
    width = total.bit_length()
    rest = (1 << width) - total
    if rest & (rest - 1) or width > 11:
        raise ValueError("corrupt zstd weights")
    weights.append(rest.bit_length())
    table = []
    for weight in range(1, width + 1):
        for symbol, own in enumerate(weights):
            if own == weight:
                table += [(symbol, width + 1 - weight)] * (1 << (weight - 1))
    if len(table) != 1 << width:
        raise ValueError("corrupt zstd weights")
    return table, width, end


def _huffman_stream(data: bytes, table: list[tuple[int, int]], width: int, size: int) -> bytearray:
    if not data or not data[-1]:
        raise ValueError("corrupt zstd literals")
    out = bytearray()
    append = out.append
    mask = (1 << width) - 1
    position = len(data) - 1
    left = data[-1].bit_length() - 1
    window = data[-1] & ((1 << left) - 1)
    while len(out) < size:
        if left < width:
            if position:
                take = min(position, 32)
                position -= take
                window = (window << (take * 8)) | int.from_bytes(data[position : position + take], "little")
                left += take * 8
            if left < width:
                # Zero bits follow the start of the stream.
                symbol, bits = table[(window << (width - left)) & mask]
                if bits > left:
                    raise ValueError("corrupt zstd literals")
                append(symbol)
                left -= bits
                window &= (1 << left) - 1
                continue
        symbol, bits = table[(window >> (left - width)) & mask]
        append(symbol)
        left -= bits
        window &= (1 << left) - 1
    return out


class _Frame:
    def __init__(self) -> None:
        self.huffman: tuple[list[tuple[int, int]], int] | None = None
        self.tables: list = [None, None, None]
        self.offsets = [1, 4, 8]

    def literals(self, data: bytes) -> tuple[bytes, int]:
        first = data[0]
        kind, form = first & 3, (first >> 2) & 3
        if kind < 2:
            if form in (0, 2):
                size, head = first >> 3, 1
            elif form == 1:
                size, head = int.from_bytes(data[:2], "little") >> 4, 2
            else:
                size, head = int.from_bytes(data[:3], "little") >> 4, 3
            if kind == 0:
                return data[head : head + size], head + size
            return data[head : head + 1] * size, head + 1
        streams = 1 if form == 0 else 4
        head, width = ((3, 10), (3, 10), (4, 14), (5, 18))[form]
        value = int.from_bytes(data[:head], "little") >> 4
        size, packed = value & ((1 << width) - 1), value >> width
        end, start = head + packed, head
        if end > len(data):
            raise ValueError("truncated zstd literals")
        if kind == 2:
            table, bits, start = _huffman_table(data[:end], start)
            self.huffman = table, bits
        if self.huffman is None:
            raise ValueError("corrupt zstd literals")
        table, bits = self.huffman
        if streams == 1:
            return bytes(_huffman_stream(data[start:end], table, bits, size)), end
        sizes = [int.from_bytes(data[start + i : start + i + 2], "little") for i in (0, 2, 4)]
        start += 6
        part, out = (size + 3) // 4, bytearray()
        for index in range(4):
            stop = start + sizes[index] if index < 3 else end
            wanted = part if index < 3 else size - 3 * part
            out += _huffman_stream(data[start:stop], table, bits, wanted)
            start = stop
        return bytes(out), end

    def block(self, data: bytes, out: bytearray) -> None:
        literals, position = self.literals(data)
        count = data[position]
        position += 1
        if count >= 255:
            count = int.from_bytes(data[position : position + 2], "little") + 0x7F00
            position += 2
        elif count >= 128:
            count = ((count - 128) << 8) + data[position]
            position += 1
        if not count:
            out += literals
            return
        modes = data[position]
        position += 1
        for index, (shift, max_log, default, default_log) in enumerate(
            ((6, 9, _LL_DEFAULT, 6), (4, 8, _OF_DEFAULT, 5), (2, 9, _ML_DEFAULT, 6))
        ):
            mode = (modes >> shift) & 3
            if mode == 0:
                self.tables[index] = _fse_table(default, default_log), default_log
            elif mode == 1:
                self.tables[index] = [(data[position], 0, 0)], 0
                position += 1
            elif mode == 2:
                table, log, position = _fse_header(data, position, max_log)
                self.tables[index] = table, log
            elif self.tables[index] is None:
                raise ValueError("corrupt zstd sequences")
        (ll_table, ll_log), (of_table, of_log), (ml_table, ml_log) = self.tables
        bits = _Backward(data[position:])
        read = bits.read
        ll, of, ml = read(ll_log), read(of_log), read(ml_log)
        rep, used = self.offsets, 0
        for index in range(count):
            of_code, of_bits, of_base = of_table[of]
            ml_code, ml_bits, ml_base = ml_table[ml]
            ll_code, ll_bits, ll_base = ll_table[ll]
            raw = (1 << of_code) + read(of_code)
            match = _ML_BASE[ml_code] + read(_ML_BITS[ml_code])
            length = _LL_BASE[ll_code] + read(_LL_BITS[ll_code])
            if index + 1 < count:
                ll = ll_base + read(ll_bits)
                ml = ml_base + read(ml_bits)
                of = of_base + read(of_bits)
            if raw > 3:
                offset = raw - 3
                rep[2], rep[1], rep[0] = rep[1], rep[0], offset
            else:
                slot = raw - 1 + (length == 0)
                if slot == 0:
                    offset = rep[0]
                else:
                    offset = rep[0] - 1 if slot == 3 else rep[slot]
                    if slot > 1:
                        rep[2] = rep[1]
                    rep[1], rep[0] = rep[0], offset
            out += literals[used : used + length]
            used += length
            start = len(out) - offset
            if start < 0 or offset <= 0:
                raise ValueError("corrupt zstd offset")
            if offset >= match:
                out += out[start : start + match]
            else:
                piece = bytes(out[start:])
                out += (piece * (match // offset + 1))[:match]
        if bits.left < 0:
            raise ValueError("corrupt zstd sequences")
        out += literals[used:]


def decompress(data: bytes, limit: int) -> bytes:
    """Decode one frame, stopping after the block that reaches ``limit`` bytes."""
    try:
        if data[:4] != b"\x28\xb5\x2f\xfd":
            raise ValueError("not a zstd frame")
        flags, position = data[4], 5
        single = flags & 32
        if flags & 3:
            raise ValueError("zstd dictionaries are not supported")
        position += 0 if single else 1
        position += (1 if single else 0, 2, 4, 8)[flags >> 6]
        frame, out, last = _Frame(), bytearray(), False
        while not last and len(out) < limit:
            header = int.from_bytes(data[position : position + 3], "little")
            last, kind, size = bool(header & 1), (header >> 1) & 3, header >> 3
            position += 3
            if position > len(data):
                raise ValueError("truncated zstd frame")
            if kind == 0:
                out += data[position : position + size]
            elif kind == 1:
                out += data[position : position + 1] * size
                size = 1
            elif kind == 2:
                frame.block(data[position : position + size], out)
            else:
                raise ValueError("corrupt zstd block")
            position += size
        return bytes(out)
    except IndexError:
        raise ValueError("truncated zstd frame") from None
