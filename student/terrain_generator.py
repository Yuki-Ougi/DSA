"""TODO: generate canonical terrain deterministically from specification and seed."""
from src.api import Terrain, TerrainGenerationSpec, TerrainTopology, GenerationFailure
import random

class TerrainGenerator:
    """Keep state local; identical inputs must also agree across fresh instances."""

    def __init__(self) -> None:
        pass


    def generate_terrain(self, specification: TerrainGenerationSpec, seed: int) -> Terrain:
        rng = random.Random(seed)
        rows = specification.rows
        columns = specification.columns
        min_floor = specification.min_open_tiles
        max_floor = specification.max_open_tiles
        topology = specification.topology
        attempt_bound = specification.max_attempts

        for s in range(attempt_bound):
            target = rng.randint(min_floor, max_floor)
            floor = set()

            if topology == TerrainTopology.STRAIGHT_PATH:
                options = []
                if target <= columns:
                    options.append("horizontal")
                if target <= rows:
                    options.append("vertical")
                if not options:
                    continue
                direction = rng.choice(options)
                
                if direction == "horizontal":
                    start_row = rng.randrange(rows)
                    start_col = rng.randrange(columns - target + 1)
                else:
                    start_row = rng.randrange(rows - target + 1)
                    start_col = rng.randrange(columns)

                for s in range(target):
                    if direction == "horizontal":
                        floor.add((start_row, start_col + s))
                    else:
                        floor.add((start_row + s, start_col))

            elif topology == TerrainTopology.BENT_PATH:
                if target < 3:
                    continue

                cells = None
                widths = list(range(2, columns + 1))
                rng.shuffle(widths)
                for w in widths:
                    path = []
                    y = 0
                    left_to_right = True
                    end_x = 0
                    while len(path) < target and y < rows:
                        if y % 2 == 0:
                            run = range(w) if left_to_right else range(w - 1, -1, -1)
                            for x in run:
                                if len(path) < target:
                                    path.append((y, x))
                            end_x = (w - 1) if left_to_right else 0
                            left_to_right = not left_to_right
                        else:
                            path.append((y, end_x))
                        y += 1
                    if len(path) == target:
                        turns = 0
                        for i in range(2, len(path)):
                            s1 = (path[i - 1][0] - path[i - 2][0], path[i - 1][1] - path[i - 2][1])
                            s2 = (path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1])
                            if s1 != s2:
                                turns += 1
                        if turns >= 2:
                            cells = path
                            break

                if cells is not None:
                    dr = rng.randrange(rows - max(r for r, c in cells))
                    dc = rng.randrange(columns - max(c for r, c in cells))
                    floor = {(r + dr, c + dc) for r, c in cells}
                else:
                    options = []
                    for a_try in range(2, target):
                        b_try = target - a_try + 1
                        for h_try in (True, False):
                            if h_try:
                                bw, bh = a_try, b_try
                            else:
                                bw, bh = b_try, a_try
                            if bw <= columns and bh <= rows:
                                options.append((a_try, h_try))
                    if not options:
                        continue

                    a, horizontal = rng.choice(options)
                    b = target - a + 1
                    step1 = rng.choice([1, -1])
                    step2 = rng.choice([1, -1])

                    if horizontal:
                        dr1, dc1 = 0, step1
                        dr2, dc2 = step2, 0
                        col_n, col_s = a, step1
                        row_n, row_s = b, step2
                    else:
                        dr1, dc1 = step1, 0
                        dr2, dc2 = 0, step2
                        row_n, row_s = a, step1
                        col_n, col_s = b, step2

                    if col_s == 1:
                        c = rng.randrange(columns - col_n + 1)
                    else:
                        c = rng.randrange(col_n - 1, columns)

                    if row_s == 1:
                        r = rng.randrange(rows - row_n + 1)
                    else:
                        r = rng.randrange(row_n - 1, rows)

                    floor.add((r, c))
                    for _ in range(a - 1):
                        r += dr1
                        c += dc1
                        floor.add((r, c))
                    for _ in range(b - 1):
                        r += dr2
                        c += dc2
                        floor.add((r, c))

            elif topology == TerrainTopology.BRANCHING_TREE:
                if target < 1:
                    continue

                dirs = ((-1, 0), (1, 0), (0, -1), (0, 1))

                start = (rng.randrange(rows), rng.randrange(columns))
                floor.add(start)

                tries = 0
                limit = target * 50
                while len(floor) < target and tries < limit:
                    tries += 1
                    lr, lc = rng.choice(sorted(floor))
                    dr, dc = rng.choice(dirs)
                    nr, nc = lr + dr, lc + dc

                    if not (0 <= nr < rows and 0 <= nc < columns):
                        continue
                    if (nr, nc) in floor:
                        continue

                    touching = sum(((nr + er, nc + ec) in floor) for er, ec in dirs)
                    if touching == 1:
                        floor.add((nr, nc))

                if len(floor) < target:
                    floor = set()
                    continue
            elif topology == TerrainTopology.GENERAL:
                if target < 1:
                    continue

                dirs = ((-1, 0), (1, 0), (0, -1), (0, 1))

                start = (rng.randrange(rows), rng.randrange(columns))
                floor.add(start)

                tries = 0
                limit = target * 50
                while len(floor) < target and tries < limit:
                    tries += 1
                    lr, lc = rng.choice(sorted(floor))
                    dr, dc = rng.choice(dirs)
                    nr, nc = lr + dr, lc + dc
                    if 0 <= nr < rows and 0 <= nc < columns:
                        floor.add((nr, nc))

                if len(floor) < target:
                    floor = set()
                    continue

            if not floor:
                continue

            terrain_rows = tuple("".join("." if (r,c) in floor else "#" for c in range(columns))for r in range(rows))
                
            return Terrain(terrain_rows)
        
        raise GenerationFailure("TerrainGenerator", "no valid terrain within max_attempts")

