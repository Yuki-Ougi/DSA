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

                # Duplicate s variable... 
                for s in range(target):
                    if direction == "horizontal":
                        floor.add((start_row, start_col + s))
                    else:
                        floor.add((start_row + s, start_col))

            elif topology == TerrainTopology.BENT_PATH:
                options = []
                if target < 3:
                    continue

                # ....
                # ###.
                # ....
                # .###
                # ....
                # Bent Path but may not be generated on this algorithm
                # Advance requirement...
                
                for a_try in range(2, target):
                    b_try = target - a_try + 1
                    for h_try in (True, False):
                        if h_try:
                            w, h = a_try, b_try
                        else:
                            w, h = b_try, a_try
                        if w <= columns and h <= rows:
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

                for s in range(a - 1):
                    r += dr1
                    c += dc1
                    floor.add((r, c))

                for s in range(b - 1):
                    r += dr2
                    c += dc2
                    floor.add((r, c))

                if not all(0 <= fr < rows and 0 <= fc < columns for fr, fc in floor):
                    continue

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