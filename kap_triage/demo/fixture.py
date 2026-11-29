"""Read-only loader and strict startup validator for the versioned synthetic demo fixture (v1.json).

Never opens a database, never reads .env or data/, and never makes network requests.
An invalid fixture raises FixtureError so application startup halts immediately.
"""

from dataclasses import dataclass
from datetime import date
import json
import math
from pathlib import Path
import re

from kap_triage.web.demo_render import normalize_text

EXPECTED_SCHEMA_VERSION = 1
EXPECTED_COUNTS = {
    'disclosures': 57,
    'days': 35,
    'companies': 12,
    'scenarios': 8,
}
DEFAULT_FIXTURE_PATH = Path(__file__).resolve().parent / 'fixtures' / 'v1.json'
_DAY_RE = re.compile(r'^\d{4}-\d{2}-\d{2}\Z')
_SOURCE_REF_RE = re.compile(r'^/day/(\d{4}-\d{2}-\d{2})#s([A-Za-z0-9_-]+)\Z')
_VALID_LEVELS = frozenset({'high', 'medium', 'low'})
_REQUIRED_SYSTEM_KEYS = frozenset(
    {
        'frozen_models',
        'measured_latency',
        'measured_drift',
        'verification_ledger',
        'unmeasured_ops',
        'governance_limits_note',
        'automation_boundary',
        'approval_flow',
    }
)
_BOUNDARY_FIELDS = ('step', 'actor', 'human', 'evidence', 'limit')


class FixtureError(ValueError):
    """Raised when the demo fixture fails schema, uniqueness, or referential integrity checks."""


@dataclass(frozen=True)
class DemoFixture:
    schema_version: int
    source_hash: str
    counts: dict
    companies: tuple
    company_by_symbol: dict
    days: tuple
    day_by_id: dict
    disclosures: tuple
    disclosure_by_id: dict
    disclosures_by_day: dict
    scenarios: tuple
    scenario_by_code: dict
    scenario_by_norm_text: dict
    system_summary: dict


def _require(cond, msg: str) -> None:
    if not cond:
        raise FixtureError(msg)


def _valid_iso_day(value) -> bool:
    if not isinstance(value, str) or not _DAY_RE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _validate_price_chart(chart, news_id: str) -> None:
    _require(isinstance(chart, dict), f'price_chart must be dict for {news_id}')
    _require(chart.get('synthetic') is True, f'price_chart must be labeled synthetic for {news_id}')
    _require(chart.get('common_base') is True, f'price_chart must be labeled common_base for {news_id}')
    status = chart.get('status')
    _require(isinstance(status, str) and bool(status), f'price_chart missing status for {news_id}')
    if status != 'ok':
        return
    for key in ('base_day', 'reaction_day', 'last_common'):
        _require(_valid_iso_day(chart.get(key)), f'price_chart invalid {key} for {news_id}')
    for key in ('stock_ret', 'index_ret'):
        val = chart.get(key)
        _require(
            isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val),
            f'price_chart missing or invalid {key} for {news_id}',
        )
    _require(isinstance(chart.get('split_jump'), bool), f'price_chart missing or invalid split_jump for {news_id}')
    stock = chart.get('stock')
    index = chart.get('index')
    _require(isinstance(stock, list) and len(stock) >= 3, f'price_chart stock too short for {news_id}')
    _require(isinstance(index, list) and len(index) >= 3, f'price_chart index too short for {news_id}')
    mark_i = chart.get('mark_i')
    _require(
        isinstance(mark_i, int) and not isinstance(mark_i, bool) and 0 <= mark_i < len(stock),
        f'price_chart invalid mark_i for {news_id}',
    )
    stock_days: set[str] = set()
    index_days: set[str] = set()
    for series_name, series, seen_days in (('stock', stock, stock_days), ('index', index, index_days)):
        for pair in series:
            _require(isinstance(pair, list) and len(pair) == 2, f'price_chart bad {series_name} point for {news_id}')
            d_str, val = pair
            _require(_valid_iso_day(d_str) and d_str not in seen_days, f'price_chart bad/dup day in {series_name}')
            _require(
                isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val),
                f'price_chart bad numeric value in {series_name} for {news_id}',
            )
            seen_days.add(d_str)
    _require(stock[mark_i][0] == chart['reaction_day'], f'price_chart mark_i does not match reaction_day for {news_id}')
    _require(chart['base_day'] in stock_days and chart['base_day'] in index_days, f'price_chart missing base_day for {news_id}')
    _require(
        chart['last_common'] in stock_days and chart['last_common'] in index_days,
        f'price_chart missing last_common for {news_id}',
    )
    _require(len(stock_days & index_days) >= 3, f'price_chart insufficient common days for {news_id}')


