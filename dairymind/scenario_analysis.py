"""Shared automatic scenario comparisons and deterministic policy selection."""
import math
from statistics import median

import numpy as np


def percentile(values, fraction):
    return float(np.quantile(values, fraction))


def demand_changes(rows, demand):
    """Compare each recorded day with the preceding 28 observed days."""
    values = [row[demand] for row in rows]
    return [100 * (value / prior - 1)
            for index, value in enumerate(values) if index >= 28
            if (prior := median(values[index - 28:index])) > 0]


def case(key, label, assumptions, inputs=None, *, observed=0, evidence="", sources=(), components=()):
    return {
        "id": key, "label": label, "status": "evaluated" if inputs is not None else "insufficient",
        "kind": "historical analogue" if key == "routine" else "hypothetical",
        "observed": observed, "evidence": evidence, "sources": list(sources),
        "assumptions": assumptions, "inputs": inputs, "components": list(components),
    }


def combine(key, label, cases, members):
    components = [cases[member] for member in members if cases[member]["inputs"] is not None]
    if len(components) < 2:
        return case(key, label, "At least two independently supported drivers are required.")
    inputs = {}
    for component in components:
        for field, value in component["inputs"].items():
            if field in inputs and inputs[field] != value:
                raise ValueError(f"Conflicting scenario inputs for {field}")
            inputs[field] = value
    return case(key, label, "Apply these drivers to the same replay days. " + " ".join(
        component["assumptions"] for component in components
    ), inputs, evidence="Co-occurrence is a modeled sensitivity.",
        sources=sorted({source for component in components for source in component["sources"]}),
        components=[component["id"] for component in components])


def select_policy(scores):
    """Compare one policy across cases with minimax regret. Higher scores are better."""
    ceiling = {case_id: max(values[case_id] for values in scores.values())
               for case_id in next(iter(scores.values()))}
    ranking = []
    for policy, values in scores.items():
        regrets = {key: round(best - values[key], 3) for key, best in ceiling.items()}
        ranking.append({"policy": policy, "max_regret": max(regrets.values()),
                        "mean_regret": round(math.fsum(regrets.values()) / len(regrets), 3),
                        "regret_by_case": regrets})
    ranking.sort(key=lambda row: (row["max_regret"], row["mean_regret"]))
    return ranking[0]["policy"], ranking


def choose_reference(cases, losses):
    combined = [entry["id"] for entry in cases if entry["components"] and entry["id"] in losses]
    return max(combined, key=losses.__getitem__) if combined else "routine"


def interaction(entry, values):
    """Residual above the additive single-driver changes from a common routine replay."""
    members = entry["components"]
    if not members or any(member not in values for member in (*members, entry["id"], "routine")):
        return None
    return round(values[entry["id"]] - values["routine"] -
                 math.fsum(values[member] - values["routine"] for member in members), 3)
