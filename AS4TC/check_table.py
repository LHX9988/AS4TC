"""Recalculate the seven statistical rows of the supplemental MAS trace table."""
import csv
from pathlib import Path
import sys
import statistics as st
from scipy.stats import t

base = Path(__file__).resolve().parent
source = Path(sys.argv[1]) if len(sys.argv) > 1 else base / "trace_suite" / "outputs"
scenarios = ("large", "long", "adversarial")
columns = ["tasks", "messages", "mean_interarrival_ms", "burst_task_fraction_pct",
           "service_attack_attempts", "service_applicable_attacks", "validator_attack_attempts"]
with (source / "raw_summary.csv").open(newline="") as f:
    records = list(csv.DictReader(f))
keys = {(s,k) for s in scenarios for k in range(1000,1050)}
if len(records) != len(keys) or {(x["scenario"],int(x["seed"])) for x in records} != keys:
    raise ValueError("Expected the three scenarios with 50 distinct seeds each.")
groups = [[x for x in records if x["scenario"] == s] for s in scenarios]
print("{:32s} {:>19s} {:>19s} {:>19s}".format("Mean +/- 95% CI half-width",*scenarios))
for col in columns:
    cells = []
    for group in groups:
        vals = [float(x[col]) for x in group]
        half = t.ppf(0.975, len(vals)-1)*st.stdev(vals)/len(vals)**0.5
        cells.append(f"{st.mean(vals):,.1f} +/- {half:.1f}")
    print("{:32s} {:>19s} {:>19s} {:>19s}".format(col, *cells))
print("Total tasks and messages:", *(sum(int(x[c]) for x in records) for c in columns[:2]))
print("Mean offered messages/s:", *(f"{sum(int(x['messages']) for x in g)/len(g)/600:.2f}" for g in groups))
if len(sys.argv) > 1:
    snapshot = base / "trace_suite" / "outputs"
    files = ["raw_summary.csv", "summary.json"]
    files += [p.relative_to(snapshot) for p in sorted((snapshot/"samples").rglob("*")) if p.is_file()]
    for item in files:
        if (snapshot/item).read_bytes() != (source/item).read_bytes():
            raise ValueError(f"Different from supplied snapshot: {item}")
    print("PASS: regenerated summaries and exported trace files agree byte for byte.")

