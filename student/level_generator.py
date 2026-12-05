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
        starts = list(floor)
        rng.shuffle(starts)

        for s in starts:
            if leaf_only and len(adj[s]) != 1:
                continue
            dist, parent = self._bfs(adj, s)
            exits = [
                c for c, d in sorted(dist.items())
                if c != s
                and spec.min_route_moves <= d <= spec.max_route_moves
                and (not leaf_only or len(adj[c]) == 1)
            ]
            rng.shuffle(exits)
            for e in exits:
                if spec.require_alternate_path and not self._has_alternate(adj, parent, s, e):
                    continue
                level = self._place(spec, seed, terrain, floor, s, e, rng)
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

    def _place(self, spec, seed, terrain, floor, s, e, rng):
        if spec.allow_entities_on_endpoints:
            pool = list(floor)
        else:
            pool = [c for c in floor if c != s and c != e]
        need = spec.artifact_count + spec.enemy_count
        if len(pool) < need:
            return None
        rng.shuffle(pool)
        artifact_cells = pool[:spec.artifact_count]
        enemy_cells = pool[spec.artifact_count:need]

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