"""A cyclic terrain is a closed loop of floor tiles: from any loop tile there are two different
floor routes to any other loop tile, so the explorer gets a real route choice.

The result is deterministic: it only uses the `rng` it is given (seeded by the caller) and
iterates over sorted collections, never over raw set order.

Usage inside TerrainGenerator.generate_terrain:

    floor = generate_cyclic_floor(rng, rows, columns, target)
    if floor is None:
        continue          # try the next attempt
"""

DIRS = ((-1, 0), (1, 0), (0, -1), (0, 1))


def is_cyclic_topology(topology) -> bool:
    """True for the cyclic/loop member of TerrainTopology, whatever it is exactly called."""
    name = str(getattr(topology, "name", topology)).upper()
    return "CYCL" in name or "LOOP" in name


def _ring(top, left, height, width):
    """Perimeter cells of a height x width rectangle (height, width >= 2)."""
    cells = set()
    for r in range(top, top + height):
        for c in range(left, left + width):
            if r in (top, top + height - 1) or c in (left, left + width - 1):
                cells.add((r, c))
    return cells


def _grow(rng, floor, rows, columns, target):
    """Add cells until `target` is reached, keeping every new cell attached on >= 2 sides.

    A cell with two or more floor neighbours never creates a dead end and never breaks the
    loop, so the floor always stays cyclic. Returns True when the target size was reached.
    """
    while len(floor) < target:
        candidates = []
        seen = set()
        for r, c in sorted(floor):
            for dr, dc in DIRS:
                nr, nc = r + dr, c + dc
                if (nr, nc) in floor or (nr, nc) in seen:
                    continue
                seen.add((nr, nc))
                if not (0 <= nr < rows and 0 <= nc < columns):
                    continue
                touching = sum(((nr + er, nc + ec) in floor) for er, ec in DIRS)
                if touching >= 2:
                    candidates.append((nr, nc))
        if not candidates:
            return False
        floor.add(rng.choice(sorted(candidates)))
    return True


def generate_cyclic_floor(rng, rows, columns, target):
    """Return a set of (row, col) floor cells containing a loop, with exactly `target` cells.

    Returns None when no loop of that size fits the grid (the caller should just retry).
    Shape: a rectangular ring whose perimeter is as close to `target` as possible; leftover
    cells (needed for odd targets or very large targets) are added as inner/attached cells that
    keep the loop intact.
    """
    if target < 4 or target > rows * columns:
        return None

    options = []
    for height in range(2, rows + 1):
        for width in range(2, columns + 1):
            perimeter = 2 * (height + width) - 4
            if perimeter <= target:
                options.append((target - perimeter, height, width))
    if not options:
        return None

    # Prefer rings that need little padding so the loop stays visibly a loop, but keep variety.
    best = min(extra for extra, _, _ in options)
    options = [o for o in options if o[0] <= best + 3]
    options.sort()
    rng.shuffle(options)  # sorted first => the shuffle is reproducible for a given seed

    for _, height, width in options:
        top = rng.randrange(rows - height + 1)
        left = rng.randrange(columns - width + 1)
        floor = _ring(top, left, height, width)
        if _grow(rng, floor, rows, columns, target):
            return floor
    return None
