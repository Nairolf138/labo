"""Compare measurement programs in small simulated instruments."""
import argparse
from itertools import product
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from main import Model, design_readout, fixed_sequence, run_program, synthesize


def latch_model(destructive=True, goal="selected", mode_cost=1, backup_cost=None):
    raw = ["".join(bits) for bits in product("01", repeat=3)]
    states = raw + ["spent0", "spent1"]
    desired = {
        state: (state[1 + int(state[0])] if goal == "selected"
                else str(int(state[1] == state[2])))
        for state in raw
    }
    actions = {}
    for name, column, cost in [("mode", 0, mode_cost), ("left", 1, 1), ("right", 2, 1)]:
        table = {}
        for state in states:
            if state.startswith("spent"):
                table[state] = [state[-1] if column == 0 else "unavailable", state]
            else:
                successor = "spent" + state[0] if destructive and column else state
                table[state] = [state[column], successor]
        actions[name] = {"cost": cost, "table": table}
    if backup_cost is not None:
        actions["backup"] = {
            "cost": backup_cost,
            "table": {state: [state, state] for state in states},
        }
    return {"states": states, "initial": desired, "actions": actions}


def one_shot():
    states = ["a", "b", "c", "spent"]
    actions = {
        "is_" + label: {"cost": 1, "table": {
            state: ["unavailable" if state == "spent" else str(int(state == label)), "spent"]
            for state in states
        }}
        for label in states[:3]
    }
    return {"states": states, "initial": {state: state for state in states[:3]}, "actions": actions}


def unlock():
    states = ["locked0", "locked1", "ready0", "ready1", "spent"]
    return {"states": states, "initial": {"locked0": "0", "locked1": "1"}, "actions": {
        "prepare": {"cost": 1, "table": {
            state: ["ok", state.replace("locked", "ready")] for state in states
        }},
        "read": {"cost": 1, "table": {
            state: [state[-1] if state.startswith("ready") else "unavailable", "spent"]
            for state in states
        }},
    }}


def evaluate(name, spec, folder=None, concurrent=None):
    model = Model(spec)
    result = synthesize(model)
    fixed = fixed_sequence(model)
    tested = []
    if result["status"] == "solved":
        for world, goal in model.initial:
            state = world

            def observe(action):
                nonlocal state
                reading, state = model.actions[action][1][state]
                return reading

            value, cost = run_program(model, result["program"], observe)
            assert value == goal, (name, world, value, goal)
            tested.append(cost)
        assert max(tested) == result["worstCost"]
    report = {"case": name, "adaptive": result.get("worstCost", result["status"]),
              "fixed": fixed.get("worstCost", fixed["status"]), "beliefs": result["beliefsExplored"],
              "worldsReplayed": len(tested)}
    if concurrent:
        design = design_readout(model, concurrent, max_width=2)
        assert design["status"] == "synthesized"
        decoder = {raw: goal for raw, goal in design["decoder"]}
        for state, goal in model.initial:
            raw = tuple(model.actions[channel][1][state][0] for channel in design["channels"])
            assert decoder[raw] == goal
        result["readout"] = design
        report.update(jointChannels=len(design["channels"]), transmittedBits=design["bits"])
    if folder:
        (folder / f"{name}.json").write_text(json.dumps(spec, indent=2) + "\n")
        (folder / f"{name}.resultat.json").write_text(json.dumps({**result, "fixed": fixed}, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    for name, model, concurrent in [
        ("effacable", latch_model(), None),
        ("persistant", latch_model(destructive=False), None),
        ("egalite_effacable", latch_model(goal="equality"), ["left", "right"]),
        ("couteux", latch_model(mode_cost=5, backup_cost=4), None),
        ("un_seul_essai", one_shot(), ["is_a", "is_b", "is_c"]),
        ("preparation", unlock(), None),
    ]:
        print(json.dumps(evaluate(name, model, args.out, concurrent), ensure_ascii=False))


if __name__ == "__main__":
    main()
