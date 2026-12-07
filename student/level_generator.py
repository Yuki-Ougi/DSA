"""TODO: build a canonical level using the injected terrain generator."""
import random 
from collections import deque
from src.api import (GenerationFailure, LevelDefinition, LevelSpecification, Position, TerrainGeneratorContract, TerrainTopology, to_artifact_definition, to_character_definition, to_enemy_definition)
from src.student.character import Character
from src.student.artifact import Artifact
from src.student.enemy import Enemy

DIRS = ((-1, 0), (1, 0), (0, -1), (0, 1))

class LevelGenerator:
    """Use the supplied TerrainGeneratorContract; do not instantiate a replacement."""

    def __init__(self, terrain_generator: TerrainGeneratorContract) -> None:
        self._terrain_generator = terrain_generator

    def generate_level(self, specification: LevelSpecification, seed: int) -> LevelDefinition:
        import traceback
        try:
            return self._generate(specification, seed)
        except GenerationFailure:
            raise
        except Exception:
            traceback.print_exc()
            raise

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

    def _assemble(self, spec, seed, terrain, rng):
        floor = sorted(
            (r, c)
            for r in range(terrain.rows)
            for c in range(terrain.columns)
            if terrain.is_traversable(Position(r, c))
        )
        floor_set = set(floor)
        adj = {
            cell: [
                (cell[0] + dr, cell[1] + dc)
                for dr, dc in DIRS
                if (cell[0] + dr, cell[1] + dc) in floor_set
            ]
            for cell in floor
        }

        if sum(1 for c in floor if len(adj[c]) >= 3) < spec.min_branch_tiles:
            return None
        if sum(1 for c in floor if len(adj[c]) == 1) > spec.max_dead_end_tiles:
            return None

        leaf_only = spec.terrain_spec.topology == TerrainTopology.BRANCHING_TREE
        cache = {}
        pairs = []
        for s in floor:
            if leaf_only and len(adj[s]) != 1:
                continue
            cache[s] = self._bfs(adj, s)
            dist = cache[s][0]
            for c, d in dist.items():
                if (c != s
                        and spec.min_route_moves <= d <= spec.max_route_moves
                        and (not leaf_only or len(adj[c]) == 1)):
                    pairs.append((d, s, c))
        rng.shuffle(pairs)
        pairs.sort(key=lambda p: -p[0])

        for strict in (True, False):
            for d, s, e in pairs:
                parent = cache[s][1]
                if spec.require_alternate_path and not self._has_alternate(adj, parent, s, e):
                    continue
                level = self._place(spec, seed, terrain, floor, adj, parent, s, e, rng, strict)
                if level is not None:
                    return level
        return None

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

    def _has_alternate(self, adj, parent, s, e):
        path = [e]
        while path[-1] != s:
            path.append(parent[path[-1]])
        for i in range(len(path) - 1):
            banned = frozenset((path[i], path[i + 1]))
            seen = {s}
            queue = deque([s])
            while queue:
                cur = queue.popleft()
                if cur == e:
                    return True
                for n in adj[cur]:
                    if n not in seen and frozenset((cur, n)) != banned:
                        seen.add(n)
                        queue.append(n)
        return False

    def _vertex_cut(self, adj, s, e):
        if e in adj[s]:
            return 10 ** 6, []
        big = 10 ** 6
        cap = {}
        graph = {}

        def add(u, v, c):
            cap[(u, v)] = cap.get((u, v), 0) + c
            cap.setdefault((v, u), 0)
            graph.setdefault(u, []).append(v)
            graph.setdefault(v, []).append(u)

        for cell in adj:
            add((cell, 0), (cell, 1), big if cell == s or cell == e else 1)
            for n in adj[cell]:
                add((cell, 1), (n, 0), big)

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

        cut = [cell for cell in adj if (cell, 0) in prev and (cell, 1) not in prev]
        return flow, cut

    def _place(self, spec, seed, terrain, floor, adj, parent, s, e, rng, strict):
        path = [e]
        while path[-1] != s:
            path.append(parent[path[-1]])
        path.reverse()
        interior = path[1:-1]

        enemy_cells = []
        if spec.enemy_count > 0:
            flow, cut = self._vertex_cut(adj, s, e)
            if flow <= spec.enemy_count:
                enemy_cells = list(cut)
            elif strict:
                return None
            else:
                shuffled = list(interior)
                rng.shuffle(shuffled)
                enemy_cells = shuffled[:spec.enemy_count]

            extras = [c for c in interior if c not in enemy_cells]
            rng.shuffle(extras)
            enemy_cells = enemy_cells + extras[:spec.enemy_count - len(enemy_cells)]

        if spec.allow_entities_on_endpoints:
            pool = list(floor)
        else:
            pool = [c for c in floor if c != s and c != e]
        pool = [c for c in pool if c not in enemy_cells]
        missing = spec.enemy_count - len(enemy_cells)
        if len(pool) < missing + spec.artifact_count:
            return None
        rng.shuffle(pool)
        enemy_cells = enemy_cells + pool[:missing]
        artifact_cells = pool[missing:missing + spec.artifact_count]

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