"""Generate canonical terrain deterministically from specification and seed."""

import random

from src.api import (
    GenerationFailure,
    Terrain,
    TerrainGenerationSpec,
    TerrainTopology,
)


class TerrainGenerator:
    """Keep state local; identical inputs must also agree across fresh instances."""

    def __init__(self) -> None:
        pass

    def generate_terrain(self, specification: TerrainGenerationSpec, seed: int) -> Terrain:
        rows = specification.rows
        columns = specification.columns
        min_floor = specification.min_open_tiles
        max_floor = specification.max_open_tiles
        topology = specification.topology
        attempt_bound = specification.max_attempts

        if (
            not isinstance(seed, int)
            or isinstance(seed, bool)
            or not (0 <= seed <= (2**31 - 1))
            or rows < 1
            or columns < 1
            or attempt_bound < 1
            or min_floor < 1
            or max_floor < min_floor
            or max_floor > rows * columns
        ):
            raise GenerationFailure("TerrainGenerator", "invalid terrain specification or seed")

        rng = random.Random(seed)
        cardinals: tuple[tuple[int, int], ...] = ((-1, 0), (1, 0), (0, -1), (0, 1))

        for _ in range(attempt_bound):
            target = rng.randint(min_floor, max_floor)
            floor: set[tuple[int, int]] = set()

            if topology == TerrainTopology.STRAIGHT_PATH:
                options: list[str] = []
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
                    for offset in range(target):
                        floor.add((start_row, start_col + offset))
                else:
                    start_row = rng.randrange(rows - target + 1)
                    start_col = rng.randrange(columns)
                    for offset in range(target):
                        floor.add((start_row + offset, start_col))

            elif topology == TerrainTopology.BENT_PATH:
                if target < 3:
                    continue

                path = self._bent_path(rng, rows, columns, target, cardinals)
                if path is None:
                    continue
                floor = set(path)

            elif topology == TerrainTopology.BRANCHING_TREE:
                start = (rng.randrange(rows), rng.randrange(columns))
                floor.add(start)

                tries = 0
                limit = max(target * 50, 50)
                while len(floor) < target and tries < limit:
                    tries += 1
                    lr, lc = rng.choice(sorted(floor))
                    dr, dc = rng.choice(cardinals)
                    nr, nc = lr + dr, lc + dc

                    if not (0 <= nr < rows and 0 <= nc < columns):
                        continue
                    if (nr, nc) in floor:
                        continue

                    touching = sum(((nr + er, nc + ec) in floor) for er, ec in cardinals)
                    if touching == 1:
                        floor.add((nr, nc))

                if len(floor) < target:
                    continue

            elif topology == TerrainTopology.GENERAL:
                # GENERAL is also the topology used by the cyclic-path worlds.
                floor = self._general_floor(rng, rows, columns, target, cardinals)
                if not floor:
                    continue

            if not floor:
                continue

            # Final guard: never return a map outside the requested open-tile range.
            if not (min_floor <= len(floor) <= max_floor):
                continue

            terrain_rows = tuple(
                "".join("." if (r, c) in floor else "#" for c in range(columns))
                for r in range(rows)
            )
            return Terrain(terrain_rows=terrain_rows)

        raise GenerationFailure("TerrainGenerator", "no valid terrain within max_attempts")

    @staticmethod
    def _is_border(rows: int, columns: int, pos: tuple[int, int]) -> bool:
        r, c = pos
        return r == 0 or r == rows - 1 or c == 0 or c == columns - 1

    def _bent_path(
        self,
        rng: random.Random,
        rows: int,
        columns: int,
        target: int,
        cardinals: tuple[tuple[int, int], ...],
    ) -> list[tuple[int, int]] | None:
        borders = [
            (r, c)
            for r in range(rows)
            for c in range(columns)
            if self._is_border(rows, columns, (r, c))
        ]
        best_path: list[tuple[int, int]] | None = None
        best_score = -1

        for attempt in range(14):
            edge_to_edge = attempt < 9 and len(borders) >= 2
            start = (
                rng.choice(borders)
                if edge_to_edge
                else (rng.randrange(rows), rng.randrange(columns))
            )
            end_goal = (
                rng.choice([b for b in borders if b != start])
                if edge_to_edge and len(borders) > 1
                else None
            )

            path = [start]
            cells = {start}
            budget = [4000]

            def grow(last_dir: tuple[int, int] | None) -> bool:
                if len(path) == target:
                    if not edge_to_edge:
                        return True
                    return self._is_border(rows, columns, path[-1])

                budget[0] -= 1
                if budget[0] <= 0:
                    return False

                r, c = path[-1]
                opts = list(cardinals)

                # Favor turning to create bends, while guiding toward end_goal on edge-to-edge runs
                def sort_key(d: tuple[int, int]) -> tuple[int, float]:
                    nr, nc = r + d[0], c + d[1]
                    turn_penalty = 0 if (last_dir is not None and d != last_dir) else 1
                    goal_dist = (
                        abs(nr - end_goal[0]) + abs(nc - end_goal[1])
                        if end_goal is not None
                        else 0.0
                    )
                    return (turn_penalty, goal_dist + rng.random() * 0.4)

                opts.sort(key=sort_key)

                for dr, dc in opts:
                    nxt = (r + dr, c + dc)
                    if not (0 <= nxt[0] < rows and 0 <= nxt[1] < columns) or nxt in cells:
                        continue
                    # Strict single-neighbor check prevents loops and unintended offshoot branches
                    if sum(((nxt[0] + er, nxt[1] + ec) in cells) for er, ec in cardinals) != 1:
                        continue

                    path.append(nxt)
                    cells.add(nxt)
                    if grow((dr, dc)):
                        return True
                    path.pop()
                    cells.discard(nxt)
                return False

            if not grow(None):
                continue

            turns = 0
            for i in range(2, len(path)):
                s1 = (path[i - 1][0] - path[i - 2][0], path[i - 1][1] - path[i - 2][1])
                s2 = (path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1])
                if s1 != s2:
                    turns += 1

            if turns < 1:
                continue

            ends_on_edge = int(self._is_border(rows, columns, path[-1]))
            starts_on_edge = int(self._is_border(rows, columns, path[0]))
            score = turns * 10 + (starts_on_edge + ends_on_edge) * 6

            if score > best_score:
                best_score = score
                best_path = list(path)
            if turns >= 3 and starts_on_edge and ends_on_edge:
                break

        if best_path is not None:
            return best_path

        return self._east_then_south_fallback(rng, rows, columns, target, cardinals)

    @staticmethod
    def _east_then_south_fallback(
        rng: random.Random,
        rows: int,
        columns: int,
        target: int,
        cardinals: tuple[tuple[int, int], ...],
    ) -> list[tuple[int, int]] | None:
        if rows < 2 or columns < 2 or target < 3:
            return None

        max_east = min(columns, target - 1)
        if max_east < 2:
            return None

        east_len = rng.randint(2, max_east)
        south_len = min(rows, target - east_len + 1)
        if south_len < 2:
            return None

        start_r = rng.randrange(0, rows - south_len + 1)
        start_c = rng.randrange(0, columns - east_len + 1)

        path: list[tuple[int, int]] = []
        used: set[tuple[int, int]] = set()

        def try_add(pos: tuple[int, int]) -> bool:
            r, c = pos
            if not (0 <= r < rows and 0 <= c < columns) or pos in used:
                return False
            if used and sum(((r + dr, c + dc) in used) for dr, dc in cardinals) != 1:
                return False
            path.append(pos)
            used.add(pos)
            return True

        for c_off in range(east_len):
            if not try_add((start_r, start_c + c_off)):
                break

        corner_c = path[-1][1]
        for r_off in range(1, south_len):
            if not try_add((start_r + r_off, corner_c)):
                break

        if len(path) < target:
            r_curr, c_curr = path[-1]
            for dr, dc in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                while len(path) < target:
                    nxt = (r_curr + dr, c_curr + dc)
                    if not try_add(nxt):
                        break
                    r_curr, c_curr = nxt

        # FIX: a path shorter than `target` would violate min_open_tiles, so reject it.
        return path if len(path) == target else None

    # ------------------------------------------------------------------ cyclic / general
    @staticmethod
    def _ring_cells(top: int, left: int, height: int, width: int) -> set[tuple[int, int]]:
        cells: set[tuple[int, int]] = set()
        for r in range(top, top + height):
            for c in range(left, left + width):
                if r in (top, top + height - 1) or c in (left, left + width - 1):
                    cells.add((r, c))
        return cells

    @staticmethod
    def _grow_attached(
        rng: random.Random,
        floor: set[tuple[int, int]],
        rows: int,
        columns: int,
        target: int,
        cardinals: tuple[tuple[int, int], ...],
    ) -> bool:
        """Add tiles that touch >= 2 floor tiles: no new dead ends, the loop stays intact."""
        while len(floor) < target:
            seen: set[tuple[int, int]] = set()
            candidates: list[tuple[int, int]] = []
            for r, c in sorted(floor):
                for dr, dc in cardinals:
                    cell = (r + dr, c + dc)
                    if cell in floor or cell in seen:
                        continue
                    seen.add(cell)
                    if not (0 <= cell[0] < rows and 0 <= cell[1] < columns):
                        continue
                    if sum(((cell[0] + er, cell[1] + ec) in floor) for er, ec in cardinals) >= 2:
                        candidates.append(cell)
            if not candidates:
                return False
            floor.add(rng.choice(sorted(candidates)))
        return True

    def _loop_floor(
        self,
        rng: random.Random,
        rows: int,
        columns: int,
        target: int,
        cardinals: tuple[tuple[int, int], ...],
    ) -> set[tuple[int, int]]:
        """A clean rectangular loop with exactly `target` tiles, or an empty set.

        The ring whose perimeter is closest to (and not above) `target` is used, so e.g. a
        3x4 board with 10 open tiles is exactly the 10-tile loop with a 2-tile wall block inside.
        Leftover tiles are attached on >= 2 sides, so there are no dead ends.
        """
        if target < 4:
            return set()

        rings = []
        for height in range(2, rows + 1):
            for width in range(2, columns + 1):
                perimeter = 2 * (height + width) - 4
                if perimeter <= target:
                    rings.append((target - perimeter, height, width))
        if not rings:
            return set()

        # Prefer real loops (both sides >= 3) over solid 2xN blocks, then the tightest fit.
        for group in ([r for r in rings if min(r[1], r[2]) >= 3], [r for r in rings if min(r[1], r[2]) < 3]):
            if not group:
                continue
            group.sort()
            best = group[0][0]
            # Mostly the tightest rings; sometimes a looser one for variety (branch tiles).
            if rng.random() < 0.7:
                pool = [g for g in group if g[0] == best]
            else:
                pool = [g for g in group if g[0] <= best + 4]
            rng.shuffle(pool)
            for _, height, width in pool[:12]:
                top = rng.randrange(rows - height + 1)
                left = rng.randrange(columns - width + 1)
                floor = self._ring_cells(top, left, height, width)
                if self._grow_attached(rng, floor, rows, columns, target, cardinals):
                    return floor
        return set()

    def _general_floor(
        self,
        rng: random.Random,
        rows: int,
        columns: int,
        target: int,
        cardinals: tuple[tuple[int, int], ...],
    ) -> set[tuple[int, int]]:
        if target < 1 or target > rows * columns:
            return set()

        # 1) Clean loop first (cyclic worlds: two routes, exact tile count, no dead ends).
        loop = self._loop_floor(rng, rows, columns, target, cardinals)
        if loop:
            return loop

        # 2) Fallback: previous behaviour (loop with stubs, or a random blob).
        return self._general_floor_legacy(rng, rows, columns, target, cardinals)

    @staticmethod
    def _general_floor_legacy(
        rng: random.Random,
        rows: int,
        columns: int,
        target: int,
        cardinals: tuple[tuple[int, int], ...],
    ) -> set[tuple[int, int]]:
        floor: set[tuple[int, int]] = set()
        protected_walls: set[tuple[int, int]] = set()

        feasible_loops = [
            (w, h)
            for w in range(3, columns + 1)
            for h in range(3, rows + 1)
            if 2 * (w + h) - 4 <= target
        ]

        if feasible_loops and rng.random() < 0.8:
            w, h = rng.choice(feasible_loops)
            r0 = rng.randrange(rows - h + 1)
            c0 = rng.randrange(columns - w + 1)
            for r in range(r0, r0 + h):
                for c in range(c0, c0 + w):
                    if r in (r0, r0 + h - 1) or c in (c0, c0 + w - 1):
                        floor.add((r, c))
                    else:
                        protected_walls.add((r, c))
        else:
            floor.add((rng.randrange(rows), rng.randrange(columns)))

        tries = 0
        limit = max(target * 60, 100)
        while len(floor) < target and tries < limit:
            tries += 1
            lr, lc = rng.choice(sorted(floor))
            dr, dc = rng.choice(cardinals)
            nr, nc = lr + dr, lc + dc
            nxt = (nr, nc)
            if 0 <= nr < rows and 0 <= nc < columns and nxt not in protected_walls:
                floor.add(nxt)

        tries = 0
        while len(floor) < target and tries < limit:
            tries += 1
            lr, lc = rng.choice(sorted(floor))
            dr, dc = rng.choice(cardinals)
            nr, nc = lr + dr, lc + dc
            if 0 <= nr < rows and 0 <= nc < columns:
                floor.add((nr, nc))

        return floor if len(floor) == target else set()
