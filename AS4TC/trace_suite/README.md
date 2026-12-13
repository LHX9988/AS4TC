# Synthetic MAS workload and fault records

**All records in this package are newly generated synthetic metadata.** They are not recovered real-MAS logs, outputs of Qwen or another LLM, hardware measurements, or cryptographic execution records. No generation parameter was fitted to the manuscript's SLA, detection, throughput, latency, or availability numbers. The package adds a reproducible workload specification; it does not validate the paper's pre-existing performance results.

## Contents and reproduction

- `generator.py`: complete deterministic generator, using Python, NumPy and SciPy.
- `outputs/raw_summary.csv`: one row per executed scenario/seed, 150 rows in the default run.
- `outputs/summary.json`: run-level means, sample standard deviations, and two-sided Student-t 95% confidence intervals across 50 seeds per scenario.
- `outputs/manifest.json`: all parameters, seeds, software versions, source digest, executed record counts and timing.
- `outputs/samples/*_seed1000/`: full warm-up and measurement-cohort records for one seed in each of the three scenarios. Other seeds are reproducible with the same code.

From the directory containing this README, run all 150 settings. This refreshes the included outputs. Use a working copy to preserve the bundled files.

```bash
python generator.py
python ../validation/validate_traces.py
```

The validator can also be run independently against the bundled outputs. It checks the full 150-row summary, 165 mean and interval pairs, the three seed-1000 sample directories, and the generator digest.

Write a full sample for any one seed in a separate directory.

```bash
python generator.py --start-seed 1007 --seeds 1 --sample-seed 1007 --out outputs_seed1007
```

Changing the sample seed only controls which full records are saved, not the generated statistics. The executable environment used for the supplied outputs is recorded in the manifest. Required packages are listed in `requirements.txt`.

## Population, time, and arrivals

The scenarios are `(1000 agents, 512 declared tokens/capsule, 10% compromised service agents)`, `(600, 4096, 10%)`, and `(600, 512, 25%)`. Each uses 120 validator identities, initially divided into six groups of 20; 12 validator identities are independently compromised. Six semantic communities are separate from ledger shards. No service-agent placement or cross-shard fraction is prescribed.

Each run spans 660 nominal seconds. The first 60 seconds are warm-up. Reported task and message statistics use tasks released in `[60,660)` and all their descendant messages, including any nominal tail after 660 seconds. The sample files include warm-up tasks and messages as well, so a replay attack can reference a genuine earlier event. Validator fault counts use opportunities in `[60,660)`.

Task arrivals follow a piecewise-constant Poisson process. The baseline rate is `0.01 * n` tasks/s. In each 60-second period the first 10 seconds use twice that rate, and the remaining 50 seconds use 0.8 times that rate; the time-averaged multiplier is one. Counts in each segment are Poisson and positions within the segment are uniform, then sorted. Expected measurement-window task counts are 6000/3600/3600. The expected exchange counts per task are 5.6, giving 56.0/33.6/33.6 nominal offered messages/s. These are input rates for this new workload profile, not reconstructions of the manuscript's 4791-capsule/s experiment.

## Workflows, communities, and nominal times

Three operation DAGs are selected independently per task with probabilities 0.4/0.4/0.2:

| Template | Operations | Exchanges | Maximum dependency depth (edges) |
|---|---:|---:|---:|
| Chain | 4 | 3 | 3 |
| Fork/join | 6 | 6 | 4 |
| Multi-stage | 8 | 10 | 4 |

Exact roles and directed edges are in `TEMPLATES` and in the manifest. Roles are planner, retriever, executor, reviewer and aggregator. Agent `i` has role `i % 5` and semantic community `(i // 5) % 6`. A task chooses a base community uniformly. For each operation, its assigned agent has the matching role; it is selected from the base community with probability 0.85, or uniformly from the other five communities otherwise. This is static community structure; no unimplemented workflow drift is claimed.

The task's text/code/embedding label is drawn with probabilities 0.6/0.3/0.1 independently of its topology; all its exchanges inherit that label. The realized message-level fractions are measured rather than forced to equal the target percentages. Token counts are fixed **declared budget fields** of 512 or 4096, not tokenizer measurements or generated token arrays.

