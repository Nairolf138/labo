"""Synthétise un programme de mesure optimal dans un monde fini."""
import argparse
from collections import defaultdict
from heapq import heappop, heappush
from itertools import combinations, count
import json
from pathlib import Path


class SearchLimit(ValueError):
    """The search ended before it could decide the problem."""


class Model:
    def __init__(self, data):
        states = data["states"]
        goals = data["initial"]
        actions = data["actions"]
        if not isinstance(states, list) or not states or not all(isinstance(s, str) for s in states):
            raise ValueError("states must be a nonempty list of strings")
        if len(set(states)) != len(states) or len(states) > 256:
            raise ValueError("expected at most 256 distinct states")
        if not isinstance(goals, dict) or not goals or not set(goals).issubset(states):
            raise ValueError("initial must map some states to their expected answers")
        if not all(isinstance(goal, str) for goal in goals.values()):
            raise ValueError("expected answers must be strings")
        if not isinstance(actions, dict) or len(actions) > 64:
            raise ValueError("expected at most 64 named actions")
        self.initial = frozenset(goals.items())
        self.actions = {}
        for name, action in actions.items():
            cost, table = action["cost"], action["table"]
            if type(cost) is not int or cost <= 0:
                raise ValueError(f"{name}: cost must be a positive integer")
            if not isinstance(table, dict) or set(table) != set(states):
                raise ValueError(f"{name}: every state needs a transition")
            for row in table.values():
                if not isinstance(row, list) or len(row) != 2 or not isinstance(row[0], str) or row[1] not in states:
                    raise ValueError(f"{name}: expected [observation, next_state]")
            self.actions[name] = (cost, {s: tuple(table[s]) for s in states})

    def outcomes(self, belief, action):
        """One possible state of knowledge for each visible response."""
        _, table = self.actions[action]
        branches = defaultdict(set)
        for state, goal in belief:
            response, next_state = table[state]
            branches[response].add((next_state, goal))
        return {key: frozenset(branches[key]) for key in sorted(branches)}


def answer(belief):
    values = {goal for _, goal in belief}
    return next(iter(values)) if len(values) == 1 else None


def build_graph(model, limit):
    beliefs = [model.initial]
    indices = {model.initial: 0}
    graph = []
    for belief in beliefs:
        choices = {}
        if answer(belief) is None:
            for action in model.actions:
                branches = {}
                for response, successor in model.outcomes(belief, action).items():
                    if successor not in indices:
                        if len(beliefs) >= limit:
                            raise SearchLimit("belief graph limit exceeded")
                        indices[successor] = len(beliefs)
                        beliefs.append(successor)
                    branches[response] = indices[successor]
                choices[action] = branches
        graph.append(choices)
    return beliefs, graph


def minimax(model, beliefs, graph):
    """Solve backward from terminal answers. An action needs every successor."""
    edges, pending, parents = [], [], defaultdict(list)
    queue = []
    for index, choices in enumerate(graph):
        if answer(beliefs[index]) is not None:
            heappush(queue, (0, index, ""))
        for action, branches in choices.items():
            edge = len(edges)
            successors = set(branches.values())
            edges.append((index, action))
            pending.append(len(successors))
            for successor in successors:
                parents[successor].append(edge)

    costs, policy = {}, {}
    while queue:
        cost, index, action = heappop(queue)
        if index in costs:
            continue
        costs[index] = cost
        policy[index] = action
        for edge in parents[index]:
            pending[edge] -= 1
            if pending[edge] == 0:
                parent, name = edges[edge]
                # The last successor settled has the highest optimal cost.
                heappush(queue, (model.actions[name][0] + cost, parent, name))
    return costs, policy


def losing_certificate(beliefs, graph, costs):
    """For every action, exhibit a response that keeps the answer ambiguous."""
    indices = {0: 0}
    reachable = [0]
    rows = []
    for index in reachable:
        responses = {}
        for action, branches in graph[index].items():
            response, successor = next((response, i) for response, i in branches.items() if i not in costs)
            if successor not in indices:
                indices[successor] = len(reachable)
                reachable.append(successor)
            responses[action] = [response, indices[successor]]
        rows.append({"belief": sorted(beliefs[index]), "responses": responses})
    return rows


def check_obstruction(model, rows):
    """The environment can keep a policy inside this ambiguous set forever."""
    if not rows:
        raise ValueError("empty obstruction")
    beliefs = [frozenset(map(tuple, row["belief"])) for row in rows]
    if beliefs[0] != model.initial:
        raise ValueError("obstruction starts from another problem")
    for belief, row in zip(beliefs, rows):
        if len({goal for _, goal in belief}) < 2 or set(row["responses"]) != set(model.actions):
            raise ValueError("obstruction must remain ambiguous under every action")
        for action, (response, index) in row["responses"].items():
            if type(index) is not int or not 0 <= index < len(rows):
                raise ValueError("obstruction points outside its invariant")
            if model.outcomes(belief, action).get(response) != beliefs[index]:
                raise ValueError("obstruction contains an invalid transition")


