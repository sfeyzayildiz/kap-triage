"""Export the versioned synthetic public demo fixture (kap_triage/demo/fixtures/v1.json).

Security and isolation guarantees:
- Sets KAP_DATA_DIR to a fresh, single-use temporary directory BEFORE importing any kap_triage module.
- Verifies that settings.data_dir resolves strictly under the dedicated temporary root before calling
  kap_triage.sample.build(). Never touches data/ or sample/data/ and never invokes the local sample CLI.
- Requires no network access, no real database, no .env, and no live model/service.
- Verifies exact synthetic counts (57 disclosures, 35 days, 12 companies, 8 scenarios) without fabricating data.

Usage:
    python scripts/export_demo_fixture.py [--out PATH]
"""

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

EXPECTED_COUNTS = {
    'disclosures': 57,
    'days': 35,
    'companies': 12,
    'scenarios': 8,
}


def _assert_under_temp_root(target: Path, temp_root: Path) -> None:
    resolved_target = target.resolve()
    resolved_root = temp_root.resolve()
    if resolved_target == resolved_root or not resolved_target.is_relative_to(resolved_root):
        raise RuntimeError(f'Refusing to build outside temporary root: {resolved_target} not under {resolved_root}')


def _round_float(val, digits=4):
    if val is None or isinstance(val, bool):
        return val
    return round(float(val), digits)


def _export_price_chart(con, symbol: str, published_at: datetime) -> dict:
    from kap_triage.analysis.prices import INDEX, load_closes
    from kap_triage.web.charts import overview_series

    start = published_at.date() - timedelta(days=40)
    end = published_at.date() + timedelta(days=40)
    series = load_closes(con, start, end, [symbol])
    data = overview_series(series.get(symbol, []), series.get(INDEX, []), published_at)
    if data.get('status') != 'ok':
        return {
            'status': str(data.get('status') or 'no_bars'),
            'synthetic': True,
            'common_base': True,
        }
    return {
        'status': 'ok',
        'synthetic': True,
        'common_base': True,
        'base_day': str(data['base_day']),
        'reaction_day': str(data['reaction_day']),
        'last_common': str(data['last_common']),
        'mark_i': int(data['mark_i']),
        'stock_ret': _round_float(data['stock_ret'], 3),
        'index_ret': _round_float(data['index_ret'], 3),
        'split_jump': bool(data['split_jump']),
        'stock': [[str(d), _round_float(v, 3)] for d, v in data['stock']],
        'index': [[str(d), _round_float(v, 3)] for d, v in sorted(data['index_map'].items())],
    }


def _export_reaction(rx):
    if not isinstance(rx, dict):
        return None
    out = {}
    for k, v in rx.items():
        if isinstance(v, float):
            out[k] = _round_float(v, 6)
        elif hasattr(v, 'isoformat'):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