Each operation receives nominal duration `0.02 + LogNormal(log(0.10), 0.35)` seconds and finishes after all predecessor operations. These durations only produce a causal nominal event ordering. They are not calibrated model-inference times or end-to-end latency measurements. A real replay system must also wait for actual parent delivery and its own resource/ledger events.

An exchange carries as parents all incoming exchanges consumed by its producer operation. Root-produced messages have no parents. The one-second `interaction_edges.csv.gz` snapshots aggregate messages whose nominal release falls inside `[window_start_s, window_start_s + 1)` and become available only at the end of that window. They describe nominal offered traffic, not successfully committed traffic. A replay with actual processing delays must rebuild observations from the events that have really occurred; it must not expose these complete snapshots at their window starts. Semantic embeddings and model payloads are not fabricated.

## Fault overlay and labels

Service-agent and validator identities, service fault selection and validator fault selection have separate random streams. Identity sets are fixed within each run. In the two 600-agent cases, using the same seed preserves the workload realization while changing token budgets and the malicious-service fraction. Selected service identities are permutation prefixes, making the 10% service set a subset of the 25% set in these paired cases.

At each outgoing message from a compromised service identity, an attack attempt is selected with probability 0.2. Replay, payload modification and parent manipulation are selected with equal probability. Replay targets the latest **strictly earlier** message from that producer. It is marked skipped when no such message exists. Parent manipulation replaces a first parent with a nonexistent identifier and is skipped for parentless source operations. Attack types are never resampled to conceal skipped attempts. Payload modification specifies changing payload byte zero after commitment; no actual payload, signature, proof or hash is synthesized. Attempt counts, applicable counts and skipped counts are separate.

Every validator has one nominal voting opportunity per second. A compromised validator attacks with probability 0.2 and selects vote omission, equivocation or a 400-ms delay with equal probability. The 400-ms value is twice the reference initial 200-ms timeout. These are injected event specifications, not an executed BFT round. The initial committee distribution of bad validators is recorded; the global 10% fraction is not treated as proof of a committee fault bound. If a replay changes membership, the harness must map the targeted identity and opportunity to the actual committee event rather than forcing the initial shard into the protocol.

Valid workload records and fault specifications are separate. The file `adversary_ground_truth.json` is evaluation-only and must never enter proposal-generation observations. Applying a fault does not establish that it is detected. There are no detection or security-outcome measurements in this package.

## Sample schemas

- `tasks.csv.gz`: synthetic-origin marker, task and seed identifiers, release time, measurement-cohort flag, DAG template, content label, base community, counts and operation-to-agent mapping.
- `messages.csv.gz`: synthetic-origin marker, event/task identifiers, producer/consumer agents and operation indices, nominal release time, logical parent-event identifiers, declared token count and cohort flag.
- `interaction_edges.csv.gz`: window start, source/destination agents, offered message count and offered declared-token sum.
- `service_fault_overlay.csv.gz`: triggering event, source, nominal time, attempt type, applicability, skip reason, replay/parent target and alteration specification.
- `validator_fault_overlay.csv.gz`: identity, initial shard, nominal round/time, attack type and additional delay.

Array-valued CSV cells use JSON. Gzip headers use a fixed zero timestamp for deterministic compressed samples.

## Validation and statistical scope

The generator asserts unique event IDs, same-task parents, parent destination matching child producer, and strictly increasing nominal time along each dependency. Every replay target precedes its trigger. One scenario/seed is regenerated independently and its entire summary compared exactly. The manifest records emitted sample row counts.

Intervals describe Monte Carlo variation of this stipulated generator across independent seeds. They are not confidence bounds on real-MAS representativeness, true hardware costs, missing source logs, or prior published performance. This is an interaction/fault-metadata dataset, not a complete text-driven MAS benchmark: external task inputs/prompts, reference outputs, SLA deadlines, generated payloads and proofs are not supplied. A separate execution of the proposed system and baselines, with these missing task inputs and runtime components specified, is needed for any performance comparison.
