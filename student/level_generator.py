"""Level generator: builds a complete initial world on top of the injected terrain generator.

Highlights
- Cyclic support: endpoints are preferred on a real loop (two different routes exist), so
  "cyclic path" and "short route with enemy vs longer route without" worlds are exercised.
- require_alternate_path is answered in O(1) using bridge detection (2-edge-connected parts).
- Enemy placement: on a one-way route enemies cut the route; on a loop they sit on the shortest
  route so the explorer has a real "fight vs detour" choice.
- Enemies are NEVER placed on the start tile or next to it (MIN_ENEMY_START_DIST).
- Exactly spec.enemy_count enemies are produced, never more.
- Bounded work: candidate pairs, placement tries and max-flow are capped, so big maps stay fast.
"""
import random
from collections import deque
from src.api import (GenerationFailure, LevelDefinition, LevelSpecification, Position, TerrainGeneratorContract, TerrainTopology, to_artifact_definition, to_character_definition, to_enemy_definition)
from src.student.character import Character
from src.student.artifact import Artifact
from src.student.enemy import Enemy

DIRS = ((-1, 0), (1, 0), (0, -1), (0, 1))

MAX_PAIRS = 40000        # cap on candidate (start, exit) pairs per terrain
MAX_PLACE_TRIES = 3000   # cap on placement attempts in the relaxed pass
MAX_STRICT_TRIES = 120   # strict (enemy seals route) pass runs a max-flow per try, so keep it small
BIG = 10 ** 6
MIN_ENEMY_START_DIST = 2  # enemies must be at least this many moves from the start (2 = not adjacent)


