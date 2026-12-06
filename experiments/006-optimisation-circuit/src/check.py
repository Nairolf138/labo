"""Cut every physical register at Q and check all pins and outputs by SAT."""

import copy
import json
import subprocess


def yosys(directory, script, log):
    command = ["yowasp-yosys", "-Q", "-T", "-p", script]
    path = directory / log
    with path.open("w") as stream:
        result = subprocess.run(command, cwd=directory, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"{path}\n{path.read_text()[-1800:]}")


def cut(module):
    m = copy.deepcopy(module)
    schema = {}
    for name, c in list(m["cells"].items()):
        ports = c["connections"]
        kind = c["type"]
        if kind.startswith("SB_DFF"):
            witness = c["attributes"]["obs_reg"]
            if witness in schema:
                raise ValueError("duplicate register tag")
            schema[witness] = (kind, c["parameters"])
            del m["cells"][name]
            for pin, bits in ports.items():
                label = f"witness_{witness}_{pin}"
                m["ports"][label] = {"bits": bits, "direction": "input" if pin == "Q" else "output"}
                m["netnames"][label] = {"bits": bits, "hide_name": 0, "attributes": {}}
        elif kind == "SB_LUT4":
            inputs = [ports[f"I{i}"][0] for i in range(4)]
            m["cells"][name] = {"type": "$lut", "attributes": {}, "hide_name": 1,
                                "parameters": {"WIDTH": format(4, "032b"), "LUT": c["parameters"]["LUT_INIT"]},
                                "port_directions": {"A": "input", "Y": "output"},
                                "connections": {"A": inputs, "Y": ports["O"]}}
        elif not (kind.startswith("$_") or kind == "$lut"):
            raise ValueError(f"unmodelled component {kind}")
    if not schema:
        raise ValueError("expected physical registers")
    return m, schema


def prove(directory, before, after):
    gold, original_schema = cut(before)
    gate, mapped_schema = cut(after)
    if original_schema != mapped_schema:
        raise ValueError("registers or their primitive/parameters changed")
    if gold["ports"].keys() != gate["ports"].keys():
        raise ValueError("different observation points")
    (directory / "proof.json").write_text(json.dumps({"modules": {"gold": gold, "gate": gate}}))
    yosys(directory, "read_json proof.json; equiv_make gold gate equiv; "
          "prep -top equiv; equiv_simple; equiv_status -assert", "proof.log")
    return {"registers": len(original_schema),
            "compared_output_bits_including_register_pins": sum(len(p["bits"]) for p in gold["ports"].values()
                                                               if p["direction"] == "output")}
