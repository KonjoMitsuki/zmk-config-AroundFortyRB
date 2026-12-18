"""AroundForty RB, Win-Base (JIS), matrix v1. Index order matches binding_order."""
from keyboard_profile import Key, Profile

KEYS = (
    Key('Q', 'L1C5', 0, 0, True),
    Key('W', 'L1C4', 1, 0, True),
    Key('E', 'L1C3', 2, 0, True),
    Key('R', 'L1C2', 3, 0, True),
    Key('T', 'L1C1', 4, 0, True),
    Key('Y', 'R1C1', 8, 0, False),
    Key('U', 'R1C2', 9, 0, False),
    Key('I', 'R1C3', 10, 0, False),
    Key('O', 'R1C4', 11, 0, False),
    Key('P', 'R1C5', 12, 0, False),
    Key('A', 'L2C5', 0, 1, True),
    Key('S', 'L2C4', 1, 1, True),
    Key('D', 'L2C3', 2, 1, True),
    Key('F', 'L2C2', 3, 1, True),
    Key('G', 'L2C1', 4, 1, True),
    Key('H', 'R2C1', 8, 1, False),
    Key('J', 'R2C2', 9, 1, False),
    Key('K', 'R2C3', 10, 1, False),
    Key('L', 'R2C4', 11, 1, False),
    Key('-', 'R2C5', 12, 1, False),
    Key('Z', 'L3C5', 0, 2, True),
    Key('X', 'L3C4', 1, 2, True),
    Key('C', 'L3C3', 2, 2, True),
    Key('V', 'L3C2', 3, 2, True),
    Key('B', 'L3C1', 4, 2, True),
    Key('PrtSc', 'L3C0', 5, 2, True),
    Key('N', 'R3C1', 8, 2, False),
    Key('M', 'R3C2', 9, 2, False),
    Key(',', 'R3C3', 10, 2, False),
    Key('.', 'R3C4', 11, 2, False),
    Key('/', 'R3C5', 12, 2, False),
    Key('LCtrl', 'L4C5', 0, 3, True),
    Key('LGui', 'L4C4', 1, 3, True),
    Key('LAlt', 'L4C3', 2, 3, True),
    Key('LANG1', 'L4C2', 3, 3, True),
    Key('SPACE', 'L4C1', 4, 3, True),
    Key('LANG2', 'L4C0', 5, 3, True),
    Key('Enter', 'R4C1', 8, 3, False),
    Key('@', 'R3C0', 7, 2, False),
    Key('BSpc', 'R4C0', 7, 3, False),
    Key('AML切替', 'R4C4', 11, 3, False),
    Key('Del', 'R4C5', 12, 3, False),
)

# Set 1 make codes (0xe000 denotes E0). Indices follow binding_order, including
# the two central keys. Layer numbers follow the current keymap, where
# Onishi-JIS was inserted at layer 2.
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
NUM = {**dict(zip(range(0x02, 0x0c), (27, 28, 29, 16, 17, 18, 6, 7, 8, 30))),
       **dict(zip(range(0x3b, 0x45), (0, 1, 2, 3, 4, 10, 20, 32, 33, 34))),
       0x57: 35, 0x58: 36, 0x27: 19, 0x28: 14}
# Shift may be a physical modifier or part of a JIS symbol emitted by ZMK.
SHIFTED = {0x33: (5, 3), 0x34: (6, 3), 0x35: (29, 3),
           0x02: (28, 3), 0x03: (19, 3), 0x04: (None, None), 0x05: (40, 3),
           0x06: (8, 3), 0x07: (None, None), 0x08: (30, 3), 0x09: (15, 3),
           0x0a: (16, 3), 0x27: (5, 7), 0x0c: (15, 7), 0x28: (26, 7),
           0x1a: (22, 7), 0x0d: (23, 7), 0x7d: (24, 7), 0x1b: (12, 7), 0x2b: (13, 7)}

BINDINGS = {code: (pos, 0) for code, pos in BASE.items()}
for layer, mapping in ((3, FUNCTION), (5, COMMON), (7, NUM)):
    for code, pos in mapping.items():
        BINDINGS.setdefault(code, (pos, layer))

DEFAULT = Profile(
    layout_id="aroundforty-rb:matrix-v1", title="AroundForty RB", product="AroundFortyRB",
    vid="1D50", pid="615E", keys=KEYS,
    layers={0: "Win-Base", 3: "Win-Fnc", 5: "Win-Common", 7: "Num_Scroll"},
    bindings=BINDINGS, shifted=SHIFTED, pair=(0, 1),
    # Layer IDs recorded before the Onishi-JIS layer was inserted. They now
    # overlap current IDs, so these names are a guide for old captures only.
    legacy_layers={
        1: "Mac-Base", 2: "Win-Fnc", 3: "Mac-Fnc", 4: "Win-Common",
        5: "Mac-Common", 6: "Num", 7: "Mac-Num", 8: "V_Scroll",
        9: "CLIP_STUDIO", 10: "Settings", 11: "AML", 12: "AML-On",
        13: "Mac-Settings",
    },
)
