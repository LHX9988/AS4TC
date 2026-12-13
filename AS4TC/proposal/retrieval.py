"""Build descriptors, retrieve verified episodes and assemble placement prompts.

The caller authenticates records and applies privacy controls before retrieval.
"""
from dataclasses import dataclass
import json
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
CFG = json.loads((HERE.parent / "profile" / "reference.json").read_text())
RET = CFG["retrieval"]


def normalized(x, dims=416):
    x = np.asarray(x, dtype=float)
    if x.shape != (dims,) or not np.isfinite(x).all():
        raise ValueError("Expected a finite vector of the specified width")
    return x / max(np.linalg.norm(x), RET["normalization_floor"])


def descriptor(indegree, outdegree, loads, released_z, cross, validators):
    """Degrees of n agents, K shard utilizations, n x 384 released features."""
    a, b, u, z = (np.asarray(x, dtype=float) for x in
                  (indegree, outdegree, loads, released_z))
    n = len(a)
    if (n < 2 or a.shape != (n,) or b.shape != (n,) or u.ndim != 1 or
            not (1 <= len(u) <= validators) or z.shape != (n, 384) or
            not (0 <= cross <= 1) or not np.isfinite(u).all()):
        raise ValueError("Invalid window inputs")
    def hist(values):
        if not np.all((values >= 0) & (values <= 1)):
            raise ValueError("Expected values in [0,1]")
        return np.histogram(values, bins=10, range=(0, 1))[0] / len(values)
    return normalized(np.r_[hist(a / (n-1)), hist(b / (n-1)),
                            hist(np.clip(u, 0, 1)), z.mean(axis=0),
                            cross, len(u)/validators])


@dataclass(frozen=True)
class Episode:
    seed: int
    epoch: int
    digest: str
    profile: str
    features: tuple
    public_record: str  # Serialized, sanitized placement and adjudicated outcomes


def freeze(verified_completed_records, profile):
    """Caller supplies completed repair-controller episodes after external checks.
    profile identifies workload, resource, security, encoder and privacy versions.
    """
    lo, hi = CFG["seeds"]["construction_inclusive"]
    records = [x for x in verified_completed_records
               if lo <= x.seed <= hi and x.profile == profile]
    if len({r.digest for r in records}) != len(records):
        raise ValueError("Expected one entry per record digest")
    records.sort(key=lambda x: (x.seed, x.epoch, x.digest))
    return tuple(records[-RET["corpus_capacity_per_profile"]:])


def retrieve(query, corpus, profile):
    """Rank eligible records by cosine similarity with digest tie-breaking."""
    lo, hi = CFG["seeds"]["construction_inclusive"]
    q = normalized(query)
    eligible = (x for x in corpus if x.profile == profile and lo <= x.seed <= hi)
    ranked = sorted(eligible, key=lambda x: (-float(q @ normalized(x.features)), x.digest))
    return tuple(ranked[:RET["top_k"]])


def prompt(constraints, observation, selected, active_placement):
    """Use after upstream authentication, redaction, ordering and token budgeting."""
    if len(selected) > RET["top_k"]:
        raise ValueError("Too many episodes")
    user = dict(output_schema=json.loads((HERE / "schema.json").read_text()),
                constraints=constraints, authenticated_observation=observation,
                retrieved_episodes=[json.loads(r.public_record) for r in selected],
                active_placement=active_placement)
    return [{"role": "system", "content": (HERE / "system.txt").read_text().strip()},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False, allow_nan=False,
                                                   separators=(",", ":"))}]


if __name__ == "__main__":
    # Test retrieval and prompt assembly with in-memory inputs.
    g = descriptor([1, 0], [0, 1], [1.4, 0.2], np.zeros((2, 384)), 0.3, 8)
    assert len(g) == 416 and np.isclose(np.linalg.norm(g), 1)
    assert np.all(normalized(np.zeros(416)) == 0)
    def make_test_episode(d, seed=1, p="A", t=0, f=g):
        return Episode(seed, t, d, p, tuple(f), json.dumps({"test_record_id": d}))
    pool = [make_test_episode(i) for i in "dcab"] + [
        make_test_episode("0", 30), make_test_episode("1", 1000), make_test_episode("2", p="B"),
        make_test_episode("3", f=np.zeros(416))]
    index = freeze(pool, "A")
    selected = retrieve(g, index, "A")
    assert [e.digest for e in selected] == list("abcd")
    assert len(index) == 5 and not retrieve(g, index, "B")
    cap = RET["corpus_capacity_per_profile"]
    index2 = freeze([make_test_episode(str(i), t=i) for i in range(cap+1)], "A")
    assert len(index2) == cap and index2[0].epoch == 1
    assert not retrieve(g, (), "A")
    test_prompt = prompt({"self_test": True}, {"test_case_id": 1}, selected, [1, 2])
    assert len(json.loads(test_prompt[1]["content"])["retrieved_episodes"]) == 4
    print("PASS: descriptor, seed split, profile matching, capacity, cosine ranking, ties and prompt.")

