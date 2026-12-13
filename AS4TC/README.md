# AS4TC | Review supplement

Use this supplement to reproduce the synthetic MAS workload statistics and inspect how AS4TC retrieves records and assembles prompts for shard placement.

## 1. Check the trace statistics

Use Python 3.12 from the unpacked folder containing this file. The pinned dependencies match the supplied trace outputs. In a fresh virtual environment, run

```bash
python -m pip install -r trace_suite/requirements.txt
python check_table.py
python validation/validate_traces.py
python proposal/retrieval.py
```

The table checker recomputes seven statistical rows from 50 independent seed summaries in each of three scenarios, including two-sided Student t intervals. The detailed validator checks 165 mean and interval pairs, the generator digest, and the complete sample records for seed 1000 in each scenario. It refreshes the local validation report.

To regenerate all 150 runs in a separate folder and compare the output with the supplied copy, run

```bash
python trace_suite/generator.py --out regenerated
python check_table.py regenerated
```

The comparison covers `raw_summary.csv`, `summary.json` and 21 sample files. It excludes run-specific metadata. The 600-second measurement windows cover 659,385 tasks and 3,684,994 messages across all runs. Message rates describe offered traffic before ledger execution. See [the workload specification](trace_suite/README.md) for the arrival process, dependencies, fault schedules and warm-up period.

## 2. Inspect the reference protocol

| File | Contents |
| --- | --- |
| profile/reference.json | Reference settings for hardware-in-the-loop (HIL) experiments, inference, retrieval, proposal generation and placement, including parameter sweeps and a separate ablation profile. |
| profile/seeds.csv | Explicit split of 30 construction, 10 validation and 50 evaluation seeds. The trace generator uses the evaluation split. |
| profile/baselines.csv | Mapping of six comparison methods and six placement variants to the MAS workload. |
| proposal/system.txt and proposal/schema.json | Reconstructed reference system instruction and JSON output format for proposals. |
| proposal/retrieval.py | Descriptor construction, corpus ordering and size limits, exact cosine search with digest tie-breaking, prompt assembly and a self-test with synthetic inputs. |

To construct a corpus for a compatible profile, run the deterministic repair controller with construction seeds 0 through 29. Retain each completed observation, activated placement, load and communication outcomes, guard verdict and adjudicated security events. Exclude simulator-only identity labels. The upstream implementation must authenticate each episode and validate its ledger inclusion. Supply only verified records to freeze(), using a distinct profile identifier for each workload, encoder, privacy, resource and security configuration. Keep the resulting tuple unchanged during validation and evaluation. Each evaluation run starts with this same snapshot.

The descriptor combines graph degrees, shard utilization, released 384-dimensional vectors, the cross-shard fraction and the ratio of shard count to validator count. Each prompt includes an observation within the token budget and up to four sanitized records. The schema defines the response format. An external guard checks agent uniqueness, committee counts, assignment ranges and placement constraints. The caller handles tokenization, privacy processing, inference, cryptographic checks, validator sampling and deterministic repair.

## Scope

The trace suite specifies synthetic workloads. The code, prompt and settings describe the method in the manuscript and are separate from the original run records. Reproducing the HIL experiments also requires the controller, baseline implementations and training configurations, proof backend, original prompt and frozen index, model weights and raw performance logs. These materials are outside the scope of this release. `SHA256SUMS` covers the distributed files except the checksum list itself.
