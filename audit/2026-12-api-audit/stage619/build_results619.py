
import json, pathlib, hashlib
root = pathlib.Path('.')
aud = root/'audit/2026-12-api-audit/stage619'
ui  = root/'audit/ui/stage619'
ratio = json.load(open(aud/'ratio_audit_raw.json',encoding='utf-8'))
cov   = json.load(open(aud/'coverage_d122_d123.json',encoding='utf-8'))
wire  = json.load(open(aud/'wiring_after_collect.json',encoding='utf-8'))
api   = json.load(open(aud/'api_checks_after1031.json',encoding='utf-8'))
facts = json.load(open(ui/'_tools/capture619_facts.json',encoding='utf-8'))
idx   = json.load(open(ui/'screenshot_index.json',encoding='utf-8'))
zipf  = ui/'ui_screenshots_stage619.zip'

def cap_rate(style):
    s = ratio['by_style_365'][style]
    n = s['n']; hit = s.get('so_hit') or 0
    return {'n': n, 'sortino_cap_hit': hit, 'pct': round(100.0*hit/n, 2) if n else None}

p365 = ratio['periods']['365']; p7 = ratio['periods']['7']
seg = {
 'generated_at': '2026-12-14T03:50:00+08:00',
 'task_book': 'C:/Users/nick/Downloads/Fundana_Stage_6.19_Complete_Codex_Prompt.md (337 lines)',
 'release': {
   'version': '1.0.31',
   'image': 'sha256:fd280401edf91e5c241afaee35930f281e24959c0ebf53f3676431804acbc49e',
   'git_sha': 'cff435fd3f7c1ec765558bcc03c1d76e79890187',
   'build_version_label': 'sha-cff435f',
   'built_by': 'github-actions run 49151467626 (dispatch build_image=true)',
   'schema': {'migrations': 77, 'head': '0077_metric_snapshot_provenance.sql', 'tables': 96, 'healthz_tables': 94},
   'superseded_candidates': [
     {'commit': '828b71f', 'image': 'sha256:16e7e21d...', 'reason': 'action columns present in DOM but visually hidden'},
     {'commit': '651bccc', 'image': 'sha256:eff5ef86...', 'reason': 'column groups still collapsed by .cols-compact CSS'},
   ],
 },
 'deploy': {
   'at': '2026-12-14T03:17:00+08:00',
   'order': ['docker compose stop scheduler', 'python -m fundana migrate (no new pending)', 'update .env image', 'docker compose up -d api scheduler'],
   'backup': {'path': 'backups/20261214T020833-pre-1.0.31', 'bytes': 9574722783, 'valid': True, 'includes_raw': True,
              'schema': '0075', 'generation': 102, 'recovery_point': 'c9b26588c294f025792706866751f239', 'protected': True},
   'containers': ['fundana-api (healthy)', 'fundana-scheduler (healthy)'],
   'migrations_applied_at': '2026-12-14T02:38:00+08:00',
   'rollback_images': ['fundana:1.0.30', 'fundana:1.0.29', 'fundana:1.0.28'],
 },
 'ratio_audit': {
   'source': ratio['source'], 'contract': ratio['contract'], 'style_definition': ratio['style_definition'],
   'period_365': {k: p365[k] for k in ['n','sh_hit','so_hit','c_hit','so_at_cap','c_at_cap','so_distinct','c_distinct','sh_distinct','not_estimable','so_null','c_null','sh_null','cap_rate_pct']},
   'period_7': {k: p7[k] for k in ['n','sh_hit','so_hit','c_hit','so_at_cap','c_at_cap','cap_rate_pct']},
   'raw_stats_365': {'sortino': p365['raw_sortino_stats'], 'calmar': p365['raw_calmar_stats'], 'sharpe': p365['raw_sharpe_stats']},
   'by_style_365': {s: cap_rate(s) for s in ratio['by_style_365']},
   'reliability_365': ratio['reliability_365'],
   'rank_impact': {k: ratio['rank_impact'][k] for k in ['top50_overlap','top100_overlap','top300_overlap']},
   'candidates': {
     'A_keep_cap_and_label': 'ADOPTED - zero contract risk, ordering identical (100% overlap), truncation now explainable',
     'B_raise_or_remove_cap': 'REJECTED - would amplify near-zero-denominator artefacts; changes scoring contract',
     'C_drop_coarse_denominator': 'REJECTED - would delete most short-duration funds (MDD P50 0.20%)',
     'D_move_out_of_default_view': 'ADOPTED - Sortino/Calmar only in risk/return/all column groups',
   },
 },
 'coverage_policy': {
   'd122_strict_reasons': cov['days']['2026-12-11'].get('strict_reasons'),
   'days': {d: {'qualified': cov['days'][d]['qualified'], 'blocked_by': cov['days'][d]['blocked_by'],
                'due_strict': cov['days'][d]['due_strict'], 'grace_not_due': cov['days'][d]['grace_not_due'],
                'calendar': cov['days'][d]['calendar']} for d in cov['days']},
   'd123_calendar': {'official_years': [2026], 'missing_years': [2027, 2028], 'missing_days': 383,
                     'effect': 'unknown year -> calendar_unknown_year blocking code, due basis calendar_unknown'},
 },
 'wiring': {
   'holdings_disclosure': {'rows': len(wire['holdings_disclosure']), 'funds': sorted({r['fcode'] for r in wire['holdings_disclosure']}),
                           'sample': wire['holdings_disclosure'][:3], 'note': '213907 has 0 rows in src_zqcc_holding (EM endpoint empty, not a write failure)'},
   'fee_term': {'rows': wire['fee_term_count'][0]['n'], 'funds': wire['fee_term_count'][0]['funds'], 'sample': wire['fee_term_sample'][:6]},
   'share_family': {'rows': 3, 'share_class': 'all unknown', 'confidence': 'all unknown'},
   'snapshot_backfill': {'status': 'ok', 'rows': 1547, 'codes': 221, 'reconstructed': 1547, 'live_used': 0,
                         'skipped_lookahead': 0, 'skipped_ambiguous': 0, 'provenance': 'backfill',
                         'verify': '472007 with=snapshot -> state=same, 7 periods'},
   'metric_intermediate_columns': {'fund_metric_rows': 76032, 'freq_filled': 0, 'mar_filled': 0, 'downside_filled': 0,
                                   'note': 'F-144: 0076 adds columns only; filled on next metrics recompute'},
 },
 'api_checks': api,
 'ui': {
   'shots': 10, 'zip': {'path': 'audit/ui/stage619/ui_screenshots_stage619.zip', 'bytes': zipf.stat().st_size,
                        'entries': 15, 'testzip': 'ok'},
   'meta': facts.get('meta'),
   'index_entries': len(idx if isinstance(idx, list) else idx.get('shots') or idx.get('entries') or []),
   'facts': {k: facts.get(k) for k in ['j02','j03','j04','j07','j08'] if isinstance(facts, dict) and k in facts},
 },
 'tests': {
   'cloud_backend': {'ran': 2047, 'skipped': 1, 'seconds': 81.4, 'commit': 'cff435f'},
   'cloud_image_verify': {'ran': 2020, 'skipped': 13, 'seconds': 89.3, 'image': 'sha256:fd280401...'},
   'host_full_pre_bump': {'ran': 2043, 'skipped': 12, 'seconds': 272.0},
   'host_ui_directed': {'ran': 91, 'skipped': 0, 'seconds': 11.5},
   'count_gap_explained': {'delta': 27, 'cause': '.dockerignore excludes .github/ -> tests/test_ci_meta.py 28 items module-level SkipTest', 'id': 'F-140', 'status': 'BY-DESIGN'},
 },
 'findings': {
   'FIXED': ['F-131','F-132','F-133','F-134','F-135','F-136','F-137','F-138'],
   'OPEN': ['F-139','F-141','F-142','F-143','F-144','F-145'],
   'BY_DESIGN': ['F-140'],
   'carried_over': {'F-110': 'PARTIAL (pipeline wired, disclosure thin)', 'F-119': 'FIXED', 'F-121': 'FIXED (new collection only)',
                    'F-123': 'PARTIAL', 'F-124': 'PARTIAL (labelled only)', 'F-129': 'OPEN', 'F-130': 'FIXED (=F-135)'},
 },
 'judgments': {
   'git': 'PUSHED', 'production': 'DEPLOYED', 'date_integrity': 'PASS', 'metric_integrity': 'PARTIAL',
   'backup_restore': 'PASS', 'source_pilot': 'PARTIAL', 'resource_governance': 'PASS', 'natural_window': 'PENDING 0/3',
 },
 'decisions_pending': ['D-131 short-duration Sortino denominator', 'D-132 snapshot backfill scope',
                       'D-133 share_class inference', 'D-134 historical fee terms backfill'],
}
p = root/'audit/reports/current/source_test_results.json'
doc = json.load(open(p,encoding='utf-8'))
doc['stage619'] = seg
json.dump(doc, open(p,'w',encoding='utf-8'), ensure_ascii=False, indent=1)
print('stage619 written; bytes', p.stat().st_size, 'keys', len(doc))