class LevelGenerator:
    """Use the supplied TerrainGeneratorContract; do not instantiate a replacement."""

    def __init__(self, terrain_generator: TerrainGeneratorContract) -> None:
        self._terrain_generator = terrain_generator

    def generate_level(self, specification: LevelSpecification, seed: int) -> LevelDefinition:
        return self._generate(specification, seed)

    # ------------------------------------------------------------------ driver
    def _generate(self, specification, seed):
        rng = random.Random(seed)
        terrain_spec = specification.terrain_spec
        for attempt in range(specification.max_attempts):
            terrain_seed = seed if attempt == 0 else rng.randrange(2 ** 31)
            try:
                terrain = self._terrain_generator.generate_terrain(terrain_spec, terrain_seed)
            except GenerationFailure:
                continue
            level = self._assemble(specification, seed, terrain, rng)
            if level is not None:
                return level
        raise GenerationFailure("LevelGenerator", "no valid level within max_attempts")

    # ---------------------------------------------------------------- assemble
    def _assemble(self, spec, seed, terrain, rng):
        floor = sorted(
            (r, c)
            for r in range(terrain.rows)
            for c in range(terrain.columns)
            if terrain.is_traversable(Position(r, c))
        )
        if len(floor) < 2:
            return None
        floor_set = set(floor)
        adj = {
            cell: [
                (cell[0] + dr, cell[1] + dc)
                for dr, dc in DIRS
                if (cell[0] + dr, cell[1] + dc) in floor_set
            ]
            for cell in floor
        }

        # Cheap rejections first.
        if sum(1 for c in floor if len(adj[c]) >= 3) < spec.min_branch_tiles:
            return None
        if sum(1 for c in floor if len(adj[c]) == 1) > spec.max_dead_end_tiles:
            return None
        needed = spec.enemy_count + spec.artifact_count
        if not spec.allow_entities_on_endpoints:
            needed += 2
        if len(floor) < needed:
            return None

        comp, has_cycle = self._loop_info(adj)
        leaf_only = spec.terrain_spec.topology == TerrainTopology.BRANCHING_TREE

        # Candidate (distance, start, exit) pairs; sources are shuffled so the cap is unbiased.
        sources = list(floor)
        rng.shuffle(sources)
        pairs = []
        for s in sources:
            if leaf_only and len(adj[s]) != 1:
                continue
            dist, _ = self._bfs(adj, s)
            for c, d in dist.items():
                if (c != s
                        and spec.min_route_moves <= d <= spec.max_route_moves
                        and (not leaf_only or len(adj[c]) == 1)):
                    pairs.append((d, s, c))
            if len(pairs) >= MAX_PAIRS:
                break
        if not pairs:
            return None

        rng.shuffle(pairs)  # random tie-breaking
        require_alt = spec.require_alternate_path
        if require_alt:
            pairs = [p for p in pairs if comp[p[1]] == comp[p[2]]]
        # Longest routes first; on a loop, endpoints that lie on a cycle come first.
        pairs.sort(key=lambda p: (0 if (has_cycle and comp[p[1]] == comp[p[2]]) else 1, -p[0]))

        trees = {}  # start -> (dist, parent)
        for strict in (True, False):
            tries = 0
            limit = MAX_STRICT_TRIES if (strict and spec.enemy_count > 0) else MAX_PLACE_TRIES
            for d, s, e in pairs:
                if tries >= limit:
                    break
                tries += 1
                if s not in trees:
                    if len(trees) > 64:
                        trees.clear()
                    trees[s] = self._bfs(adj, s)
                dist, parent = trees[s]
                level = self._place(spec, seed, terrain, floor, adj, dist, parent, s, e, rng, strict)
                if level is not None:
                    return level
        return None

    # ------------------------------------------------------------------ graph
    def _bfs(self, adj, start):
        dist = {start: 0}
        parent = {}
        queue = deque([start])
        while queue:
            cur = queue.popleft()
            for n in adj[cur]:
                if n not in dist:
                    dist[n] = dist[cur] + 1
                    parent[n] = cur
                    queue.append(n)
        return dist, parent

    def _loop_info(self, adj):
        """Return (component id per cell, graph_has_cycle).

        Component = 2-edge-connected component (cells joined without crossing a bridge).
        Two cells share a component iff an alternate, edge-disjoint route exists between them.
        """
        disc, low = {}, {}
        bridges = set()
        timer = 0
        roots = 0
        for root in adj:
            if root in disc:
                continue
            roots += 1
            disc[root] = low[root] = timer
            timer += 1
            stack = [(root, None, iter(adj[root]))]
            while stack:
                u, p, it = stack[-1]
                advanced = False
                for v in it:
                    if v == p:
                        continue
                    if v not in disc:
                        disc[v] = low[v] = timer
                        timer += 1
                        stack.append((v, u, iter(adj[v])))
                        advanced = True
                        break
                    low[u] = min(low[u], disc[v])
                if not advanced:
                    stack.pop()
                    if stack:
                        parent_cell = stack[-1][0]
                        low[parent_cell] = min(low[parent_cell], low[u])
                        if low[u] > disc[parent_cell]:
                            bridges.add(frozenset((parent_cell, u)))

        comp = {}
        cid = 0
        for start in adj:
            if start in comp:
                continue
            comp[start] = cid
            queue = deque([start])
            while queue:
                cur = queue.popleft()
                for n in adj[cur]:
                    if n not in comp and frozenset((cur, n)) not in bridges:
                        comp[n] = cid
                        queue.append(n)
            cid += 1

        edges = sum(len(v) for v in adj.values()) // 2
        has_cycle = edges - len(adj) + roots > 0
        return comp, has_cycle

    def _vertex_cut(self, adj, s, e, limit, protected=frozenset()):
        """Min number of cells (not s, e, nor in `protected`) separating s from e, plus one cut.

        `protected` cells get unlimited capacity, so they can never be part of the cut.
        Stops early once the flow exceeds `limit` (returns flow, [] then).
        """
        if e in adj[s]:
            return BIG, []
        cap = {}
        graph = {}

        def add(u, v, c):
            if (u, v) not in cap and (v, u) not in cap:  # register each edge once (no duplicates)
                graph.setdefault(u, []).append(v)
                graph.setdefault(v, []).append(u)
            cap[(u, v)] = cap.get((u, v), 0) + c
            cap.setdefault((v, u), 0)

        for cell in adj:
            unlimited = cell == s or cell == e or cell in protected
            add((cell, 0), (cell, 1), BIG if unlimited else 1)
            for n in adj[cell]:
                add((cell, 1), (n, 0), BIG)

        source = (s, 1)
        sink = (e, 0)
        flow = 0
        while True:
            prev = {source: None}
            queue = deque([source])
            while queue and sink not in prev:
                u = queue.popleft()
                for v in graph[u]:
                    if v not in prev and cap[(u, v)] > 0:
                        prev[v] = u
                        queue.append(v)
            if sink not in prev:
                break
            v = sink
            while prev[v] is not None:
                u = prev[v]
                cap[(u, v)] -= 1
                cap[(v, u)] += 1
                v = u
            flow += 1
            if flow > limit:
                return flow, []

        cut = [cell for cell in adj if (cell, 0) in prev and (cell, 1) not in prev]
        return flow, cut

    # ------------------------------------------------------------------ place
    def _place(self, spec, seed, terrain, floor, adj, dist, parent, s, e, rng, strict):
        path = [e]
        while path[-1] != s:
            path.append(parent[path[-1]])
        path.reverse()
        interior = path[1:-1]

        # Start tile and everything too close to it: no enemy may ever stand here.
        near_start = {c for c, d in dist.items() if d < MIN_ENEMY_START_DIST}
        near_start.add(s)

        k = spec.enemy_count
        enemy_cells = []
        if k > 0:
            flow, cut = self._vertex_cut(adj, s, e, k, near_start)
            if flow <= k:
                # Enemies can seal every route: the explorer must engage.
                enemy_cells = [c for c in cut if c not in near_start][:k]
            elif strict:
                return None
            else:
                # Loop: put enemies on the shortest route so detour vs fight is a real choice.
                candidates = [c for c in interior if c not in near_start]
                rng.shuffle(candidates)
                enemy_cells = candidates[:k]

            chosen = set(enemy_cells)
            extras = [c for c in interior if c not in near_start and c not in chosen]
            rng.shuffle(extras)
            enemy_cells = enemy_cells + extras[:max(0, k - len(enemy_cells))]

        # Remaining enemies (if the route had too few legal cells) come from legal floor cells.
        endpoints = {s, e}
        taken = set(enemy_cells)
        missing = k - len(enemy_cells)
        if missing > 0:
            enemy_pool = [
                c for c in floor
                if c not in taken
                and c not in near_start
                and (spec.allow_entities_on_endpoints or c not in endpoints)
            ]
            if len(enemy_pool) < missing:
                return None
            rng.shuffle(enemy_pool)
            enemy_cells = enemy_cells + enemy_pool[:missing]
        enemy_cells = enemy_cells[:k]  # hard guarantee: never more than requested

        taken = set(enemy_cells)
        artifact_pool = [
            c for c in floor
            if c not in taken
            and (spec.allow_entities_on_endpoints or c not in endpoints)
        ]
        if len(artifact_pool) < spec.artifact_count:
            return None
        rng.shuffle(artifact_pool)
        artifact_cells = artifact_pool[:spec.artifact_count]

        artifacts = tuple(
            to_artifact_definition(
                Artifact(
                    f"artifact-{i}",
                    Position(*cell),
                    rng.randint(spec.artifact_value_min, spec.artifact_value_max),
                )
            )
            for i, cell in enumerate(artifact_cells)
        )
        enemies = tuple(
            to_enemy_definition(
                Enemy(
                    f"enemy-{i}",
                    Position(*cell),
                    rng.randint(spec.enemy_penalty_min, spec.enemy_penalty_max),
                )
            )
            for i, cell in enumerate(enemy_cells)
        )
        return LevelDefinition(
            level_id=spec.level_id,
            profile_id=spec.profile_id,
            seed=seed,
            terrain=terrain,
            start=Position(*s),
            exit=Position(*e),
            character=to_character_definition(Character(spec.agent_id)),
            artifacts=artifacts,
            enemies=enemies,
        )
