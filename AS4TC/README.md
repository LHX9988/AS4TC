# AS4TC | Review supplement

This supplement provides workload statistics from 150 runs of the AS4TC workload generator across three scenarios. It also includes the reference implementation for retrieving records and assembling shard placement prompts.

## 1. Check the trace statistics

Use Python 3.12 from the unpacked folder containing this file. The pinned dependencies match the supplied trace outputs. In a fresh virtual environment, run

```bash
python -m pip install -r trace_suite/requirements.txt
python check_table.py
python validation/validate_traces.py
python proposal/retrieval.py
```

`check_table.py` recomputes seven workload metrics and their two-sided 95% confidence intervals across 50 seeds per scenario. `validation/validate_traces.py` checks 165 mean–interval pairs, the generator digest and the complete traces retained for seed 1000 in each scenario. It then updates the validation report.

To regenerate all 150 runs in a separate folder and compare the output with the supplied copy, run

```bash
python trace_suite/generator.py --out regenerated
python check_table.py regenerated
```

The comparison covers `raw_summary.csv`, `summary.json` and the 21 files retained for seed 1000 across all three scenarios. It excludes run-specific metadata. The 600-second measurement windows cover 659,385 tasks and 3,684,994 messages across all runs. Message rates describe offered traffic before ledger execution. See [the workload specification](trace_suite/README.md) for the arrival process, dependencies, fault schedules and warm-up period.

## 2. Inspect the reference protocol

| File | Contents |
| --- | --- |
| profile/reference.json | Reference settings for hardware-in-the-loop (HIL) experiments, inference, retrieval, proposal generation and placement, including parameter sweeps and a separate ablation profile. |
| profile/seeds.csv | Explicit split of 30 construction, 10 validation and 50 evaluation seeds. The trace generator uses the evaluation split. |
| profile/baselines.csv | Mapping of six comparison methods and six placement variants to the MAS workload. |
| proposal/system.txt and proposal/schema.json | Reconstructed reference system instruction and JSON output format for proposals. |
| proposal/retrieval.py | Descriptor construction, corpus ordering and size limits, exact cosine search with digest tie-breaking, prompt assembly and a self-test. The self-test constructs its inputs in memory and does not contribute to the workload statistics. |

To construct a corpus for a compatible profile, run the deterministic repair controller with construction seeds 0 through 29. Retain each completed observation, activated placement, load and communication outcomes, guard verdict and adjudicated security events. Exclude simulator-only identity labels. The upstream implementation must authenticate each episode and validate its ledger inclusion. Supply only verified records to freeze(), using a distinct profile identifier for each workload, encoder, privacy, resource and security configuration. Keep the resulting tuple unchanged during validation and evaluation. Each evaluation run starts with this same snapshot.

The descriptor combines graph degrees, shard utilization, released 384-dimensional vectors, the cross-shard fraction and the ratio of shard count to validator count. Each prompt includes an observation within the token budget and up to four sanitized records. The schema defines the response format. An external guard checks agent uniqueness, committee counts, assignment ranges and placement constraints. The caller handles tokenization, privacy processing, inference, cryptographic checks, validator sampling and deterministic repair.

## Scope

The workload generator samples task arrivals, workflow graphs and fault events using the documented random seeds. The resulting traces describe the traffic offered to the system before inference and ledger execution. The hardware-in-the-loop (HIL) performance logs are outside the scope of this release. The reference code, prompt and settings document the method in the manuscript. Full HIL reproduction also requires the controller, baseline implementations and training configurations, proof backend, original prompt and frozen index, model weights and raw performance logs. `SHA256SUMS` covers all distributed files except the checksum list itself.
