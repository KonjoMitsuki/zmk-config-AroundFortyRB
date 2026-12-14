"""Aggregate Windows keyboard reports without retaining a transcript of user input."""

from bisect import bisect_right
from collections import deque

from read_poc import HOLD_BINS, INTERVAL_BINS, PAIR_BINS

# Set 1 make codes (0xe000 denotes E0). Indices follow binding_order, including
# the two central keys. Layer numbers are those of the dashboard on this branch.
BASE = {
    **{code: i for i, code in enumerate(range(0x10, 0x1a))},
    **{code: i for i, code in enumerate(range(0x1e, 0x27), 10)},
    0x0c: 19, 0x2c: 20, 0x2d: 21, 0x2e: 22, 0x2f: 23, 0x30: 24,
    0xe037: 25, 0x31: 26, 0x32: 27, 0x33: 28, 0x34: 29, 0x35: 30,
    0x1d: 31, 0xe05b: 32, 0x38: 33, 0x2a: 34, 0x72: 34, 0x39: 35,
    0x71: 36, 0x1c: 37, 0x1a: 38, 0x0e: 39, 0xe053: 41,
}
FUNCTION = {0x0d: 7, 0x7d: 9, 0x1b: 26, 0x2b: 27}
COMMON = {0x29: 2, 0xe047: 9, 0xe04b: 15, 0xe050: 16, 0xe048: 17,
          0xe04d: 18, 0xe049: 19, 0xe051: 30, 0xe04f: 41}
NUM = {**dict(zip(range(0x02, 0x0c), (27, 28, 29, 16, 17, 18, 6, 7, 8, 40))),
       **dict(zip(range(0x3b, 0x45), (0, 1, 2, 3, 4, 10, 20, 32, 33, 34))),
       0x57: 35, 0x58: 36, 0x27: 19, 0x28: 14}
# Shift may be a physical modifier or part of a JIS symbol emitted by ZMK.
SHIFTED = {0x33: (5, 2), 0x34: (6, 2), 0x35: (29, 2),
           0x02: (28, 2), 0x03: (19, 2), 0x04: (None, None), 0x05: (40, 2),
           0x06: (8, 2), 0x07: (None, None), 0x08: (30, 2), 0x09: (15, 2),
           0x0a: (16, 2), 0x27: (5, 6), 0x0c: (15, 6), 0x28: (26, 6),
           0x1a: (22, 6), 0x0d: (23, 6), 0x7d: (24, 6), 0x1b: (12, 6), 0x2b: (13, 6)}
# IDs shared with the old firmware. L4C0 (36) belongs to the left half.
LEFT = frozenset([*range(5), *range(10, 15), *range(20, 26), *range(31, 37)])
PAIR = [0, 1]  # CONFIG_ZMK_ANALYTICS_PAIR_LIST default
FORMAT = "aroundforty-windows-usb"


def infer(code, shifted):
    if shifted and code in SHIFTED:
        return SHIFTED[code]
    if code in BASE:
        return BASE[code], 0
    for layer, mapping in ((2, FUNCTION), (4, COMMON), (6, NUM)):
        if code in mapping:
            return mapping[code], layer
    # Tab, Esc (including the Q+W combo) and other ambiguous reports.
    return None, None


def matrix(rows, columns):
    return [[0] * columns for _ in range(rows)]


def empty_stats():
    return dict(presses=[0] * 42, releases=[0, 0], layers=matrix(42, 4),
                transitions=matrix(42, 42), recent=[0] * 42,
                hold=matrix(42, 8), same_key=matrix(42, 8), idle_before_press=matrix(42, 8),
                near=matrix(3, 6), overlap=matrix(3, 6),
                repeats=0, orphan_releases=0, unmapped=0, timing_discards=0)


def validate_stats(stats):
    def valid(value, shape):
        if isinstance(shape, int):
            return type(value) is int and 0 <= value <= 0xffffffff
        if isinstance(shape, list):
            return (isinstance(value, list) and len(value) == len(shape)
                    and all(valid(item, shape[0]) for item in value))
        return (isinstance(value, dict) and value.keys() == shape.keys()
                and all(valid(value[key], item) for key, item in shape.items()))

    if (not valid(stats, empty_stats())
            or [sum(row) for row in stats["layers"]] != stats["presses"]
            or sum(stats["recent"]) != min(50, sum(stats["presses"]))
            or any(a > b for a, b in zip(stats["recent"], stats["presses"]))):
        raise ValueError("invalid Windows keyboard statistics")


