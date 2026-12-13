#!/usr/bin/env python3
"""Independent integrity audit of the newly generated synthetic trace artifacts."""
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import t

ROOT = Path(__file__).resolve().parents[1] / 'trace_suite'
OUT = ROOT / 'outputs'
ROLES = ['planner', 'retriever', 'executor', 'reviewer', 'aggregator']

def read_gz(path):
    with gzip.open(path, 'rt', newline='') as f:
        return list(csv.DictReader(f))

def audit_sample(directory):
    summary = json.loads((directory / 'run_summary.json').read_text())
    truth = json.loads((directory / 'adversary_ground_truth.json').read_text())
    n = summary['agents']
    tasks = read_gz(directory / 'tasks.csv.gz')
    messages = read_gz(directory / 'messages.csv.gz')
    attacks = read_gz(directory / 'service_fault_overlay.csv.gz')
    validators = read_gz(directory / 'validator_fault_overlay.csv.gz')
    edges = read_gz(directory / 'interaction_edges.csv.gz')
    taskmap = {x['task_id']: x for x in tasks}
    messagemap = {x['event_id']: x for x in messages}
    assert len(taskmap) == len(tasks)
    assert len(messagemap) == len(messages)
    bad = set(truth['malicious_service_agents'])
    badv = set(truth['malicious_validators'])
    assert len(bad) == summary['malicious_service_agents']
    assert len(badv) == 12
    assert all(0 <= a < n for a in bad)
    assert all(0 <= u < 120 for u in badv)
    measured_tasks = set()
    per_task_messages = defaultdict(list)
    measured_messages = []
    expected_edges = defaultdict(lambda: [0, 0])
    for x in tasks:
        assert x['record_origin'] == 'synthetic_metadata_no_llm_output'
        release = float(x['release_s'])
        assert 0 <= release < 660
        assert (x['measurement_cohort'] == 'True') == (60 <= release < 660)
        participants, roles = json.loads(x['participant_agent_ids']), json.loads(x['operation_roles'])
        assert len(participants) == int(x['operation_count']) == len(roles)
        assert all(0 <= a < n and ROLES[a % 5] == r for a, r in zip(participants, roles))
        if release >= 60:
            measured_tasks.add(x['task_id'])
    for x in messages:
        assert x['record_origin'] == 'synthetic_nominal_schedule_no_llm_output'
        task = taskmap[x['task_id']]
        participants = json.loads(task['participant_agent_ids'])
        source, dest = int(x['source_agent']), int(x['destination_agent'])
        sop, dop = int(x['source_operation']), int(x['destination_operation'])
        assert 0 <= sop < dop < len(participants)
        assert source == participants[sop] and dest == participants[dop]
        assert source != dest
        release = float(x['nominal_release_s'])
        assert release > float(task['release_s'])
        assert int(x['declared_token_count']) == summary['mean_declared_tokens_per_capsule']
        assert x['measurement_cohort'] == task['measurement_cohort']
        assert x['content_label'] == task['content_label']
        parent_ids = json.loads(x['parent_event_ids'])
        assert len(set(parent_ids)) == len(parent_ids)
        for parent in parent_ids:
            p = messagemap[parent]
            assert p['task_id'] == x['task_id']
            assert int(p['destination_operation']) == sop
            assert int(p['destination_agent']) == source
            assert float(p['nominal_release_s']) < release
        per_task_messages[x['task_id']].append(x)
        if x['task_id'] in measured_tasks:
            measured_messages.append(x)
        if release < 660:
            key = (int(math.floor(release)), source, dest)
            expected_edges[key][0] += 1
            expected_edges[key][1] += int(x['declared_token_count'])
        assert not any(k in x for k in ('malicious', 'malicious_service_agents', 'attack_type'))
    for task_id, task_messages in per_task_messages.items():
        assert len(task_messages) == int(taskmap[task_id]['exchange_count'])
        incoming = defaultdict(set)
        for m in task_messages:
            incoming[int(m['destination_operation'])].add(m['event_id'])
        for m in task_messages:
            assert set(json.loads(m['parent_event_ids'])) == incoming[int(m['source_operation'])]
    observed_edges = {}
    for e in edges:
        key = (int(e['window_start_s']), int(e['source_agent']), int(e['destination_agent']))
        assert key not in observed_edges
        observed_edges[key] = [int(e['offered_message_count']), int(e['offered_declared_tokens'])]
    assert observed_edges == dict(expected_edges)
    measured_attacks = []
    for a in attacks:
        m = messagemap[a['trigger_event_id']]
        assert int(a['source_agent']) in bad
        assert int(a['source_agent']) == int(m['source_agent'])
        assert a['task_id'] == m['task_id']
        assert a['measurement_cohort'] == m['measurement_cohort']
        assert float(a['nominal_trigger_s']) == float(m['nominal_release_s'])
        if a['applicable'] == 'True':
            assert not a['skipped_reason']
            if a['attack_type'] == 'replay':
                old = messagemap[a['target_event_id']]
                assert old['source_agent'] == m['source_agent']
                assert float(old['nominal_release_s']) < float(m['nominal_release_s'])
            elif a['attack_type'] == 'parent_manipulation':
                assert a['target_event_id'] in json.loads(m['parent_event_ids'])
            else:
                assert a['attack_type'] == 'payload_modification'
        else:
            assert a['skipped_reason']
            assert a['attack_type'] in ('replay', 'parent_manipulation')
        if a['measurement_cohort'] == 'True':
            measured_attacks.append(a)
    measured_validator = []
    seen_votes = set()
    for a in validators:
        v, r = int(a['validator_id']), int(a['nominal_round'])
        assert v in badv and 0 <= r < 660
        assert int(a['initial_shard']) == v // 20
        assert float(a['nominal_time_s']) == r
        assert (v, r) not in seen_votes
        seen_votes.add((v, r))
        assert (a['measurement_window'] == 'True') == (60 <= r < 660)
        assert int(a['additional_delay_ms']) == (400 if a['attack_type'] == 'delayed_vote' else 0)
        if r >= 60:
            measured_validator.append(a)
    assert len(measured_tasks) == summary['tasks']
    assert len(measured_messages) == summary['messages']
    assert len(measured_attacks) == summary['service_attack_attempts']
    assert sum(a['applicable'] == 'True' for a in measured_attacks) == summary['service_applicable_attacks']
    assert sum(a['applicable'] == 'False' for a in measured_attacks) == summary['service_skipped_attacks']
    assert len(measured_validator) == summary['validator_attack_attempts']
    return {'directory': directory.name, 'tasks_including_warmup': len(tasks),
            'messages_including_warmup': len(messages), 'measurement_tasks': len(measured_tasks),
            'measurement_messages': len(measured_messages), 'valid': True}

