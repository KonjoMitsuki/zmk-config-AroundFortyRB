"""Model definitions for the desktop app and the Windows recorder.

Position indices and layer column order are persistent. Change layout_id if
either changes. Coordinates are physical grid units, not screen pixels.
"""
from dataclasses import dataclass, field
import re


@dataclass(frozen=True)
class Key:
    label: str
    coord: str
    x: float
    y: float
    left: bool


@dataclass(frozen=True)
class Profile:
    layout_id: str
    title: str
    product: str
    vid: str
    pid: str
    keys: tuple[Key, ...]
    layers: dict[int, str]
    bindings: dict[int, tuple[int, int]]
    shifted: dict[int, tuple[int | None, int | None]]
    pair: tuple[int, int]
    legacy_layers: dict[int, str] = field(default_factory=dict)

    def __post_init__(self):
        if not self.product or not re.fullmatch("[0-9A-F]{8}", self.vid + self.pid) or len(self.vid) != 4:
            raise ValueError("A profile needs a product and a VID/PID")
        if len({k.coord for k in self.keys}) != self.size or not self.layout_id:
            raise ValueError("A layout needs a stable ID and unique coordinates")
        if len(set(self.pair)) != 2 or any(not 0 <= p < self.size for p in self.pair):
            raise ValueError("Invalid timing pair")
        for pos, layer in [*self.bindings.values(), *self.shifted.values()]:
            if (pos, layer) != (None, None) and (not 0 <= pos < self.size or layer not in self.layers):
                raise ValueError("Binding outside the layout")

    @property
    def size(self):
        return len(self.keys)

    def resolve(self, code, shifted):
        if shifted and code in self.shifted:
            return self.shifted[code]
        return self.bindings.get(code, (None, None))
