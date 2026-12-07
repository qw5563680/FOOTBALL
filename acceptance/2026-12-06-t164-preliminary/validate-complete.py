"""Check generated T164 receipts independently without reading providers or training again."""

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

DATA_COMMIT = 'a5e8d8bdfb42581cba960bd9bf2fa9bf008533dd'
MODEL_NAMES = ('t148-v1', 't157-b', 't164-base', 't164-a', 't164-b')
MARKETS = {'had': 3, 'crs': 31, 'ttg': 8, 'hafu': 9}
ODDS = {'market', 'odds', 'price', 'prices', 'closing_odds', 'market_reference', 'sp', 'ev'}


def digest(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def contains_odds(document):
    if isinstance(document, dict):
        return any(key.lower() in ODDS or contains_odds(value) for key, value in document.items())
    if isinstance(document, list):
        return any(map(contains_odds, document))
    return False


def clock(value):
    return datetime.fromisoformat(value).astimezone(UTC)


def outcome(home, away):
    return 'h' if home > away else 'a' if home < away else 'd'


def realized(row, score_codes):
    actual = row['actual']
    home, away = actual['home_goals'], actual['away_goals']
    primary = outcome(home, away)
    score = f'{home}:{away}'
    remainder = {'h': '胜其他', 'd': '平其他', 'a': '负其他'}
    result = {'had': primary, 'crs': score if score in score_codes else remainder[primary],
              'ttg': str(home + away) if home + away < 7 else '7+'}
    half_home, half_away = actual['ht_home_goals'], actual['ht_away_goals']
    if all(type(value) is int and 0 <= value <= full
           for value, full in ((half_home, home), (half_away, away))):
        result['hafu'] = outcome(half_home, half_away) + primary
    return result


def compare_primary(pairs, summary):
    checked = 0
    for name, block in summary['blocks'].items():
        for market, comparators in block['comparisons'].items():
            for comparator, metric in comparators.items():
                group = pairs[name, market, comparator]
                assert metric['n'] == len(group), (name, market, comparator)
                if not group:
                    assert metric['difference'] is None
                    continue
                model = math.fsum(a for a, _ in group) / len(group)
                reference = math.fsum(b for _, b in group) / len(group)
                actual = math.fsum(a - b for a, b in group) / len(group)
                for recomputed, reported in (
                    (model, metric['left']['log_loss']), (reference, metric['right']['log_loss']),
                    (actual, metric['difference']),
                ):
                    assert math.isclose(recomputed, reported, rel_tol=0, abs_tol=1e-12)
                if name == 'fresh' and block['n'] < 300:
                    assert metric['interval'] is None
                checked += 1
    return checked


def verify(directory, code_commit):
    files = dict(line.split('  ', 1)[::-1] for line in (directory / 'SHA256SUMS').read_text().splitlines())
    assert set(files) == {item.name for item in directory.iterdir()} - {'SHA256SUMS'}
    assert all(digest(directory / name) == sha for name, sha in files.items())
    manifest = json.loads((directory / 'manifest.json').read_bytes())
    selection = json.loads((directory / 'selection.json').read_bytes())
    summary = json.loads((directory / 'summary.json').read_bytes())
    assert manifest['code_commit'] == code_commit and manifest['data_commit'] == DATA_COMMIT
    assert manifest['selection_sha256'] == files['selection.json']
    assert manifest['version_sha256'] == files['goal_pricing_t164-pre.json']
    assert manifest['historical_technical_clock'] == 't148-v1/conservative'
    assert selection['historical_technical_clock'] == manifest['historical_technical_clock']
    assert manifest['bet_allowed'] is False
    assert manifest['status'] == '初步（数据没补全）'
    assert selection['primary'] == summary['selected']
    assert not contains_odds(json.loads((directory / 'goal_pricing_t164-pre.json').read_bytes()))
    assert all(files[name] == sha for name, sha in manifest['artifacts_sha256'].items())
    dates, absent_half, sources, eligible = Counter(), Counter(), Counter(), Counter()
    ids = set()
    pairs = defaultdict(list)
    selected = selection['primary']
    comparators = tuple(summary['blocks']['combined']['comparisons']['had'])
    holdout_start = clock(manifest['holdout_start_utc'])
    fresh_start = clock(manifest['fresh_start_utc'])
    end = clock(manifest['as_of_utc'])
    with (directory / 'predictions.jsonl').open() as models, (directory / 'references.jsonl').open() as refs:
        for model, reference in zip(models, refs, strict=True):
            row, ref = json.loads(model), json.loads(reference)
            key = row['match_id']
            assert key not in ids and key == ref['match_id']
            ids.add(key)
            kickoff = clock(row['kickoff_utc'])
            assert holdout_start <= kickoff < end and clock(row['cutoff_utc']) < kickoff
            block = 'holdout' if kickoff < fresh_start else 'fresh'
            dates[block] += 1
            sources[block, bool(row['technical']), bool(row['lineup'])] += 1
            assert row['bet_allowed'] is False and not contains_odds(row)
            for name in MODEL_NAMES:
                probabilities = row['predictions'][name]['probabilities']
                for market, bins in MARKETS.items():
                    outcomes = probabilities[market]
                    if outcomes is None:
                        assert market == 'hafu'
                        absent_half[name] += 1
                        continue
                    assert len(outcomes) == bins
                    assert all(0 <= p <= 1 for p in outcomes.values())
                    assert math.isclose(math.fsum(outcomes.values()), 1, abs_tol=1e-6)
            candidate = row['predictions'][selected]['t164_inputs']
            for side in ('home', 'away'):
                for window, value in candidate['form'][side]['windows'].items():
                    assert 0 <= value['earned_count'] <= value['technical_count'] <= value['count'] <= int(window)
                    assert value['technical_count'] == len(value['technical_match_ids'])
            for market, distribution in (ref['comparisons'].get('market') or {}).items():
                eligible[market] += distribution is not None
            model = row['predictions'][selected]['probabilities']
            candidates = {**{name: value['probabilities'] for name, value in row['predictions'].items()},
                          **ref['comparisons']}
            for market, bucket in realized(row, model['crs']).items():
                own = model.get(market)
                if own is None:
                    continue
                for name in comparators:
                    other = (candidates[name] or {}).get(market)
                    if other is None:
                        continue
                    item = (-math.log(max(1e-15, own[bucket])), -math.log(max(1e-15, other[bucket])))
                    pairs[block, market, name].append(item)
                    pairs['combined', market, name].append(item)
    assert len(ids) == summary['blocks']['combined']['n']
    assert all(dates[block] == summary['blocks'][block]['n'] for block in ('holdout', 'fresh'))
    audit = manifest['audit']
    assert audit['checked'] == min(200, len(ids))
    checked_pairs = compare_primary(pairs, summary)
    print(json.dumps({
        'sha256sums': digest(directory / 'SHA256SUMS'), 'paired_rows': len(ids),
        'blocks': dict(dates), 'markets_with_odds_for_separate_comparison': dict(eligible),
        'each_model_missing_half_time_distribution': dict(absent_half),
        'independently_recomputed_paired_report_rows': checked_pairs,
        'coverage_by_block_technical_lineup': {str(k): v for k, v in sources.items()},
        'audit': {name: value for name, value in audit.items() if name != 'sample'},
    }, ensure_ascii=False, indent=2))
    assert not audit['truncation_mismatches'] and not audit['outcome_mismatches']
    assert audit['used_after_cutoff'] == 0 and audit['conditional_schedule_safe'] is True


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('directory', type=Path)
    cli.add_argument('--code-commit', required=True)
    args = cli.parse_args()
    verify(args.directory, args.code_commit)
