# Test plan

Unit: archive status/show, trusted path validation, URL/source ID matching, integrity and missing/corrupt file, rejected traversal, scope and duplicate handling. 8 planned.

End-to-end: installed executable reports real fixture archive with real file and expected SHA-256, JSON output and error code; isolated fixture prevents modification of production. CLI subprocess forced to installed path, real backend extraction and blocked page behavior verified when public module is available. No GUI or network challenge bypass. 4 planned.

## Results

Forced installed executable, Python 3.14.10, pytest 9.2.0: 23 passed, 1.92s. No live network in automated tests; challenge path is simulated. Real backend public request separately encountered a verification page and stopped. Full output:

```text
============================= test session starts =============================
platform win32 -- Python 3.14.10, pytest-9.2.0, pluggy-1.7.0 -- F:\codex\CLI-Anything\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: F:\codex\WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness
collecting ... collected 23 items

WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_dry_run_does_not_write PASSED [  4%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_import_read_and_idempotence PASSED [  8%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_wrong_author PASSED [ 13%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_wrong_title PASSED [ 17%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_wrong_biz PASSED [ 21%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_outside_scope PASSED [ 26%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_no_exact_instant PASSED [ 30%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_traversal PASSED [ 34%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_snapshot_mismatch PASSED [ 39%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_conflict_does_not_overwrite PASSED [ 43%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_canonical_identity_conflict PASSED [ 47%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_official_time_to_beijing_and_new_york_boundary PASSED [ 52%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_help PASSED [ 56%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_real_archive PASSED [ 60%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_status_local PASSED [ 65%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_wrong_account_fails PASSED [ 69%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_import_html_isolated PASSED [ 73%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_cli_reports_challenge_without_network PASSED [ 78%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_repl_exits_with_piped_input PASSED [ 82%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_article PASSED [ 86%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_errors PASSED [ 91%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_og_preview_canonical PASSED [ 95%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_short_canonical_and_visible_ct PASSED [100%]

============================= 23 passed in 1.92s ==============================
```

## Latest release run

Forced installed executable: 26 passed, 2.10 seconds. Fixture cross-day import was merged through an isolated copy of the actual `sync_reader.py`, producing exactly one row. Actual success-fetch archival is simulated because WeChat returned a verification challenge on the real request.

```text
============================= test session starts =============================
platform win32 -- Python 3.14.10, pytest-9.2.0, pluggy-1.7.0 -- F:\codex\CLI-Anything\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: F:\codex\WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness
collecting ... collected 26 items

WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_dry_run_does_not_write PASSED [  3%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_import_read_and_idempotence PASSED [  7%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_wrong_author PASSED [ 11%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_wrong_title PASSED [ 15%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_wrong_biz PASSED [ 19%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_outside_scope PASSED [ 23%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_no_exact_instant PASSED [ 26%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_traversal PASSED [ 30%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_snapshot_mismatch PASSED [ 34%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_conflict_does_not_overwrite PASSED [ 38%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_canonical_identity_conflict PASSED [ 42%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_official_time_to_beijing_and_new_york_boundary PASSED [ 46%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_import_cross_day_sync_deduplicates PASSED [ 50%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_help PASSED [ 53%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_real_archive PASSED [ 57%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_status_local PASSED [ 61%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_wrong_account_fails PASSED [ 65%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_import_html_isolated PASSED [ 69%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_cli_reports_challenge_without_network PASSED [ 73%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_repl_exits_with_piped_input PASSED [ 76%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_fetch_one_call_archives_result PASSED [ 80%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_fetch_missing_parameters_fails_before_network PASSED [ 84%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_article PASSED [ 88%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_errors PASSED [ 92%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_og_preview_canonical PASSED [ 96%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_short_canonical_and_visible_ct PASSED [100%]

============================= 26 passed in 2.10s ==============================

```

## Batch edition collection plan

Test 2026 same-title selection, archived legacy/new receipts, exact old restrictions, mismatched/missing date, duplicate URLs, interrupt/resume checkpoint, throttling and persistent same-site stop after a new restriction. Use mocked network backend; no live requests.

## Latest batch release run

Forced installed executable: 36 passed, 3.90 seconds. Includes actual installed command, isolated fixtures and mocked networking. Full results follow.

