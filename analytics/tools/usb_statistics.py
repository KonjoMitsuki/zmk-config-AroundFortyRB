"""Aggregate Windows keyboard reports without retaining a transcript of user input."""

from bisect import bisect_right
from collections import deque

from read_poc import HOLD_BINS, INTERVAL_BINS, PAIR_BINS

from aroundforty_profile import DEFAULT

FORMAT = "aroundforty-windows-usb"


def matrix(rows, columns):
    return [[0] * columns for _ in range(rows)]


def empty_stats(profile=DEFAULT):
    n = profile.size
    return dict(presses=[0] * n, releases=[0, 0], layers=matrix(n, len(profile.layers)),
                transitions=matrix(n, n), recent=[0] * n,
                hold=matrix(n, 8), same_key=matrix(n, 8), idle_before_press=matrix(n, 8),
                near=matrix(3, 6), overlap=matrix(3, 6),
                repeats=0, orphan_releases=0, unmapped=0, timing_discards=0)


def validate_stats(stats, profile=DEFAULT):
    def valid(value, shape):
        if isinstance(shape, int):
            return type(value) is int and 0 <= value <= 0xffffffff
        if isinstance(shape, list):
            return (isinstance(value, list) and len(value) == len(shape)
                    and all(valid(item, shape[0]) for item in value))
        return (isinstance(value, dict) and value.keys() == shape.keys()
                and all(valid(value[key], item) for key, item in shape.items()))

    if (not valid(stats, empty_stats(profile))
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
    def __init__(self, profile=DEFAULT):
        self.profile = profile
        self.stats = empty_stats(profile)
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
                s["releases"][int(self.profile.keys[pos].left)] += 1
                duration = self._gap(now, start)
                if duration is not None:
                    s["hold"][pos][bisect_right(HOLD_BINS, duration)] += 1
            return
        if code in self.down:
            s["repeats"] += 1
            return
        pos, layer = self.profile.resolve(code, 0x2a in self.down)
        self.down[code] = (pos, now)
        if pos is None:
            s["unmapped"] += 1
            self.previous = None
            return
        s["presses"][pos] += 1
        s["layers"][pos][tuple(self.profile.layers).index(layer)] += 1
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
                if gap < 250 and {previous, pos} == set(self.profile.pair):
                    left = self.profile.keys[pos].left
                    group = 2 if left != self.profile.keys[previous].left else int(left)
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


def add_to_history(doc, stats, saved, profile=DEFAULT):
    for pos, count in enumerate(stats["presses"]):
        doc["presses"][pos][int(profile.keys[pos].left)] += count
        for target, value in enumerate(stats["transitions"][pos]):
            doc["transitions"][pos][target] += value
        for index, value in enumerate(stats["layers"][pos]):
            if value:
                layers = doc["position_counts"].setdefault(pos, {})
                label = f"L{tuple(profile.layers)[index]}"
                layers[label] = layers.get(label, 0) + value
    doc["windows_usb"] = {key: stats[key] for key in
                          ("releases", "recent", "unmapped", "repeats", "orphan_releases", "timing_discards")}
    doc["windows_usb"].update(count=sum(stats["presses"]), saved=saved)
    doc["timing"] = dict(hold_bins_ms=HOLD_BINS, interval_bins_ms=INTERVAL_BINS,
                         pair_bins_ms=PAIR_BINS, hold=stats["hold"], same_key=stats["same_key"],
                         idle_before_press=stats["idle_before_press"],
                         pairs=[dict(positions=list(profile.pair), near=stats["near"], overlap=stats["overlap"])])