def synthesize(model, limit=20000):
    beliefs, graph = build_graph(model, limit)
    costs, policy = minimax(model, beliefs, graph)
    if 0 not in costs:
        rows = losing_certificate(beliefs, graph, costs)
        check_obstruction(model, rows)
        return {"status": "impossible", "beliefsExplored": len(beliefs), "obstruction": rows}

    indices = {0: 0}
    reachable = [0]
    nodes = []
    for index in reachable:
        value = answer(beliefs[index])
        if value is not None:
            nodes.append({"answer": value})
            continue
        action = policy[index]
        branches = {}
        for response, successor in graph[index][action].items():
            if successor not in indices:
                indices[successor] = len(reachable)
                reachable.append(successor)
            branches[response] = indices[successor]
        nodes.append({"measure": action, "branches": branches})
    return {"status": "solved", "worstCost": costs[0], "beliefsExplored": len(beliefs), "program": nodes}


def run_program(model, program, measure):
    """At runtime the program only sees responses returned by the instrument."""
    index = 0
    cost = 0
    # Positive costs and decreasing remaining optimal cost imply a finite DAG.
    for _ in program:
        node = program[index]
        if "answer" in node:
            return node["answer"], cost
        action = node["measure"]
        cost += model.actions[action][0]
        index = node["branches"][measure(action)]
    raise ValueError("cyclic measurement program")


def fixed_sequence(model, limit=20000):
    """Optimal list of actions chosen before seeing any responses."""
    start = frozenset([model.initial]) if answer(model.initial) is None else frozenset()
    order = count()
    queue = [(0, next(order), start, ())]
    distances = {start: 0}
    while queue:
        cost, _, frontier, previous = heappop(queue)
        if cost != distances[frontier]:
            continue
        if not frontier:
            return {"status": "solved", "worstCost": cost, "sequence": previous}
        for action, (price, _) in model.actions.items():
            next_frontier = frozenset(
                successor
                for belief in frontier
                for successor in model.outcomes(belief, action).values()
                if answer(successor) is None
            )
            total = cost + price
            if next_frontier in distances and distances[next_frontier] <= total:
                continue
            if next_frontier not in distances and len(distances) >= limit:
                raise SearchLimit("fixed-sequence search limit exceeded")
            distances[next_frontier] = total
            heappush(queue, (total, next(order), next_frontier, (*previous, action)))
    return {"status": "impossible"}


def design_readout(model, concurrent, max_width):
    """Synthesize a one-shot readout for channels explicitly exposable together."""
    if not isinstance(concurrent, list) or not all(isinstance(name, str) for name in concurrent):
        raise ValueError("concurrent must be a list of channel names")
    if len(concurrent) > 16 or len(set(concurrent)) != len(concurrent):
        raise ValueError("expected at most 16 distinct concurrent channels")
    if not set(concurrent) <= model.actions.keys():
        raise ValueError("unknown concurrent channel")
    if not 1 <= max_width <= 4:
        raise ValueError("joint width must be from 1 to 4")

    states = sorted(model.initial)
    checked = 0
    for width in range(1, min(len(concurrent), max_width) + 1):
        for names in combinations(concurrent, width):
            checked += 1
            tables = [model.actions[name][1] for name in names]
            decoder = {}
            for state, goal in states:
                observations = tuple(table[state][0] for table in tables)
                transitions = {table[state][1] for table in tables}
                if len(transitions) != 1 or decoder.get(observations, goal) != goal:
                    break
                decoder[observations] = goal
            else:
                return {
                    "status": "synthesized", "channels": names, "combinationsChecked": checked,
                    "channelCost": sum(model.actions[name][0] for name in names),
                    "symbols": len(set(decoder.values())),
                    "bits": (len(set(decoder.values())) - 1).bit_length(),
                    "decoder": [[raw, goal] for raw, goal in sorted(decoder.items())],
                }
    return {"status": "no-readout", "combinationsChecked": checked}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("--compare-fixed", action="store_true")
    parser.add_argument("--concurrent", nargs="+", help="channels physically available in one read")
    parser.add_argument("--joint-width", type=int, default=2)
    parser.add_argument("--limit", type=int, default=20000)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("limit must be positive")
    try:
        model = Model(json.loads(args.model.read_bytes()))
        try:
            result = synthesize(model, args.limit)
        except SearchLimit as error:
            result = {"status": "inconclusive", "reason": str(error)}
        if args.compare_fixed:
            try:
                result["fixed"] = fixed_sequence(model, args.limit)
            except SearchLimit as error:
                result["fixed"] = {"status": "inconclusive", "reason": str(error)}
        if args.concurrent is not None:
            result["readout"] = design_readout(model, args.concurrent, args.joint_width)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        print(json.dumps({"status": "error", "reason": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 2 if result["status"] == "inconclusive" else 0


if __name__ == "__main__":
    raise SystemExit(main())