```text
============================= test session starts =============================
platform win32 -- Python 3.14.10, pytest-9.2.0, pluggy-1.7.0 -- F:\codex\CLI-Anything\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: F:\codex\WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness
collecting ... collected 36 items

WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_dry_run_does_not_write PASSED [  2%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_import_read_and_idempotence PASSED [  5%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_wrong_author PASSED [  8%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_wrong_title PASSED [ 11%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_wrong_biz PASSED [ 13%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_outside_scope PASSED [ 16%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_no_exact_instant PASSED [ 19%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_traversal PASSED [ 22%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_snapshot_mismatch PASSED [ 25%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_conflict_does_not_overwrite PASSED [ 27%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_canonical_identity_conflict PASSED [ 30%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_official_time_to_beijing_and_new_york_boundary PASSED [ 33%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_import_cross_day_sync_deduplicates PASSED [ 36%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_existing_legacy_old_stop_and_outside_do_not_fetch PASSED [ 38%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_receipt_skipped_and_title_passed_to_backend PASSED [ 41%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_interrupted_run_resume_does_not_repeat_success PASSED [ 44%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_new_restriction_stops_site_persistently PASSED [ 47%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_network_timeout_once_and_continue PASSED [ 50%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_duplicate_url_conflicting_title_never_fetched PASSED [ 52%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_jsonl_input_and_delay_minimum PASSED [ 55%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_installed_collect_skips_legacy_without_network PASSED [ 58%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_throttle_at_least_1_3_seconds_between_requests PASSED [ 61%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_reconsider_new_catalog_match_without_retrying_timeout PASSED [ 63%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_help PASSED [ 66%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_real_archive PASSED [ 69%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_status_local PASSED [ 72%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_wrong_account_fails PASSED [ 75%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_import_html_isolated PASSED [ 77%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_cli_reports_challenge_without_network PASSED [ 80%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_repl_exits_with_piped_input PASSED [ 83%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_fetch_one_call_archives_result PASSED [ 86%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_fetch_missing_parameters_fails_before_network PASSED [ 88%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_article PASSED [ 91%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_errors PASSED [ 94%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_og_preview_canonical PASSED [ 97%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_short_canonical_and_visible_ct PASSED [100%]

============================= 36 passed in 3.90s ==============================

```

## Short-link and atomic recovery release check

Forced installed executable: 43 passed, 3.46 seconds. Includes short canonical, conflicting long link, interrupted body-to-metadata recovery, conflicting orphan preservation, six concurrent idempotent imports, and installed-CLI short-link retry. Isolated test directories only; no WeChat network requests.

```text
============================= test session starts =============================
platform win32 -- Python 3.14.10, pytest-9.2.0, pluggy-1.7.0 -- F:\codex\CLI-Anything\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: F:\codex\WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness
collecting ... collected 43 items

WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_dry_run_does_not_write PASSED [  2%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_import_read_and_idempotence PASSED [  4%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_wrong_author PASSED [  6%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_wrong_title PASSED [  9%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_wrong_biz PASSED [ 11%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_outside_scope PASSED [ 13%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_no_exact_instant PASSED [ 16%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_traversal PASSED [ 18%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_snapshot_mismatch PASSED [ 20%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_conflict_does_not_overwrite PASSED [ 23%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_reject_canonical_identity_conflict PASSED [ 25%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_official_time_to_beijing_and_new_york_boundary PASSED [ 27%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_import_cross_day_sync_deduplicates PASSED [ 30%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_short_link_resolves_official_canonical_and_strips_tracking PASSED [ 32%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_long_link_and_canonical_conflict_rejected PASSED [ 34%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_incomplete_short_link_identity_rejected PASSED [ 37%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_interruption_between_body_and_item_can_resume PASSED [ 39%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_orphan_mismatch_is_never_overwritten PASSED [ 41%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_core.py::test_concurrent_identical_imports_are_idempotent PASSED [ 44%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_existing_legacy_old_stop_and_outside_do_not_fetch PASSED [ 46%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_receipt_skipped_and_title_passed_to_backend PASSED [ 48%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_interrupted_run_resume_does_not_repeat_success PASSED [ 51%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_new_restriction_stops_site_persistently PASSED [ 53%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_network_timeout_once_and_continue PASSED [ 55%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_duplicate_url_conflicting_title_never_fetched PASSED [ 58%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_jsonl_input_and_delay_minimum PASSED [ 60%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_installed_collect_skips_legacy_without_network PASSED [ 62%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_throttle_at_least_1_3_seconds_between_requests PASSED [ 65%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_edition_batch.py::test_reconsider_new_catalog_match_without_retrying_timeout PASSED [ 67%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_help PASSED [ 69%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_real_archive PASSED [ 72%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_status_local PASSED [ 74%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_wrong_account_fails PASSED [ 76%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_import_html_isolated PASSED [ 79%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_cli_reports_challenge_without_network PASSED [ 81%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_repl_exits_with_piped_input PASSED [ 83%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_fetch_one_call_archives_result PASSED [ 86%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_fetch_missing_parameters_fails_before_network PASSED [ 88%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_full_e2e.py::test_installed_short_link_import_and_retry PASSED [ 90%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_article PASSED [ 93%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_errors PASSED [ 95%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_og_preview_canonical PASSED [ 97%]
WechatVideo\work\four-accounts-2025-2026\tools\wechat-public\agent-harness\cli_anything\wechat_public\tests\test_public_web.py::Tests::test_short_canonical_and_visible_ct PASSED [100%]

============================= 43 passed in 3.46s ==============================

```

Latest follow-up: 44 passed in 3.00 seconds, adding a partial canonical identity conflict regression; no live network.

## Network retry release check

Forced installed executable: 52 passed in 3.34 seconds. Includes installed CLI local-proof recovery, old-error migration, maximum three attempts, timeout retry history, verified legacy/new receipts, restriction exclusions, host stop and interrupted request handling; all retry tests use isolated fixtures and mocked network.

## Production feed and dynamic scope plan

Use isolated local files to verify WeChat preference, verified CLI/legacy edition linking, account/title/range/duplicate filtering, unchanged unknown time, incremental atomic refresh, and reproducible as-of across New York/Beijing date boundaries. No network.

## Incremental watch plan

Test only isolated fixtures: both official author URL parsers, no repeated full crawl after known pages, unmatched candidates never promoted to WeChat, persistent site restriction, standard timeout backoff, trusted local HTML inbox and account states. Stub all network calls.
