# Changelog

## 0.2.1 — 2026-12-18

### Fixed

- `etlguard profile` now counts dates that two formats read as different days (such as `03/04/2026`) in a new `ambiguous_dates` field, and prints a warning under the table. Before, it called the column a clean `date` even though a pipeline would reject those rows as `ambiguous_date` since 0.2.0.
- The profile table no longer cuts column names short (`custo…`) on narrow terminals, and shows whole numbers as `1200` instead of `1200.0`. `--json` output is unchanged apart from the new field.
- The browser demo's bundled Python core still reported version 0.1.4. It's rebuilt, and `scripts/build_demo_bundle.py` now writes a byte-for-byte reproducible ZIP, so the bundle only changes when the code does.

### Changed

- Browser demo: tables say when they show only the first 250 rows (the downloads always hold every row), the error count names the most common error type, and the drop zone no longer flickers while a file is dragged over its icon.

## 0.2.0 — 2026-12-18

### Fixed: silent data changes during MySQL loads

- `float` fields now create `DOUBLE` columns. Single-precision `FLOAT` rounded values to about seven digits without any error (123456.789 became 123457). Loads into an existing `FLOAT` column that would lose precision are refused.
- Time-zone-aware datetimes are stored in UTC. The offset used to be dropped, so 10:00+05:30 was stored as 10:00.
- `upsert` and `scd2` now check business keys in the database after staging. Under MySQL's case- and accent-insensitive collation, `c001` and `C001` in one batch used to collapse into one row while the run reported two inserts. Such batches are now refused, and an existing key with different letter case counts as an update.
- Text longer than its column, non-finite numbers and out-of-range integers are refused before anything is written, with the column and source row named, instead of failing midway with a raw database error. Decimal errors now name the source row too.

### Changed

- **Behaviour change:** a date that two configured formats read as different days (for example `03/04/2026`) is now rejected as `ambiguous_date` instead of silently taking the first format. Set `cleaning.ambiguous_dates: first_match` for the old behaviour. The sample feeds give the same results as before.
- Dataset `unique` checks no longer call rows with an empty optional key duplicates, matching SQL `UNIQUE`.
- `skip_rows` and `sheet` on a CSV source, and `delimiter` on a non-CSV source, are configuration errors instead of being ignored.
- Cleaning rejects name the column that failed, and composite-key rejects show every key part.
- All SCD2 versions written by one batch share one `effective_from` timestamp.

### Added

- `etlguard validate --json` and `etlguard run --json` print the run summary as JSON for CI and schedulers; configuration errors are JSON too.
- `etlguard profile` reads Excel files, takes `--delimiter`, `--encoding`, `--sheet` and `--json`, detects date columns, understands currency and accounting negatives, and shows the most common value and the longest text per column (useful for `max_length`).
- Regression tests for every fix, including four new real MySQL 8 integration tests.

## 0.1.4 — 2026-11-12

- Refuse malformed CSV row widths instead of allowing implicit index inference and silent cell loss. Reject duplicate/empty CSV and Excel headers before parsing can rewrite them.
- Reject misspelled dataset-check columns and reserve the commit-ledger table name.
- Honor Pydantic Decimal precision/scale in MySQL DDL and refuse values that would be silently rounded in new or existing columns.
- Add accepted-row CSV, summary JSON and schema-template downloads to the browser, strict UTF-8 decoding, startup input guards and a runtime Retry button.
- Add `etlguard --version`, `python -m etlguard` and non-overwriting `etlguard init` to create runnable pipelines after wheel installation.
- Add Windows/Linux source launchers, a portable source ZIP and installed-wheel acceptance.
- Require quality, browser, packaging and all four MySQL/Python matrix checks before publishing a tagged release.

## 0.1.3 — 2026-11-12

- Publish the verified browser demo, full PDF manual, current README and clean Python package.
- Add automated real-browser acceptance to CI and require it before Pages deployment.
- Use READ COMMITTED for MySQL load connections, preventing missing ledger/audit row gap locks from deadlocking independent target writers. Existing-row locks, unique reservations, atomic audits and per-target locks remain in force.
- Add a deterministic three-target ledger/audit concurrency regression.
- Make staging and promotion tooling report the installed runtime version.

