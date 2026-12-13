# MAS workload traces and fault schedules

The default run of `generator.py` produces 150 workload traces from three scenarios and 50 seeds per scenario. It samples task arrivals from a piecewise-constant Poisson process, assigns a workflow to each task and schedules message releases and faults. The suite retains a summary for every run and full event records for seed 1000 in each scenario. These records describe workload inputs before model inference, cryptographic processing and ledger execution. The generator uses the distributions specified below, without fitting them to the performance metrics in the manuscript.

## Contents and reproduction

- `generator.py`: complete deterministic generator, using Python, NumPy and SciPy.
- `outputs/raw_summary.csv` contains one row per scenario and seed, for a total of 150 runs.
- `outputs/summary.json`: run-level means, sample standard deviations, and two-sided Student-t 95% confidence intervals across 50 seeds per scenario.
- `outputs/manifest.json` records the generator parameters, seeds, software versions, source digest and elapsed time. In version 1.1, `workload_generator_runs` counts scenario–seed pairs. The origin `STOCHASTIC_WORKLOAD_GENERATOR` identifies simulated workload inputs. The generator does not read captured MAS traffic or run an LLM.
- `outputs/samples/*_seed1000/` contains the warm-up and measurement records for seed 1000 in each scenario. Run the generator with another seed to export its event records.

From the directory containing this README, run all 150 settings. This refreshes the included outputs. Use a working copy to preserve the bundled files.

```bash
python generator.py
python ../validation/validate_traces.py
```

The validator checks the 150 run summaries, 165 mean–interval pairs, the full records for seed 1000 in all three scenarios and the generator digest. It can run directly on the distributed files.

To export the complete event records for a different seed, run the following command in this directory.

```bash
python generator.py --start-seed 1007 --seeds 1 --sample-seed 1007 --out outputs_seed1007
```

The `--sample-seed` option selects the seed for which the generator saves detailed event records. With a fixed scenario and seed range, this option leaves the workload statistics unchanged. The manifest lists the software versions, and `requirements.txt` specifies the dependencies.

## Population, time, and arrivals

The scenarios are `(1000 agents, 512 declared tokens/capsule, 10% compromised service agents)`, `(600, 4096, 10%)`, and `(600, 512, 25%)`. Each uses 120 validator identities, initially divided into six groups of 20; 12 validator identities are independently compromised. Six semantic communities are separate from ledger shards. No service-agent placement or cross-shard fraction is prescribed.

Each run spans 660 nominal seconds. The first 60 seconds are warm-up. Reported task and message statistics use tasks released in `[60,660)` and all their descendant messages, including any nominal tail after 660 seconds. The retained traces include warm-up tasks and messages so that a replay attempt can refer to a preceding event. Validator fault counts use opportunities in `[60,660)`.

Task arrivals follow a piecewise-constant Poisson process. The baseline rate is `0.01 * n` tasks/s. In each 60-second period the first 10 seconds use twice that rate, and the remaining 50 seconds use 0.8 times that rate; the time-averaged multiplier is one. Counts in each segment are Poisson and positions within the segment are uniform, then sorted. Expected measurement-window task counts are 6000/3600/3600. The expected exchange counts per task are 5.6, giving 56.0/33.6/33.6 nominal offered messages/s. These rates describe the offered workload before ledger execution.

## Workflows, communities, and nominal times

Three operation DAGs are selected independently per task with probabilities 0.4/0.4/0.2:

| Template | Operations | Exchanges | Maximum dependency depth (edges) |
|---|---:|---:|---:|
| Chain | 4 | 3 | 3 |
| Fork/join | 6 | 6 | 4 |
| Multi-stage | 8 | 10 | 4 |

Exact roles and directed edges are in `TEMPLATES` and in the manifest. Roles are planner, retriever, executor, reviewer and aggregator. Agent `i` has role `i % 5` and semantic community `(i // 5) % 6`. A task chooses a base community uniformly. For each operation, its assigned agent has the matching role; it is selected from the base community with probability 0.85, or uniformly from the other five communities otherwise. Each agent retains its role and community throughout the run.