def merge_stats(total, stats):
    # Call in capture time order. Only the newest session supplies recent counts.
    def add(a, b):
        if isinstance(a, list):
            return [add(x, y) for x, y in zip(a, b)]
        return a + b

    for key in total:
        total[key] = stats[key] if key == "recent" else add(total[key], stats[key])


class Statistics:
    def __init__(self):
        self.stats = empty_stats()
        self.down = {}
        self.last = {}
        self.previous = None
        self.recent = deque(maxlen=50)
        self.revision = 0
        self.started = None

    def _gap(self, now, then):
        # MSG.time is a wrapping DWORD, stamped before the message queue.
        gap = (now - then) & 0xffffffff
        if gap > 0x7fffffff:
            self.stats["timing_discards"] += 1
            return None
        return gap

    def feed(self, make, flags, now):
        if not make or make == 0xff or flags & 4 or (flags & 2 and make in (0x2a, 0x36)):
            return
        code = make | (0xe000 if flags & 2 else 0)
        s = self.stats
        self.revision += 1
        if flags & 1:  # break
            if code not in self.down:
                s["orphan_releases"] += 1
                return
            pos, start = self.down.pop(code)
            if pos is not None:
                s["releases"][int(pos in LEFT)] += 1
                duration = self._gap(now, start)
                if duration is not None:
                    s["hold"][pos][bisect_right(HOLD_BINS, duration)] += 1
            return
        if code in self.down:
            s["repeats"] += 1
            return
        pos, layer = infer(code, 0x2a in self.down)
        self.down[code] = (pos, now)
        if pos is None:
            s["unmapped"] += 1
            self.previous = None
            return
        s["presses"][pos] += 1
        s["layers"][pos][layer // 2] += 1
        if len(self.recent) == self.recent.maxlen:
            s["recent"][self.recent[0]] -= 1
        self.recent.append(pos)
        s["recent"][pos] += 1
        if pos in self.last:
            gap = self._gap(now, self.last[pos])
            if gap is not None:
                s["same_key"][pos][bisect_right(INTERVAL_BINS, gap)] += 1
        if self.previous is not None:
            previous, start, previous_code = self.previous
            s["transitions"][previous][pos] += 1
            gap = self._gap(now, start)
            if gap is not None:
                s["idle_before_press"][pos][bisect_right(INTERVAL_BINS, gap)] += 1
                if gap < 250 and sorted((previous, pos)) == PAIR:
                    group = 2 if (pos in LEFT) != (previous in LEFT) else int(pos in LEFT)
                    index = bisect_right(PAIR_BINS, gap)
                    s["near"][group][index] += 1
                    if previous_code in self.down:
                        s["overlap"][group][index] += 1
        self.previous = (pos, now, code)
        self.last[pos] = now


def contains_previous(new, old):
    def contains(a, b):
        if isinstance(a, list):
            return all(contains(x, y) for x, y in zip(a, b))
        return a >= b
    return all(contains(new[key], old[key]) for key in old if key != "recent")


def add_to_history(doc, stats, saved):
    for pos, count in enumerate(stats["presses"]):
        doc["presses"][pos][int(pos in LEFT)] += count
        for target, value in enumerate(stats["transitions"][pos]):
            doc["transitions"][pos][target] += value
        for index, value in enumerate(stats["layers"][pos]):
            if value:
                layers = doc["position_counts"].setdefault(pos, {})
                label = f"L{index * 2}"
                layers[label] = layers.get(label, 0) + value
    doc["windows_usb"] = {key: stats[key] for key in
                          ("releases", "recent", "unmapped", "repeats", "orphan_releases", "timing_discards")}
    doc["windows_usb"].update(count=sum(stats["presses"]), saved=saved)
    doc["timing"] = dict(hold_bins_ms=HOLD_BINS, interval_bins_ms=INTERVAL_BINS,
                         pair_bins_ms=PAIR_BINS, hold=stats["hold"], same_key=stats["same_key"],
                         idle_before_press=stats["idle_before_press"],
                         pairs=[dict(positions=PAIR, near=stats["near"], overlap=stats["overlap"])])