def build_fixture() -> dict:
    """Build the synthetic v1 fixture inside a fresh temporary directory."""
    if any(name == 'kap_triage' or name.startswith('kap_triage.') for name in sys.modules):
        raise RuntimeError('kap_triage must not be imported before KAP_DATA_DIR is set to a temporary directory')

    with tempfile.TemporaryDirectory(prefix='kap_demo_export_') as tmp_root_str:
        tmp_root = Path(tmp_root_str)
        tmp_data = tmp_root / 'data'
        _assert_under_temp_root(tmp_data, tmp_root)
        os.environ['KAP_DATA_DIR'] = str(tmp_data)

        import duckdb

        from kap_triage.analysis.defence import source_sentence
        from kap_triage.analysis.review import check_statuses
        from kap_triage.settings import settings
        from kap_triage import sample
        from kap_triage.web import chat, system_data

        _assert_under_temp_root(settings.data_dir, tmp_root)
        info, specs, lists = sample.build()

        spec_by_id = {s['news_id']: s for s in specs}
        company_by_sym = {c[0]: c for c in sample.COMPANIES}

        companies = [
            {
                'symbol': sym,
                'short_name': short,
                'full_name': full,
                'sector': sector,
                'yearly_revenue_try': float(rev),
                'usual_currency': cur,
            }
            for sym, short, full, sector, rev, cur, _ in sample.COMPANIES
        ]

        db_path = settings.path('kap.duckdb')
        con = duckdb.connect(db_path, read_only=True)
        try:
            disclosures = []
            day_summaries = []
            for day in sorted(lists.keys(), reverse=True):
                items = lists[day]
                day_summaries.append(
                    {
                        'day': day,
                        'total': len(items),
                        # Same rule as the UI: a high level counts only when the automatic checks raised
                        # no flag. Unflagged is not analyst-confirmed: the demo has no analyst decisions.
                        'unflagged_high': sum(
                            1 for it in items
                            if not it['importance']['needs_review'] and it['importance']['level'] == 'high'
                        ),
                        'flagged': sum(1 for it in items if it['importance']['needs_review']),
                    }
                )
                for it in items:
                    nid = str(it['news_id'])
                    sp = spec_by_id[nid]
                    sym = str(it['symbol'])
                    pub_dt = datetime.fromisoformat(str(it['published_at']))
                    amt = it.get('amount')
                    src_sent = source_sentence(sp['text'], amt)[0] if amt is not None else None
                    disclosures.append(
                        {
                            'news_id': nid,
                            'day': day,
                            'symbol': sym,
                            'company': company_by_sym[sym][2],
                            'published_at': str(it['published_at']),
                            'subject': it.get('subject'),
                            'event_type': it.get('event_type'),
                            'duration': it.get('duration'),
                            'counterparty_name': it.get('counterparty_name'),
                            'counterparty_origin': it.get('counterparty_origin'),
                            'related_party': bool(it.get('related_party', False)),
                            'is_revision': bool(it.get('is_revision', False)),
                            'previous_amount': it.get('previous_amount'),
                            'amount': amt,
                            'currency': it.get('currency'),
                            'amount_try': _round_float(it['importance'].get('amount_try'), 2),
                            'needs_review': bool(it['importance']['needs_review']),
                            'needs_review_reasons': list(it['importance'].get('needs_review_reasons') or []),
                            'importance': {
                                'score': int(it['importance']['score']),
                                'level': str(it['importance']['level']),
                                'kind': str(it['importance'].get('kind') or 'new'),
                                'reasons': list(it['importance'].get('reasons') or []),
                            },
                            'reaction': _export_reaction(it.get('reaction')),
                            'source_text': sp['text'],
                            'source_sentence': src_sent,
                            'source_ref': f'/day/{day}#s{nid}',
                            'price_chart': _export_price_chart(con, sym, pub_dt),
                        }
                    )
        finally:
            con.close()

        # Index disclosures by (symbol, day) to wire internal demo source links for scenarios.
        disc_by_sym_day = {(d['symbol'], d['day']): d for d in disclosures}
        scenarios = []
        for sc in chat.SCENARIOS:
            matched = disc_by_sym_day.get((sc['code'], sc['date']))
            if matched is None:
                raise RuntimeError(f'Scenario {sc["code"]} on {sc["date"]} has no matching disclosure')
            data = dict(sc['data'])
            amt = data.get('amount')
            evidence = source_sentence(sc['text'], amt)[0] if amt is not None else None
            scenarios.append(
                {
                    'code': sc['code'],
                    'name': sc['name'],
                    'date': sc['date'],
                    'topic': sc['topic'],
                    'question': sc['question'],
                    'preset_label': sc['preset_label'],
                    'source_amount': sc['source_amount'],
                    'output_amount': sc['output_amount'],
                    'duration': sc['duration'],
                    'status': sc['status'],
                    'text': sc['text'],
                    'highlight': sc['highlight'],
                    'risk_line': sc['risk_line'],
                    'note': sc['note'],
                    'comparison': [list(row) for row in sc['comparison']] if sc.get('comparison') else None,
                    'data': data,
                    'importance': dict(sc.get('importance') or {}),
                    'importance_reasons': list(sc.get('importance_reasons') or []),
                    'journey': [list(step) for step in sc['journey']],
                    'evidence': evidence,
                    'checks': check_statuses(data, ran=False),
                    'news_id': matched['news_id'],
                    'source_ref': matched['source_ref'],
                }
            )

        counts = {
            'disclosures': len(disclosures),
            'days': len(day_summaries),
            'companies': len(companies),
            'scenarios': len(scenarios),
        }
        if counts != EXPECTED_COUNTS:
            raise RuntimeError(f'Synthetic count mismatch: actual={counts}, expected={EXPECTED_COUNTS}')
        if info['disclosures'] != EXPECTED_COUNTS['disclosures'] or info['days'] != EXPECTED_COUNTS['days']:
            raise RuntimeError(f'sample.build() count mismatch: {info}')

        system_summary = {
            'frozen_models': [list(row) for row in system_data.FROZEN_MODEL_VERSIONS],
            'measured_latency': {
                'condition': system_data.MEASURED_LATENCY['condition'],
                'busy_day_estimate': dict(system_data.MEASURED_LATENCY['busy_day_estimate']),
                'bars': [dict(bar) for bar in system_data.MEASURED_LATENCY['bars']],
            },
            'measured_drift': dict(system_data.MEASURED_DRIFT),
            'verification_ledger': [dict(entry) for entry in system_data.VERIFICATION_LEDGER],
            'unmeasured_ops': [list(row) for row in system_data.UNMEASURED_OPS],
            'governance_limits_note': system_data.GOVERNANCE_LIMITS_NOTE,
            'automation_boundary': [dict(row) for row in system_data.AUTOMATION_BOUNDARY],
            'approval_flow': {key: [list(step) for step in steps] for key, steps in system_data.APPROVAL_FLOW.items()},
        }

        return {
            'schema_version': 1,
            'synthetic': True,
            'source_hash': sample.source_hash(),
            'counts': counts,
            'companies': companies,
            'days': day_summaries,
            'disclosures': disclosures,
            'scenarios': scenarios,
            'system_summary': system_summary,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description='Export versioned synthetic public demo fixture (v1.json).')
    parser.add_argument(
        '--out',
        default='kap_triage/demo/fixtures/v1.json',
        help='Output JSON path (default: kap_triage/demo/fixtures/v1.json)',
    )
    args = parser.parse_args()
    fixture = build_fixture()
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(fixture, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    c = fixture['counts']
    print(
        f'Exported {out_path}: disclosures={c["disclosures"]} days={c["days"]} '
        f'companies={c["companies"]} scenarios={c["scenarios"]} source_hash={fixture["source_hash"]}'
    )


if __name__ == '__main__':
    main()