Each task receives a text, code or embedding label with probability 0.6, 0.3 or 0.1, respectively, independently of its topology. All messages in the task inherit its label. Message-level proportions depend on the number of exchanges per task. The field `declared_token_count` records a fixed budget of 512 or 4096 tokens per capsule. The generator does not tokenize payloads.

Each operation starts once all predecessors finish and takes `0.02 + LogNormal(log(0.10), 0.35)` seconds on the nominal timeline. These durations define event order only. During replay, an operation must also wait for its parent messages and the required resource and ledger events.

Each message lists the incoming messages of its producing operation as parents. Messages from root operations have no parents. Each row of `interaction_edges.csv.gz` aggregates offered traffic for an agent pair over `[window_start_s, window_start_s + 1)`. A snapshot becomes available when its window closes. If processing delays change event times, rebuild the snapshot from events observed by the end of that window. The files omit semantic embeddings and model payloads.

## Fault overlay and labels

Service-agent and validator identities, service fault selection and validator fault selection have separate random streams. Identity sets are fixed within each run. In the two 600-agent cases, using the same seed preserves the workload realization while changing token budgets and the malicious-service fraction. Selected service identities are permutation prefixes, making the 10% service set a subset of the 25% set in these paired cases.

For each outgoing message from a compromised service agent, the generator schedules an attempt with probability 0.2. It samples replay, payload modification or parent manipulation with equal probability. Replay targets the most recent message from the same producer with a strictly earlier release time. Parent manipulation specifies replacing the first parent with a nonexistent identifier. If the required earlier message or parent is missing, the generator records a skipped attempt and keeps the original fault type. A payload fault specifies a change to byte zero after commitment. The overlay stores the instruction only. The summary counts total, applicable and skipped attempts separately.

Each validator has one voting opportunity per second. At each opportunity, a compromised validator schedules a fault with probability 0.2. The three equally likely faults are vote omission, equivocation and a 400-ms delay, twice the initial 200-ms timeout. The overlay specifies events for BFT replay. The global 10% compromise rate does not guarantee a fault bound for each committee. When membership changes, map the validator and voting opportunity to the active committee at replay time.

The suite stores fault schedules separately from workload records. Reserve `adversary_ground_truth.json` for evaluation and exclude it from proposal inputs. The schedules record fault attempts and applicability. Measuring detection requires a separate system run.

## Event record schemas

- `tasks.csv.gz` records the source of each task in `record_origin`, together with the task and seed identifiers, release time, measurement cohort, workflow template, content label, base community, counts and operation-to-agent mapping.
- `messages.csv.gz` records the source of each message in `record_origin`, together with the event and task identifiers, source and destination agents, operation indices, nominal release time, parent identifiers, declared token budget and measurement cohort.
- `interaction_edges.csv.gz`: window start, source/destination agents, offered message count and offered declared-token sum.
- `service_fault_overlay.csv.gz`: triggering event, source, nominal time, attempt type, applicability, skip reason, replay/parent target and alteration specification.
- `validator_fault_overlay.csv.gz`: identity, initial shard, nominal round/time, attack type and additional delay.

Array-valued CSV cells use JSON. Gzip headers use a fixed zero timestamp so that repeated exports produce identical compressed files in the same environment.

## Validation and statistical scope

The generator checks event ID uniqueness, parent–child consistency and event ordering. Each replay target must precede its trigger. The generator reruns the first scenario–seed pair and compares the two summaries. The manifest lists the number of rows in each exported CSV file.

The 95% confidence intervals quantify uncertainty in mean workload metrics across seeds under the specified model. They do not measure how closely the workload matches a deployed MAS. Performance comparisons require separate runs of the system and baselines with task prompts, reference outputs, SLA deadlines, payloads and proofs.