## Application completion — 2026-11-11

- Fixed Pyodide SQLite loading, stale browser reports and browser CSV formula escaping.
- Added a local launcher, complete source packaging and current repository links.
- Fixed lint/types, Python 3.11 dependency compatibility, escaped MySQL grant parsing and metadata aliases.
- Verified all four MySQL 8.0/8.4 and Python 3.11/3.13 staging/shadow jobs; see `docs/completion-report.md`.


## 0.1.2 — production hardening candidate (2026-11-10)

- Durable `etl_batch_commits` ledger and atomic target+success-audit commit using InnoDB transactions.
- Stable UUID retries via CLI `--batch-id`; input/configuration fingerprints prevent changed batches reusing an ID.
- Recovered outcomes after lost commit acknowledgements when the durable ledger confirms success.
- `batch-status` for operator commit status and failed-audit context.
- Serialized per-target MySQL writers via bounded `GET_LOCK`/`RELEASE_LOCK`; database-enforced single-active-version SCD2 uniqueness with explicit migration command for older tables.
- NOT NULL business-key enforcement and InnoDB storage-engine preflight for transactional safety.
- Fail-closed empty replacement for low-level loaders; optional `min_replace_ratio` against existing row counts.
- Partial source-read counts retained; incomplete feeds never load. Report write failures after commit are warnings.
- Rejected CSV formula escaping (JSON remains lossless), and expanded SQLite/MySQL 8 regression suite.
- Real MySQL 8 testing remains a promotion gate and is NOT certified by local tests.



## [0.1.1] - 2026-11-10

### Fixed

- Count every invalid source record, even when many have identical cleaned values.
- Block unsafe empty and partially rejected `truncate_insert` batches by default; overrides require explicit policy opt-in.
- Validate pipeline names before using them as report file basenames.
- Refuse MySQL upserts when competing UNIQUE indexes could update the wrong business record.
- Honor rename_map when snake_case_columns is disabled.
- Add dedicated regression tests and update the packaged version.

## [0.1.0] - 2026-11-10

### Added

- Pluggable CSV, Excel and paginated REST API readers with lineage metadata.
- Configurable deterministic cleaning and typed Pydantic v2 row/dataset checks.
- Rich CLI with dry-run, rejects, JSON summaries and configurable failure policy.
- MySQL 8 staging-to-target append, transactional replacement, upsert and SCD2 modes.
- Count reconciliation, durable ETL run audit and reusable Python API.
- Pyodide + SQLite browser demo powered by the same Python validation engine.
- Unit, property, mocked API, CLI and MySQL service integration tests.

Historical v0.1.0 and v0.1.1 artifacts are preserved separately. Promote or tag v0.1.2 only after the MySQL 8 integration suite and production-hardening acceptance checklist pass.

### v0.1.2 — Staging and controlled-pilot verification add-on (source ZIP only)

- Added a non-overwriting shadow pilot plan and immutable file/config checksums with stable UUID.
- Added a fail-closed shadow-only runner: dry validation by default; explicitly confirmed
  disposable MySQL 8 shadow schema, scoped grants, strict SQL mode, no untracked tables.
- Added evidence-based promotion review which **never** authorizes production.
- Expanded MySQL8 staging preflight to check strict SQL mode, schema-only privileges and
  existing table engine; added MySQL DDL compilation and offline safety tests.
- Docker Compose config now provisions a second synthetic shadow-only test schema.
- This add-on does **not** change the v0.1.2 installable Python wheel/runtime.

### v0.1.2 — Phase 3 independent shadow reconciliation (source ZIP only)

- Added read-only source-vs-target field-level reconciliation on isolated MySQL 8
  shadow tables, along with audit/ledger/staging consistency checks.
- Added physical target SHA-256 row fingerprints across stable-ID retries.
- Updated disposable MySQL CI smoke to enforce checks before and after retry.
- Added SQLite fault-injection tests for values, audits, ledger, staging rows,
  SCD2 unexpected history, source checksum changes, and retry invariants.
- The v0.1.2 runtime/wheel is unchanged. Real MySQL integration, backups,
  production pilot and human sign-off remain outstanding.