def main():
    if not __debug__:
        raise RuntimeError("Run Python without -O to retain validation checks.")
    for filename in ('manifest.json', 'raw_summary.csv', 'summary.json'):
        assert (OUT / filename).is_file(), f"Missing {filename}"
    assert {p.name for p in (OUT / 'samples').iterdir() if p.is_dir()} == {
        'large_seed1000', 'long_seed1000', 'adversarial_seed1000'}
    report = {'origin': 'independent audit of synthetic artifacts', 'samples': [], 'all_run_statistics': None}
    for directory in sorted((OUT / 'samples').iterdir()):
        if (directory / 'run_summary.json').exists():
            report['samples'].append(audit_sample(directory))
    assert len(report['samples']) == 3
    if (OUT / 'raw_summary.csv').exists() and (OUT / 'summary.json').exists():
        with (OUT / 'raw_summary.csv').open(newline='') as f:
            rows = list(csv.DictReader(f))
        summaries = json.loads((OUT / 'summary.json').read_text())
        assert len(rows) == 150
        assert len({(r['scenario'], r['seed']) for r in rows}) == 150
        metrics_checked = 0
        for scenario, data in summaries.items():
            group = [r for r in rows if r['scenario'] == scenario]
            assert len(group) == 50
            assert sorted(int(r['seed']) for r in group) == list(range(1000, 1050))
            for key, values in data['metrics'].items():
                arr = np.array([float(r[key]) for r in group])
                mean = np.mean(arr)
                half = t.ppf(0.975, 49) * np.std(arr, ddof=1) / np.sqrt(50)
                assert math.isclose(mean, values['mean'], rel_tol=1e-12, abs_tol=1e-12)
                assert math.isclose(half, values['ci95_half'], rel_tol=1e-12, abs_tol=1e-12)
                metrics_checked += 1
        paired = {(r['scenario'], r['seed']): r for r in rows}
        for seed in map(str, range(1000, 1050)):
            a, b = paired['long', seed], paired['adversarial', seed]
            for metric in ('tasks', 'messages', 'unique_directed_A2A_edges', 'mean_interarrival_ms',
                           'mean_dependency_depth_edges', 'task_content_text', 'task_content_code',
                           'task_content_embedding', 'validator_attack_attempts'):
                assert a[metric] == b[metric]
        report['all_run_statistics'] = {'rows': len(rows), 'seed_count_per_group': 50,
                                         'means_and_CIs_checked': metrics_checked, 'valid': True}
    if (OUT / 'manifest.json').exists():
        manifest = json.loads((OUT / 'manifest.json').read_text())
        assert hashlib.sha256((ROOT / 'generator.py').read_bytes()).hexdigest() == manifest['generator_sha256']
        report['source_hash_matches_manifest'] = True
    output = Path(__file__).with_name('validation_report.json')
    output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))

if __name__ == '__main__':
    main()