def build_overview_svg_data(chart: dict) -> dict | None:
    """Convert a validated fixture price_chart dict into the structure expected by overview_svg()."""
    if not isinstance(chart, dict) or chart.get('status') != 'ok':
        return None
    stock = [(date.fromisoformat(d), float(v)) for d, v in chart['stock']]
    idx_map = {date.fromisoformat(d): float(v) for d, v in chart['index']}
    segments, cur = [], []
    for i, (d, _) in enumerate(stock):
        if d in idx_map:
            cur.append((i, idx_map[d]))
        elif cur:
            segments.append(cur)
            cur = []
    if cur:
        segments.append(cur)
    return {
        'status': 'ok',
        'stock': stock,
        'index_map': idx_map,
        'index_segments': segments,
        'mark_i': int(chart['mark_i']),
        'base_day': date.fromisoformat(chart['base_day']),
        'reaction_day': date.fromisoformat(chart['reaction_day']),
        'last_common': date.fromisoformat(chart['last_common']),
        'stock_ret': float(chart['stock_ret']),
        'index_ret': float(chart['index_ret']),
        'split_jump': bool(chart.get('split_jump', False)),
    }


def validate_fixture_dict(raw) -> DemoFixture:
    """Validate raw decoded JSON fixture for schema, exact counts, uniqueness, and referential integrity."""
    _require(isinstance(raw, dict), 'fixture root must be a JSON object')
    _require(raw.get('schema_version') == EXPECTED_SCHEMA_VERSION, 'unsupported schema_version')
    _require(raw.get('synthetic') is True, 'fixture must declare synthetic=true')
    source_hash = raw.get('source_hash')
    _require(isinstance(source_hash, str) and bool(source_hash.strip()), 'missing source_hash')

    counts = raw.get('counts')
    _require(counts == EXPECTED_COUNTS, f'counts mismatch: got {counts!r}, expected {EXPECTED_COUNTS!r}')

    companies_raw = raw.get('companies')
    days_raw = raw.get('days')
    disclosures_raw = raw.get('disclosures')
    scenarios_raw = raw.get('scenarios')
    system_summary = raw.get('system_summary')

    _require(isinstance(companies_raw, list) and len(companies_raw) == EXPECTED_COUNTS['companies'], 'bad companies count')
    _require(isinstance(days_raw, list) and len(days_raw) == EXPECTED_COUNTS['days'], 'bad days count')
    _require(
        isinstance(disclosures_raw, list) and len(disclosures_raw) == EXPECTED_COUNTS['disclosures'],
        'bad disclosures count',
    )
    _require(isinstance(scenarios_raw, list) and len(scenarios_raw) == EXPECTED_COUNTS['scenarios'], 'bad scenarios count')
    _require(
        isinstance(system_summary, dict) and _REQUIRED_SYSTEM_KEYS.issubset(system_summary.keys()),
        'missing required system_summary keys',
    )
    boundary = system_summary['automation_boundary']
    _require(isinstance(boundary, list) and bool(boundary), 'automation_boundary must be a non-empty list')
    for row in boundary:
        _require(
            isinstance(row, dict) and all(isinstance(row.get(f), str) and row[f] for f in _BOUNDARY_FIELDS),
            'malformed automation_boundary row',
        )
    flow = system_summary['approval_flow']
    _require(isinstance(flow, dict) and set(flow) == {'review', 'mail'}, 'approval_flow must have review and mail')
    for steps in flow.values():
        _require(
            isinstance(steps, list)
            and bool(steps)
            and all(isinstance(s, list) and len(s) == 2 and all(isinstance(p, str) and p for p in s) for s in steps),
            'malformed approval_flow step',
        )

    company_by_symbol = {}
    for comp in companies_raw:
        _require(isinstance(comp, dict), 'company entry must be dict')
        sym = comp.get('symbol')
        _require(isinstance(sym, str) and bool(sym) and sym == sym.upper(), f'invalid company symbol: {sym!r}')
        _require(sym not in company_by_symbol, f'duplicate company symbol: {sym}')
        for field in ('short_name', 'full_name', 'sector', 'usual_currency'):
            _require(isinstance(comp.get(field), str) and bool(comp[field]), f'company {sym} missing {field}')
        company_by_symbol[sym] = comp

    day_by_id = {}
    for entry in days_raw:
        _require(isinstance(entry, dict), 'day entry must be dict')
        day = entry.get('day')
        _require(_valid_iso_day(day), f'invalid day: {day!r}')
        _require(day not in day_by_id, f'duplicate day: {day}')
        for k in ('total', 'unflagged_high', 'flagged'):
            v = entry.get(k)
            _require(isinstance(v, int) and not isinstance(v, bool) and v >= 0, f'day {day} invalid {k}')
        day_by_id[day] = entry

    disclosure_by_id = {}
    disclosures_by_day = {day: [] for day in day_by_id}
    for item in disclosures_raw:
        _require(isinstance(item, dict), 'disclosure entry must be dict')
        nid = item.get('news_id')
        _require(isinstance(nid, str) and bool(nid), f'invalid news_id: {nid!r}')
        _require(nid not in disclosure_by_id, f'duplicate news_id: {nid}')
        day = item.get('day')
        sym = item.get('symbol')
        _require(day in day_by_id, f'disclosure {nid} references unknown day {day!r}')
        _require(sym in company_by_symbol, f'disclosure {nid} references unknown symbol {sym!r}')
        _require(isinstance(item.get('source_text'), str) and bool(item['source_text'].strip()), f'missing source_text for {nid}')
        ref = item.get('source_ref')
        _require(isinstance(ref, str), f'missing source_ref for {nid}')
        m = _SOURCE_REF_RE.match(ref)
        _require(m is not None and m.group(1) == day and m.group(2) == nid, f'invalid internal source_ref {ref!r}')
        imp = item.get('importance')
        _require(isinstance(imp, dict) and imp.get('level') in _VALID_LEVELS, f'invalid importance for {nid}')
        _require(isinstance(item.get('needs_review'), bool), f'invalid needs_review for {nid}')
        _require(isinstance(item.get('needs_review_reasons'), list), f'invalid needs_review_reasons for {nid}')
        _validate_price_chart(item.get('price_chart'), nid)
        disclosure_by_id[nid] = item
        disclosures_by_day[day].append(item)

    # Verify day summary counts match disclosures exactly.
    for day, entry in day_by_id.items():
        items = disclosures_by_day[day]
        _require(len(items) == entry['total'], f'day {day} total mismatch')
        # High level, and passed the automatic checks without a flag (not an analyst confirmation).
        unflagged_high = sum(1 for it in items if not it['needs_review'] and it['importance']['level'] == 'high')
        _require(unflagged_high == entry['unflagged_high'], f'day {day} unflagged_high mismatch')
        _require(sum(1 for it in items if it['needs_review']) == entry['flagged'], f'day {day} flagged mismatch')

    scenario_by_code = {}
    scenario_by_norm_text = {}
    for sc in scenarios_raw:
        _require(isinstance(sc, dict), 'scenario entry must be dict')
        code = sc.get('code')
        _require(isinstance(code, str) and code in company_by_symbol, f'scenario unknown company code {code!r}')
        _require(code not in scenario_by_code, f'duplicate scenario code {code}')
        nid = sc.get('news_id')
        _require(isinstance(nid, str) and nid in disclosure_by_id, f'scenario {code} references unknown news_id {nid!r}')
        linked = disclosure_by_id[nid]
        _require(linked['symbol'] == code, f'scenario {code} news_id {nid} symbol mismatch')
        _require(sc.get('source_ref') == linked['source_ref'], f'scenario {code} source_ref mismatch')
        norm = normalize_text(sc.get('text'))
        _require(bool(norm), f'scenario {code} empty text')
        _require(norm not in scenario_by_norm_text, f'duplicate normalized scenario text for {code}')
        journey = sc.get('journey')
        _require(isinstance(journey, list) and len(journey) == 5, f'scenario {code} must have 5 journey steps')
        for step in journey:
            _require(
                isinstance(step, list) and len(step) == 4 and all(isinstance(part, str) for part in step),
                f'scenario {code} malformed journey step',
            )
        scenario_by_code[code] = sc
        scenario_by_norm_text[norm] = sc

    sorted_days = tuple(sorted(days_raw, key=lambda d: d['day'], reverse=True))
    return DemoFixture(
        schema_version=EXPECTED_SCHEMA_VERSION,
        source_hash=source_hash,
        counts=dict(counts),
        companies=tuple(companies_raw),
        company_by_symbol=company_by_symbol,
        days=sorted_days,
        day_by_id=day_by_id,
        disclosures=tuple(disclosures_raw),
        disclosure_by_id=disclosure_by_id,
        disclosures_by_day={day: tuple(items) for day, items in disclosures_by_day.items()},
        scenarios=tuple(scenarios_raw),
        scenario_by_code=scenario_by_code,
        scenario_by_norm_text=scenario_by_norm_text,
        system_summary=system_summary,
    )


def load_fixture(path: Path | str | None = None) -> DemoFixture:
    """Load and validate the synthetic demo fixture from disk."""
    target = Path(path) if path is not None else DEFAULT_FIXTURE_PATH
    try:
        raw_text = target.read_text(encoding='utf-8')
    except OSError as exc:
        raise FixtureError(f'Could not read demo fixture {target}: {exc}') from exc
    if 'kap.org.tr' in raw_text:
        raise FixtureError('Demo fixture must not contain external kap.org.tr links')
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise FixtureError(f'Invalid JSON in demo fixture {target}: {exc}') from exc
    return validate_fixture_dict(parsed)
