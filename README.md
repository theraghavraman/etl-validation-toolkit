# ETLGuard

[![CI](https://github.com/theraghavraman/etl-validation-toolkit/actions/workflows/ci.yml/badge.svg)](https://github.com/theraghavraman/etl-validation-toolkit/actions/workflows/ci.yml)
[![MySQL 8 tests](https://github.com/theraghavraman/etl-validation-toolkit/actions/workflows/mysql8-staging-gate.yml/badge.svg)](https://github.com/theraghavraman/etl-validation-toolkit/actions/workflows/mysql8-staging-gate.yml)
[![Coverage](https://img.shields.io/endpoint?url=https%3A%2F%2Ftheraghavraman.github.io%2Fetl-validation-toolkit%2Fcoverage.json)](https://github.com/theraghavraman/etl-validation-toolkit/actions/workflows/ci.yml)

ETLGuard is a small Python package for the step before a load. It reads a CSV, Excel file or REST API feed, cleans it, and validates each row against a Pydantic model. Bad rows are set aside with the field and the reason. Only the good rows go into MySQL.

You describe a pipeline in one YAML file: where the data comes from, how to clean it, what counts as valid, and where it goes. The sample data is all made up.

Try it in the browser (no install): https://theraghavraman.github.io/etl-validation-toolkit/

![ETLGuard browser demo](docs/images/demo.png)

## Quick start

Python 3.11+. You don't need a database just to validate.

```bash
git clone https://github.com/theraghavraman/etl-validation-toolkit.git
cd etl-validation-toolkit
python -m pip install -e ".[dev]"

etlguard validate src/etlguard/examples/pipelines/customers_clean.yaml   # passes
etlguard validate src/etlguard/examples/pipelines/customers.yaml         # fails on purpose, exit 1
etlguard profile src/etlguard/examples/data/customers_messy.csv
etlguard validate src/etlguard/examples/pipelines/customers.yaml --json   # for CI
```

Each run writes a JSON summary and a rejects file (CSV and JSON) to `reports/`. On the messy sample you get:

| Read | Accepted | Rejected | Duplicates dropped |
|---:|---:|---:|---:|
| 8 | 4 | 3 | 1 |

That's a bad email, a bad date and an end date before the start date. That's well over the 5% reject limit, so the batch stops before anything is loaded.

To start your own: `etlguard init my-pipeline`. Wheels are on the [releases page](https://github.com/theraghavraman/etl-validation-toolkit/releases). It isn't on PyPI.

## A pipeline file

```yaml
pipeline: customers_daily
source:
  type: csv
  path: customers.csv
model: etlguard.examples.models:Customer
cleaning:
  trim: true
  date_columns: [signup_date, end_date]
  number_columns: [credit_limit]
  lowercase: [email, status]
  uppercase: [customer_id]
checks:
  unique: [customer_id]
  max_null_pct: {email: 0.1}
  expected_row_count: {min: 1, max: 100000}
target:
  table: customers
  mode: upsert
  key: [customer_id]
policy:
  fail_if_reject_rate_above: 0.05
output:
  directory: reports
```

Paths are relative to the YAML file. To use your own contract, point `model` at your own Pydantic class (`your_package.models:YourModel`). Every option is in [docs/configuration.md](docs/configuration.md).

## Loading into MySQL

```bash
docker compose -f docker/compose.yml up -d --wait mysql
export ETLGUARD_DATABASE_URL='mysql+pymysql://etlguard:etlguard_local_only@127.0.0.1:3307/etlguard'
etlguard init-db
etlguard run src/etlguard/examples/pipelines/customers_clean.yaml
```

| Mode | What it does |
|---|---|
| `append` | Inserts every accepted row |
| `truncate_insert` | Replaces the table in one transaction. Refuses empty or partly rejected feeds by default |
| `upsert` | Inserts new keys, updates existing ones |
| `scd2` | Keeps history with `effective_from`, `effective_to` and `is_current` |

Loads go through a staging table. If the source and target row counts don't match, the load is rolled back. The data, the audit row and the batch record are committed together.

If a scheduled job might retry, give it a fixed batch id. Re-running the same batch returns the earlier result instead of loading twice. Re-running it with different input is refused.

```bash
etlguard run path/to/pipeline.yaml --batch-id 11111111-1111-4111-8111-111111111111
etlguard batch-status 11111111-1111-4111-8111-111111111111
```

Before anything is written, values MySQL would round, cut short or reject are refused with the column and source row named. Time-zone-aware datetimes are stored in UTC, and business keys are compared using the database's own collation, so `c001` and `C001` can't silently overwrite each other.

Tables must be InnoDB. Writers to the same target take an advisory lock, and load connections use READ COMMITTED to avoid gap-lock deadlocks.

## From Python

```python
from etlguard import Pipeline

result = Pipeline.from_yaml("src/etlguard/examples/pipelines/customers_clean.yaml").run(dry_run=True)
print(result.rows_valid, result.rows_rejected)
```

## Development

```bash
ruff check .
mypy src/etlguard
pytest -q --cov=etlguard
```

The MySQL tests run only when `ETLGUARD_TEST_MYSQL_URL` is set. CI sets up MySQL and runs them on 8.0 and 8.4. The browser demo uses the same validation code through Pyodide, with SQLite in memory. You can run it locally with `python3 scripts/serve_demo.py`. Source downloads also include launchers in `launchers/`: `etlguard-demo.command` for macOS, `etlguard-demo.cmd` for Windows and `etlguard-demo.sh` for Linux.

If you're reading the code, start with [pipeline.py](src/etlguard/pipeline.py), the [MySQL loader](src/etlguard/loaders/mysql.py) and [design-decisions.md](docs/design-decisions.md). The full walkthrough is in the [user guide](docs/USER_GUIDE.md).

## When to use something else

ETLGuard validates a file or API feed and loads it into MySQL in the same run. If you only need one of those halves, or a different place to run checks, these tools are more established.

| If you need | Use | Why |
| --- | --- | --- |
| Checks on data already in a warehouse, Spark or a database, with generated data docs | [Great Expectations](https://greatexpectations.io) | It runs against many backends and has a large library of expectations; ETLGuard checks a feed before it is loaded |
| Schema checks on pandas or Polars DataFrames inside your own code | [Pandera](https://pandera.readthedocs.io) | It validates DataFrames in place, including statistical checks; ETLGuard validates record by record with Pydantic |
| Tests on models you build in the warehouse | [dbt data tests](https://docs.getdbt.com/docs/build/data-tests) | They run where the transformation runs |
| Loading many sources without writing a model per feed | [dlt](https://dlthub.com) or [Airbyte](https://airbyte.com) | They ship connectors and infer schemas; ETLGuard needs a Pydantic contract per feed |

ETLGuard fits when a feed arrives as a file or API response, every rejected row needs a reason someone can act on, and the load into MySQL (with reconciliation, retries and SCD2 history) should happen only if the batch passes.

## Limits

CSVs are read as a stream, but the accepted rows and dataset-level checks stay in memory. That's fine for normal batch files but not for huge ones. The browser demo only takes CSV (up to 5 MB) and forgets everything when you close it.

MIT. See [CHANGELOG.md](CHANGELOG.md) for what changed in each version.
