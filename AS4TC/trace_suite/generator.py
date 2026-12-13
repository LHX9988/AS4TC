#!/usr/bin/env python3
"""Generate MAS task graphs, message schedules and fault events from seeded distributions.

The traces describe workload inputs before model inference and ledger execution.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import platform
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import scipy
from scipy.stats import t as student_t

SCENARIOS = {
    "large": {"agents": 1000, "tokens_per_capsule": 512, "malicious_service_fraction": 0.10},
    "long": {"agents": 600, "tokens_per_capsule": 4096, "malicious_service_fraction": 0.10},
    "adversarial": {"agents": 600, "tokens_per_capsule": 512, "malicious_service_fraction": 0.25},
}
ROLES = ["planner", "retriever", "executor", "reviewer", "aggregator"]
TEMPLATES = {
    "chain": {
        "roles": ["planner", "retriever", "executor", "reviewer"],
        "edges": [(0, 1), (1, 2), (2, 3)],
    },
    "fork_join": {
        "roles": ["planner", "retriever", "retriever", "executor", "reviewer", "aggregator"],
        "edges": [(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (4, 5)],
    },
    "multi_stage": {
        "roles": ["planner", "retriever", "retriever", "executor", "executor", "reviewer", "reviewer", "aggregator"],
        "edges": [(0, 1), (0, 2), (1, 3), (2, 4), (3, 5), (4, 5), (3, 6), (4, 6), (5, 7), (6, 7)],
    },
}
PARAMETERS = {
    "origin": "STOCHASTIC_WORKLOAD_GENERATOR",
    "validators": 120,
    "initial_validator_shards": 6,
    "malicious_validator_fraction": 0.10,
    "warmup_s": 60.0,
    "measurement_s": 600.0,
    "horizon_s": 660.0,
    "baseline_tasks_per_agent_s": 0.01,
    "burst_period_s": 60.0,
    "burst_duration_s": 10.0,
    "burst_rate_multiplier": 2.0,
    "background_rate_multiplier": 0.8,
    "template_probabilities": [0.4, 0.4, 0.2],
    "content_labels": ["text", "code", "embedding"],
    "content_probabilities": [0.6, 0.3, 0.1],
    "communities": 6,
    "node_in_base_community_probability": 0.85,
    "nominal_step_fixed_s": 0.02,
    "nominal_step_lognormal_median_s": 0.10,
    "nominal_step_lognormal_sigma": 0.35,
    "service_attack_attempt_probability": 0.20,
    "service_attack_types": ["replay", "payload_modification", "parent_manipulation"],
    "validator_attack_attempt_probability": 0.20,
    "validator_attack_types": ["vote_omission", "equivocation", "delayed_vote"],
    "validator_opportunity_period_s": 1.0,
    "initial_view_timeout_ms": 200,
    "delayed_vote_ms": 400,
    "agent_role_rule": "agent_id modulo 5",
    "agent_community_rule": "floor(agent_id / 5) modulo 6",
    "dynamic_community_drift": False,
    "measurement_counting": "tasks released in [60,660), including all descendant messages and nominal tails",
    "RNG_stream_ids": {
        "arrivals": 1, "template_and_content": 2, "role_assignment": 3,
        "nominal_step_times": 4, "service_identities": 5,
        "service_attack_attempts": 6, "validator_identities": 7,
        "validator_attack_attempts": 8,
    },
}


def rng(seed: int, stream: int):
    return np.random.default_rng(np.random.SeedSequence([seed, stream]))


def deterministic_gzip_csv(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"No rows for {path}")
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=6) as z:
            with io.TextIOWrapper(z, encoding="utf-8", newline="") as txt:
                writer = csv.DictWriter(txt, fieldnames=list(rows[0]))
                writer.writeheader()
                for row in rows:
                    writer.writerow({k: json.dumps(v, separators=(",", ":")) if isinstance(v, (list, dict)) else v
                                     for k, v in row.items()})


def arrival_times(seed: int, agents: int):
    gen = rng(seed, 1)
    result = []
    base = agents * PARAMETERS["baseline_tasks_per_agent_s"]
    for start in np.arange(0.0, PARAMETERS["horizon_s"], 60.0):
        for a, b, multiplier in [(start, start + 10, 2.0), (start + 10, start + 60, 0.8)]:
            count = int(gen.poisson(base * multiplier * (b - a)))
            result.extend(gen.uniform(a, b, count).tolist())
    return sorted(result)


def generate(seed: int, scenario: str, sample_dir: Path | None = None):
    cfg = SCENARIOS[scenario]
    n = cfg["agents"]
    types = list(TEMPLATES)
    r_structure, r_assign, r_times = rng(seed, 2), rng(seed, 3), rng(seed, 4)
    role_pools = {(role, comm): [i for i in range(n) if ROLES[i % 5] == role and (i // 5) % 6 == comm]
                  for role in ROLES for comm in range(6)}
    assert all(role_pools.values())
    bad_agents = set(map(int, rng(seed, 5).permutation(n)[:round(n * cfg["malicious_service_fraction"])]))
    bad_validators = set(map(int, rng(seed, 7).permutation(120)[:12]))
    tasks, messages = [], []
    by_task = {}
    for ordinal, release in enumerate(arrival_times(seed, n)):
        task_id = f"{scenario}:{seed}:t{ordinal:06d}"
        template_name = types[int(r_structure.choice(3, p=[0.4, 0.4, 0.2]))]
        content = PARAMETERS["content_labels"][int(r_structure.choice(3, p=[0.6, 0.3, 0.1]))]
        community = int(r_structure.integers(6))
        spec = TEMPLATES[template_name]
        assignment = []
        for role in spec["roles"]:
            local = r_assign.random() < 0.85
            comm = community if local else int(r_assign.choice([c for c in range(6) if c != community]))
            assignment.append(int(r_assign.choice(role_pools[(role, comm)])))
        incoming = defaultdict(list)
        for edge_idx, (source, target) in enumerate(spec["edges"]):
            assert source < target
            incoming[target].append((edge_idx, source))
        durations = 0.02 + r_times.lognormal(math.log(0.1), 0.35, len(assignment))
        finishes, depths = [], []
        for node in range(len(assignment)):
            predecessor_nodes = [p for _, p in incoming[node]]
            start = max([finishes[p] for p in predecessor_nodes], default=release)
            finishes.append(float(start + durations[node]))
            depths.append(max([depths[p] + 1 for p in predecessor_nodes], default=0))
        measurement = 60 <= release < 660
        task = dict(record_origin="generated_task_metadata_no_inference", task_id=task_id, seed=seed, scenario=scenario,
                    release_s=float(release), measurement_cohort=measurement,
                    template=template_name, content_label=content,
                    semantic_community=community, operation_count=len(assignment),
                    exchange_count=len(spec["edges"]), dependency_depth_edges=max(depths),
                    participant_agent_ids=assignment, operation_roles=spec["roles"])
        tasks.append(task)
        by_task[task_id] = task
        for edge_idx, (source, target) in enumerate(spec["edges"]):
            event_id = f"{task_id}:e{edge_idx:02d}"
            parents = [f"{task_id}:e{idx:02d}" for idx, _ in incoming[source]]
            assert assignment[source] != assignment[target]
            messages.append(dict(record_origin="generated_nominal_schedule_no_inference", event_id=event_id, task_id=task_id,
                                 source_agent=assignment[source], destination_agent=assignment[target],
                                 source_operation=source, destination_operation=target,
                                 nominal_release_s=finishes[source], parent_event_ids=parents,
                                 declared_token_count=cfg["tokens_per_capsule"],
                                 content_label=content, measurement_cohort=measurement))
    messages.sort(key=lambda x: (x["nominal_release_s"], x["event_id"]))
    message_map = {}
    for msg in messages:
        for parent in msg["parent_event_ids"]:
            assert parent in message_map
            pm = message_map[parent]
            assert pm["task_id"] == msg["task_id"]
            assert pm["destination_operation"] == msg["source_operation"]
            assert pm["destination_agent"] == msg["source_agent"]
            assert pm["nominal_release_s"] < msg["nominal_release_s"]
        message_map[msg["event_id"]] = msg
    assert len(message_map) == len(messages)

    # Attack specifications are a separate overlay; the valid workload is not mutated.
    attack_rng = rng(seed, 6)
    previous = defaultdict(list)
    attacks = []
    for msg in messages:
        source = msg["source_agent"]
        # Draw consistently for all events, including honest sources.
        draw, kind = attack_rng.random(), int(attack_rng.integers(3))
        if source in bad_agents and draw < 0.2:
            typ = PARAMETERS["service_attack_types"][kind]
            applicable = True
            reason = ""
            target = ""
            modification = ""
            if typ == "replay":
                # Fan-out siblings may have identical nominal release times.
                # Replay requires a strictly earlier record, not merely one
                # ordered first by an arbitrary event-id tie break.
                earlier = next((event for event in reversed(previous[source])
                                if message_map[event]["nominal_release_s"] < msg["nominal_release_s"]), None)
                if earlier is not None:
                    target = earlier
                    assert message_map[target]["nominal_release_s"] < msg["nominal_release_s"]
                    modification = "resubmit earlier capsule with its original identifiers"
                else:
                    applicable = False
                    reason = "no earlier capsule from this producer"
            elif typ == "parent_manipulation":
                if msg["parent_event_ids"]:
                    target = msg["parent_event_ids"][0]
                    modification = f"replace first parent with nonexistent:{msg['event_id']}"
                else:
                    applicable = False
                    reason = "source operation has no parent message"
            else:
                modification = "modify payload byte 0 after its commitment is formed"
            attacks.append(dict(trigger_event_id=msg["event_id"], task_id=msg["task_id"],
                                source_agent=source, nominal_trigger_s=msg["nominal_release_s"],
                                measurement_cohort=msg["measurement_cohort"], attack_type=typ,
                                applicable=applicable, skipped_reason=reason,
                                target_event_id=target, modification=modification))
        previous[source].append(msg["event_id"])

    validator_rng = rng(seed, 8)
    validator_attacks = []
    # Draw by (nominal round, validator id), independently of service workloads.
    for rnd in range(660):
        draws = validator_rng.random(120)
        kinds = validator_rng.integers(3, size=120)
        for validator in sorted(bad_validators):
            if draws[validator] < 0.2:
                typ = PARAMETERS["validator_attack_types"][int(kinds[validator])]
                validator_attacks.append(dict(validator_id=validator, initial_shard=validator // 20,
                                             nominal_round=rnd, nominal_time_s=float(rnd),
                                             measurement_window=60 <= rnd < 660,
                                             attack_type=typ, additional_delay_ms=400 if typ == "delayed_vote" else 0))

    mt = [x for x in tasks if x["measurement_cohort"]]
    mm = [x for x in messages if x["measurement_cohort"]]
    ma = [x for x in attacks if x["measurement_cohort"]]
    mv = [x for x in validator_attacks if x["measurement_window"]]
    interarrivals = np.diff([x["release_s"] for x in mt])
    burst_count = sum((x["release_s"] % 60) < 10 for x in mt)
    template_count = Counter(x["template"] for x in mt)
    task_content_count = Counter(x["content_label"] for x in mt)
    message_content_count = Counter(x["content_label"] for x in mm)
    attempt_count = Counter(x["attack_type"] for x in ma)
    applied_count = Counter(x["attack_type"] for x in ma if x["applicable"])
    validator_count = Counter(x["attack_type"] for x in mv)
    outgoing_bad = sum(m["source_agent"] in bad_agents for m in mm)
    same_community = sum((m["source_agent"] // 5) % 6 == (m["destination_agent"] // 5) % 6 for m in mm)
    run = dict(scenario=scenario, seed=seed, agents=n,
               malicious_service_agents=len(bad_agents), malicious_validators=len(bad_validators),
               tasks=len(mt), messages=len(mm), tasks_including_warmup=len(tasks),
               messages_including_warmup=len(messages),
               mean_exchanges_per_task=float(np.mean([x["exchange_count"] for x in mt])),
               mean_operations_per_task=float(np.mean([x["operation_count"] for x in mt])),
               mean_dependency_depth_edges=float(np.mean([x["dependency_depth_edges"] for x in mt])),
               mean_parent_count_per_message=float(np.mean([len(x["parent_event_ids"]) for x in mm])),
               mean_interarrival_ms=float(np.mean(interarrivals) * 1000),
               interarrival_cv=float(np.std(interarrivals, ddof=1) / np.mean(interarrivals)),
               burst_task_fraction_pct=100 * burst_count / len(mt),
               mean_declared_tokens_per_capsule=cfg["tokens_per_capsule"],
               nominal_message_release_rate_s=len(mm) / 600,
               nominal_declared_token_rate_s=len(mm) * cfg["tokens_per_capsule"] / 600,
               unique_agents_used=len({a for x in mt for a in x["participant_agent_ids"]}),
               unique_directed_A2A_edges=len({(x["source_agent"], x["destination_agent"]) for x in mm}),
               same_semantic_community_exchange_pct=100 * same_community / len(mm),
               service_malicious_source_messages=outgoing_bad,
               service_attack_attempts=len(ma),
               service_applicable_attacks=sum(x["applicable"] for x in ma),
               service_skipped_attacks=sum(not x["applicable"] for x in ma),
               service_attack_attempt_fraction_pct=100 * len(ma) / outgoing_bad if outgoing_bad else 0,
               validator_opportunities=600 * 120,
               malicious_validator_opportunities=600 * 12,
               validator_attack_attempts=len(mv),
               validator_attack_fraction_pct=100 * len(mv) / (600 * 12),
               max_initial_shard_bad_validators=max(sum(u // 20 == k for u in bad_validators) for k in range(6)),
               measurement_messages_nominally_after_660=sum(x["nominal_release_s"] >= 660 for x in mm))
    for typ in TEMPLATES:
        run[f"tasks_{typ}"] = template_count[typ]
        run[f"task_fraction_{typ}_pct"] = 100 * template_count[typ] / len(mt)
    for typ in PARAMETERS["content_labels"]:
        run[f"task_content_{typ}"] = task_content_count[typ]
        run[f"task_content_{typ}_pct"] = 100 * task_content_count[typ] / len(mt)
        run[f"message_content_{typ}_pct"] = 100 * message_content_count[typ] / len(mm)
    for typ in PARAMETERS["service_attack_types"]:
        run[f"service_attempts_{typ}"] = attempt_count[typ]
        run[f"service_applicable_{typ}"] = applied_count[typ]
    for typ in PARAMETERS["validator_attack_types"]:
        run[f"validator_attempts_{typ}"] = validator_count[typ]

    if sample_dir:
        sample_dir.mkdir(parents=True, exist_ok=True)
        deterministic_gzip_csv(sample_dir / "tasks.csv.gz", tasks)
        deterministic_gzip_csv(sample_dir / "messages.csv.gz", messages)
        deterministic_gzip_csv(sample_dir / "service_fault_overlay.csv.gz", attacks)
        deterministic_gzip_csv(sample_dir / "validator_fault_overlay.csv.gz", validator_attacks)
        observations = defaultdict(lambda: [0, 0])
        for msg in messages:
            if msg["nominal_release_s"] < 660:
                key = (int(math.floor(msg["nominal_release_s"])), msg["source_agent"], msg["destination_agent"])
                observations[key][0] += 1
                observations[key][1] += msg["declared_token_count"]
        edge_rows = [dict(window_start_s=w, source_agent=s, destination_agent=d,
                          offered_message_count=val[0], offered_declared_tokens=val[1])
                     for (w, s, d), val in sorted(observations.items())]
        deterministic_gzip_csv(sample_dir / "interaction_edges.csv.gz", edge_rows)
        identity_truth = dict(origin="STOCHASTIC_WORKLOAD_GENERATOR", scenario=scenario, seed=seed,
                              malicious_service_agents=sorted(bad_agents),
                              malicious_validators=sorted(bad_validators),
                              note="Evaluation-only truth. Do not expose to the proposal generator.")
        (sample_dir / "adversary_ground_truth.json").write_text(json.dumps(identity_truth, indent=2) + "\n")
        (sample_dir / "run_summary.json").write_text(json.dumps(run, indent=2) + "\n")
    return run


def summarize(runs):
    result = {}
    numeric = [k for k, v in runs[0].items() if isinstance(v, (int, float)) and k != "seed"]
    for scenario in SCENARIOS:
        selected = [x for x in runs if x["scenario"] == scenario]
        if not selected:
            continue
        q = float(student_t.ppf(0.975, len(selected) - 1)) if len(selected) > 1 else 0.0
        result[scenario] = {"runs": len(selected), "metrics": {}}
        for key in numeric:
            vals = np.array([x[key] for x in selected], dtype=float)
            sd = float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0
            result[scenario]["metrics"][key] = dict(mean=float(np.mean(vals)), sd=sd,
                                                    ci95_half=q * sd / math.sqrt(len(vals)),
                                                    minimum=float(np.min(vals)), maximum=float(np.max(vals)))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "outputs")
    parser.add_argument("--start-seed", type=int, default=1000)
    parser.add_argument("--seeds", type=int, default=50)
    parser.add_argument("--sample-seed", type=int, default=1000)
    parser.add_argument("--scenario", choices=["all", *SCENARIOS], default="all")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    scenarios = list(SCENARIOS) if args.scenario == "all" else [args.scenario]
    runs = []
    for scenario in scenarios:
        for seed in range(args.start_seed, args.start_seed + args.seeds):
            dest = args.out / "samples" / f"{scenario}_seed{seed}" if seed == args.sample_seed else None
            runs.append(generate(seed, scenario, dest))
        print(f"Completed {scenario}: {args.seeds} seeds", flush=True)
    with (args.out / "raw_summary.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(runs[0]))
        writer.writeheader(); writer.writerows(runs)
    summary = summarize(runs)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    # Exact independent repeat of one seed; no RNG state is carried between runs.
    first = runs[0]
    assert generate(first["seed"], first["scenario"]) == first
    sample_records = {}
    for path in sorted((args.out / "samples").rglob("*.csv.gz")):
        with gzip.open(path, "rt", newline="") as f:
            count = sum(1 for _ in csv.DictReader(f))
        sample_records[str(path.relative_to(args.out))] = count
    manifest = dict(origin="STOCHASTIC_WORKLOAD_GENERATOR", generator_version="1.1",
                    parameters=PARAMETERS, scenarios={s: dict(SCENARIOS[s], expected_tasks_per_s=SCENARIOS[s]["agents"]*0.01,
                                                              expected_capsules_per_s=SCENARIOS[s]["agents"]*0.01*5.6)
                                                       for s in scenarios}, templates=TEMPLATES,
                    seeds=list(range(args.start_seed, args.start_seed + args.seeds)),
                    sample_seed=args.sample_seed, workload_generator_runs=len(runs),
                    total_measurement_tasks=sum(x["tasks"] for x in runs),
                    total_measurement_messages=sum(x["messages"] for x in runs),
                    sample_records=sample_records,
                    statistics="Two-sided 95% Student's t intervals quantify uncertainty in mean metrics across seeds under the specified workload model.",
                    validation="The generator checks parent links, event times and replay targets, then repeats the first run and compares its summary.",
                    generator_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    environment=dict(python=sys.version.split()[0], numpy=np.__version__, scipy=scipy.__version__, platform=platform.platform()),
                    execution_wall_seconds=time.perf_counter() - started,
                    exclusions=[
                        "LLM inference and tokenization",
                        "Cryptographic proof generation, signing and verification",
                        "BFT execution and queueing dynamics",
                        "SLA, detection, throughput, availability and hardware benchmarking",
                        "Reconstruction of observed MAS traffic",
                        "Calibration against performance metrics reported in the manuscript",
                    ])
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({k: manifest[k] for k in ["workload_generator_runs", "total_measurement_tasks", "total_measurement_messages", "execution_wall_seconds"]}), flush=True)


if __name__ == "__main__":
    main()
