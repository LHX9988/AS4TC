# AS4TC | Anonymous review supplement

The package supports three checks. Regenerate the synthetic MAS workload table, inspect a reference implementation of retrieval and prompt assembly, and inspect the reported performance data.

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

The comparison covers the raw summary, aggregate statistics and 21 sample files. It excludes runtime-dependent metadata. The measurement cohort contains 659,385 tasks and 3,684,994 messages. Rates use the 600-second arrival window. Generated traffic and fault schedules precede ledger execution. They cannot establish committed throughput, attack detection, latency, SLA compliance or availability. See trace_suite/README.md for arrival, dependency, fault and warm-up rules.

## 2. Inspect the reference protocol

| File | Contents |
| --- | --- |
| profile/reference.json | Reference HIL, inference, proposal, retrieval, objective and timing settings, reported figure sweeps and sensitivity settings. The short ablation profile is separate. |
| profile/seeds.csv | Explicit split of 30 construction, 10 validation and 50 evaluation seeds. The trace generator uses the evaluation split. |
| profile/baselines.csv | Mapping of six comparison methods and six placement variants to the MAS workload. |
| proposal/system.txt and proposal/schema.json | Reconstructed reference system instruction and JSON output format for proposals. |
| proposal/retrieval.py | Descriptor, deterministic ordering, capacity limit, exact cosine search, digest tie-breaking, prompt serialization and a toy self-test. |

To construct a corpus for a compatible profile, run the deterministic repair controller with construction seeds 0 through 29. Retain each completed observation, activated placement, load and communication outcomes, guard verdict and adjudicated security events. Exclude simulator-only identity labels. The upstream implementation must authenticate each episode and validate its ledger inclusion. Supply only verified records to freeze(), using a distinct profile identifier for each workload, encoder, privacy, resource and security configuration. Keep the resulting tuple unchanged during validation and evaluation. Each evaluation run starts with this same snapshot.

The reference descriptor consumes graph degrees, shard utilization, released 384-dimensional vectors, the cross-shard fraction and the validator count. The reference prompt accepts a token-budgeted observation and at most four sanitized records. Tokenization, privacy processing, model inference, cryptographic checks, feasibility enforcement, validator sampling and deterministic repair remain external. The schema constrains syntax. The guard must still check unique agent identifiers, the number of committee sizes, assignment ranges and all placement constraints. The toy self-test uses synthetic vectors only.

## 3. Inspect the reported data

The file figures/plotted_points.csv contains the means and 95% confidence interval half-widths for all 480 data points in Figures 3 and 4. The underlying individual HIL observations are unavailable here.

## Scope

The synthetic trace suite is a supplementary workload specification. The reference prompt, code and configuration files describe the published design and are separate from original run-time snapshots. The package omits the full HIL controller, executable baseline implementations and training configurations, proof backend, original prompt and frozen index, model weights, and raw performance logs. Reproducing the full experiments requires those additional artifacts. SHA256SUMS lists checksums of the distributed files.
