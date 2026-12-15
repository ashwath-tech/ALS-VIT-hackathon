import json
from pathlib import Path
from threading import get_ident

MODES = ("Eyes", "Buttons", "Voice")
ICONS = ("bell", "cup", "bed", "check")


BOARD = Path(__file__).with_name("board.json")


def load(path=BOARD):
    data = json.loads(path.read_text(encoding="utf8"))
    tiles = sorted(data["tiles"], key=lambda t: t["id"])
    revision = data["revision"]
    if type(revision) is not int or revision < 1 or len(tiles) != 4:
        raise ValueError("Invalid board")
    for i, t in enumerate(tiles):
        if (
            set(t) != {"id", "row", "column", "label", "phrase", "icon"}
            or any(type(t[k]) is not int for k in ("id", "row", "column"))
            or (t["id"], t["row"], t["column"], t["icon"])
            != (i + 1, i // 2, i % 2, ICONS[i])
            or any(
                not isinstance(t[k], str) or not t[k].strip()
                for k in ("label", "phrase")
            )
        ):
            raise ValueError("Invalid tile")
    return revision, tiles


def boxes(size):
    w, h = size
    gap = max(16, min(size) // 21)
    return [
        (x, y, x + w // 2 - 1.5 * gap, y + h // 2 - 68 - gap)
        for y in (68 + gap / 2, h // 2 + gap / 2)
        for x in (gap, w // 2 + gap / 2)
    ]


def neutral_radii(size):
    w, h = size
    return min(0.08 * w, 0.14 * h), 0.11 * h


def neutral(size, point):
    w, h = size
    rx, ry = neutral_radii(size)
    return ((point[0] - w / 2) / rx) ** 2 + ((point[1] - h / 2) / ry) ** 2 <= 1


def hit(size, point):
    if neutral(size, point):
        return 0
    x, y = point
    for digit, (a, b, c, d) in enumerate(boxes(size), 1):
        if a <= x < c and b <= y < d:
            return digit
    return 0


class Controller:
    def __init__(self):
        self.owner = get_ident()
        self.revision, self.tiles = load()
        self.last = None
        self.generation = 0
        self.switch("Buttons")

    def switch(self, mode):
        if mode not in MODES:
            raise ValueError
        self.mode = mode
        self.generation += 1
        self.ready = False
        self.sequence = 0

    @property
    def token(self):
        return self.mode, self.generation, self.revision

    def try_select(self, token, seq, digit, released, *, emergency=False):
        if (
            get_ident() != self.owner
            or token != self.token
            or type(seq) is not int
            or seq <= self.sequence
            or type(digit) is not int
            or digit not in range(1, 5)
        ):
            return None
        self.sequence = seq
        if released is not True or not (digit == 1 if emergency else self.ready):
            return None
        self.last = self.tiles[digit - 1]
        return self.last
