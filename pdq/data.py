"""读快照、算距离、分开发组和考试组。"""
import csv
import math
import pathlib
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLACES, LABELS, RESULTS = ROOT / "data" / "places", ROOT / "data" / "labels", ROOT / "results"
KINDS = {"bus": "公交站", "exit": "地铁出口", "hawker": "小贩中心"}
LAT_M = 110574.0
LON_M = 111320.0 * math.cos(math.radians(1.35))


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def places(name):
    rows = read(PLACES / name)
    for r in rows:
        r["x"], r["y"] = float(r["lon"]) * LON_M, float(r["lat"]) * LAT_M
    return rows


def meters(a, b):
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


class Grid:
    """按 200 米方格存点，找附近的点不用扫全表。"""

    def __init__(self, rows, size=200.0):
        self.size, self.cells = size, {}
        for r in rows:
            self.cells.setdefault(self._cell(r), []).append(r)

    def _cell(self, r):
        return int(r["x"] // self.size), int(r["y"] // self.size)

    def near(self, r, radius):
        cx, cy = self._cell(r)
        n = int(radius // self.size) + 1
        found = []
        for i in range(cx - n, cx + n + 1):
            for j in range(cy - n, cy + n + 1):
                for q in self.cells.get((i, j), ()):
                    d = meters(r, q)
                    if d <= radius:
                        found.append((d, q))
        found.sort(key=lambda t: (t[0], t[1].get("id") or t[1]["postcode"]))
        return found


def in_exam(r):
    """按 2 公里方格分组：挨着的地点同属一组，避免把邻居分到两边。"""
    cell = f"{int(r['x'] // 2000)},{int(r['y'] // 2000)}"
    return zlib.crc32(cell.encode()) % 2 == 1
