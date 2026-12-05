"""TODO: select one public action from each immutable world observation."""
import heapq
from src.api import WorldAction, WorldSnapshot, Position, WorldActionType

MOVES = {
    (-1, 0): WorldActionType.MOVE_NORTH,
    (1, 0): WorldActionType.MOVE_SOUTH,
    (0, -1): WorldActionType.MOVE_WEST,
    (0, 1): WorldActionType.MOVE_EAST,
}


class AgentController:
    """A new controller is constructed for each run; arrival still needs EXIT."""
    def __init__(self) -> None:
        pass

    def choose_action(self, state: WorldSnapshot, agent_id: str) -> WorldAction:
        here = state.agent_position
        level = state.level
        exit_pos = level.exit
        here_t = (here.row, here.column)
        exit_t = (exit_pos.row, exit_pos.column)

        statics = {}
        has_patrol = False
        for obs in state.enemy_observations:
            if obs.phase is not None:
                has_patrol = True
            elif obs.position is not None:
                statics[(obs.position.row, obs.position.column)] = obs.enemy_id
        penalties = {e.enemy_id: e.encounter_penalty for e in level.enemies}

        if has_patrol:
            patrol_now = self._patrol_cells(state, 1)
            for art in level.artifacts:
                if (art.artifact_id not in state.collected_artifact_ids
                        and art.position == here
                        and art.value > state.deduction_rate
                        and here_t not in patrol_now):
                    return WorldAction(WorldActionType.COLLECT, target_id=art.artifact_id)
            if here == exit_pos:
                return WorldAction(WorldActionType.EXIT)
            action = self._timed_route(state, here_t, exit_t, statics, penalties)
            return action if action is not None else WorldAction.wait()

        target = exit_pos
        dist_here = self._costs(state, here_t, statics, penalties, False)
        direct = dist_here.get(exit_t)
        if direct is not None:
            dist_exit = self._costs(state, exit_t, statics, penalties, True)
            best = None
            for art in level.artifacts:
                if art.artifact_id in state.collected_artifact_ids:
                    continue
                a = (art.position.row, art.position.column)
                if a not in dist_here or a not in dist_exit:
                    continue
                extra = dist_here[a] + 1 + dist_exit[a] - direct
                gain = art.value - state.deduction_rate * extra
                if gain > 0 and (best is None or gain > best[0]):
                    best = (gain, art)
            if best is not None:
                art = best[1]
                if art.position == here:
                    return WorldAction(WorldActionType.COLLECT, target_id=art.artifact_id)
                target = art.position

        if here == exit_pos:
            return WorldAction(WorldActionType.EXIT)

        path = self._route(state, here, target, statics, penalties)
        if path is None or len(path) < 2:
            return WorldAction.wait()
        nxt = path[1]

        key = (nxt.row, nxt.column)
        if key in statics:
            return WorldAction(WorldActionType.ENGAGE, target_id=statics[key])

        d = (nxt.row - here.row, nxt.column - here.column)
        return WorldAction(MOVES[d])

    def _costs(self, state, source, enemies, penalties, reverse):
        terrain = state.terrain

        def cell_cost(c):
            if c in enemies:
                return 2 + penalties.get(enemies[c], 0)
            return 1

        dist = {source: 0}
        pq = [(0, source)]
        while pq:
            d, cur = heapq.heappop(pq)
            if d > dist[cur]:
                continue
            for dr, dc in MOVES:
                n = (cur[0] + dr, cur[1] + dc)
                if not terrain.is_traversable(Position(*n)):
                    continue
                nd = d + cell_cost(cur if reverse else n)
                if nd < dist.get(n, float("inf")):
                    dist[n] = nd
                    heapq.heappush(pq, (nd, n))
        return dist

    def _patrol_cells(self, state, k):
        defs = {p.enemy_id: p for p in state.level.patrols}
        cells = set()
        for obs in state.enemy_observations:
            d = defs.get(obs.enemy_id)
            if d is None or obs.phase is None:
                continue
            pos = d.positions[(obs.phase + k) % d.period]
            cells.add((pos.row, pos.column))
        return cells

    def _timed_route(self, state, start, goal, statics, penalties):
        terrain = state.terrain
        horizon = state.max_turns - state.turn
        if state.deadline_turn is not None:
            horizon = min(horizon, state.deadline_turn - state.turn)
        patrols = [self._patrol_cells(state, k) for k in range(horizon + 3)]

        best = {(start, 0): 0}
        first = {}
        pq = [(0, 0, start)]
        while pq:
            cost, k, cell = heapq.heappop(pq)
            if cost > best.get((cell, k), float("inf")):
                continue
            if cell == goal and k + 1 <= horizon and (cell, k) in first:
                return first[(cell, k)]

            options = []
            if k + 1 <= horizon and cell not in patrols[k + 1]:
                options.append((cell, k + 1, 1, WorldAction.wait()))
            for (dr, dc), move in MOVES.items():
                n = (cell[0] + dr, cell[1] + dc)
                if not terrain.is_traversable(Position(*n)):
                    continue
                if n in statics:
                    if (k + 2 <= horizon and cell not in patrols[k + 1]
                            and n not in patrols[k + 2]):
                        extra = 2 + penalties.get(statics[n], 0)
                        options.append((n, k + 2, extra,
                                        WorldAction(WorldActionType.ENGAGE,
                                                    target_id=statics[n])))
                elif k + 1 <= horizon and n not in patrols[k] and n not in patrols[k + 1]:
                    options.append((n, k + 1, 1, WorldAction(move)))

            for n, nk, step_cost, act in options:
                nc = cost + step_cost
                if nc < best.get((n, nk), float("inf")):
                    best[(n, nk)] = nc
                    first[(n, nk)] = first[(cell, k)] if (cell, k) in first else act
                    heapq.heappush(pq, (nc, nk, n))
        return None

    def _route(self, state, start, goal, enemies, penalties):
        terrain = state.terrain
        s = (start.row, start.column)
        g = (goal.row, goal.column)
        dist = {s: 0}
        prev = {}
        pq = [(0, s)]
        while pq:
            d, cur = heapq.heappop(pq)
            if cur == g:
                break
            if d > dist[cur]:
                continue
            for dr, dc in MOVES:
                nxt = (cur[0] + dr, cur[1] + dc)
                if not terrain.is_traversable(Position(*nxt)):
                    continue
                cost = 1
                if nxt in enemies:
                    cost += 1 + penalties.get(enemies[nxt], 0)
                nd = d + cost
                if nd < dist.get(nxt, float("inf")):
                    dist[nxt] = nd
                    prev[nxt] = cur
                    heapq.heappush(pq, (nd, nxt))
        if g not in dist:
            return None
        out = [Position(*g)]
        cur = g
        while cur != s:
            cur = prev[cur]
            out.append(Position(*cur))
        return out[::-1]
