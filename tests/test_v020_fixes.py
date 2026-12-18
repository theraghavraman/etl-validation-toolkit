"""Regressions for the 0.2.0 fixes: ambiguous dates, storage safety, keys and time zones."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import MetaData, Table, create_engine, select
from sqlalchemy.dialects.mysql import dialect as mysql_dialect
from sqlalchemy.schema import CreateTable

from etlguard.checks import DatasetChecker
from etlguard.cleaning import AmbiguousDateError, Cleaner, CleaningError, date_iso
from etlguard.config import ChecksSettings, CleaningSettings, SourceSettings, TargetSettings
from etlguard.core import ValidationEngine
from etlguard.examples.models import Customer
from etlguard.loaders.mysql import MysqlLoader, build_tables, to_utc_naive
from etlguard.rejects import reject
from etlguard.sources.base import Lineage
from etlguard.validation import Candidate

FORMATS = CleaningSettings().date_formats


class Reading(BaseModel):
    sensor: str = Field(max_length=10)
    value: float
    taken_at: datetime
    note: str | None = None


def reading(number: int = 2, **overrides):
    data = {"sensor": "S1", "value": 21.5,
            "taken_at": datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc), **overrides}
    item = Reading.model_validate(data)
    return Candidate(item.model_dump(mode="python"), {}, {},
                     Lineage("synthetic", number, datetime.now(timezone.utc), "b"))


@pytest.fixture
def sqlite_loader():
    engine = create_engine("sqlite:///:memory:")
    try:
        yield MysqlLoader(engine=engine)
    finally:
        engine.dispose()


def table_rows(engine, name):
    table = Table(name, MetaData(), autoload_with=engine)
    with engine.connect() as conn:
        return conn.execute(select(table)).mappings().all()


# Ambiguous dates -----------------------------------------------------------------

def test_ambiguous_date_is_refused_not_guessed():
    with pytest.raises(AmbiguousDateError, match="2026-04-03.*2026-03-04"):
        date_iso("03/04/2026", FORMATS, reject_ambiguous=True)


def test_dates_every_format_agrees_on_are_kept():
    assert date_iso("02/02/2026", FORMATS, reject_ambiguous=True) == "2026-02-02"
    assert date_iso("13/01/2025", FORMATS, reject_ambiguous=True) == "2025-01-13"
    assert date_iso("01/13/2025", FORMATS, reject_ambiguous=True) == "2025-01-13"


def test_first_match_mode_keeps_the_old_behaviour():
    cleaner = Cleaner(CleaningSettings(date_columns=["d"], ambiguous_dates="first_match"))
    assert cleaner.clean({"d": "03/04/2026"}) == {"d": "2026-04-03"}


def test_ambiguous_date_rejects_the_row_against_its_column(record_factory, customer_raw):
    core = ValidationEngine(
        Customer, CleaningSettings(date_columns=["signup_date"]), ChecksSettings(),
    ).run([record_factory({**customer_raw, "signup_date": "03/04/2026"})])
    assert core.rows_rejected == 1
    assert core.rejects[0].field == "signup_date"
    assert core.rejects[0].error_type == "ambiguous_date"
    assert core.rejects[0].raw_value == "03/04/2026"


def test_column_collision_names_the_column():
    with pytest.raises(CleaningError) as caught:
        Cleaner(CleaningSettings()).clean({"Customer ID": "a", "customer_id": "b"})
    assert caught.value.field == "customer_id"


# Source settings that used to be ignored ---------------------------------------------

def test_csv_refuses_excel_only_settings():
    with pytest.raises(ValidationError, match="only to Excel"):
        SourceSettings(type="csv", path="a.csv", skip_rows=2)
    with pytest.raises(ValidationError, match="only to Excel"):
        SourceSettings(type="csv", path="a.csv", sheet="Data")
    with pytest.raises(ValidationError, match="only to CSV"):
        SourceSettings(type="excel", path="a.xlsx", delimiter=";")


# Dataset checks and reject reports ---------------------------------------------------

def test_missing_optional_unique_key_is_not_a_duplicate():
    class Contact(BaseModel):
        name: str
        email: str | None = None

    def item(number, email):
        data = Contact(name=f"n{number}", email=email).model_dump()
        return Candidate(data, data, data, Lineage("s", number, datetime.now(timezone.utc), "b"))

    checker = DatasetChecker(ChecksSettings(unique=["email"]), Path("."))
    valid, rejected = checker.filter_candidates(
        [item(2, None), item(3, None), item(4, "a@x.io"), item(5, "a@x.io")]
    )
    assert [c.lineage.source_row_number for c in valid] == [2, 3, 4]
    assert [r.source_row_number for r in rejected] == [5]


def test_composite_key_reject_shows_every_part():
    row = reject("b", 3, "region,customer_id", "unique", "duplicate",
                 {"Region": "EU", "Customer ID": "C001"}, {})
    assert row.raw_value == "EU,C001"


# MySQL storage safety (SQLite stands in; tests/test_mysql_integration.py runs MySQL 8) --

def test_float_fields_become_double_not_single_precision_float():
    target, _ = build_tables(Reading, TargetSettings(table="readings"))
    assert "value DOUBLE NOT NULL" in str(CreateTable(target).compile(dialect=mysql_dialect()))


def test_aware_datetimes_are_stored_as_utc(sqlite_loader):
    india = timezone(timedelta(hours=5, minutes=30))
    sqlite_loader.load([reading(taken_at=datetime(2026, 1, 1, 10, 0, tzinfo=india))],
                       str(uuid4()), Reading, TargetSettings(table="readings_tz"))
    stored = table_rows(sqlite_loader.engine, "readings_tz")[0]["taken_at"]
    assert stored == datetime(2026, 1, 1, 4, 30)
    assert to_utc_naive(datetime(2026, 1, 1)) == datetime(2026, 1, 1)


def test_too_long_text_is_refused_before_anything_is_written(sqlite_loader):
    target = TargetSettings(table="readings_text")
    with pytest.raises(ValueError, match=r"note \(source row 7\) has 300 characters"):
        sqlite_loader.load([reading(), reading(7, note="x" * 300)], str(uuid4()), Reading, target)
    assert table_rows(sqlite_loader.engine, "readings_text") == []


def test_non_finite_floats_are_refused(sqlite_loader):
    with pytest.raises(ValueError, match="Non-finite"):
        sqlite_loader.load([reading(value=float("inf"))], str(uuid4()), Reading,
                           TargetSettings(table="readings_inf"))


def test_decimal_error_names_the_source_row(sqlite_loader):
    item = Customer.model_validate({
        "customer_id": "C001", "full_name": "Alice Doe", "signup_date": date(2026, 1, 1),
        "status": "active", "credit_limit": Decimal("10.00"),
    }).model_dump(mode="python")
    item["credit_limit"] = Decimal("10.001")
    candidate = Candidate(item, {}, {}, Lineage("s", 9, datetime.now(timezone.utc), "b"))
    with pytest.raises(ValueError, match=r"credit_limit \(source row 9\)"):
        sqlite_loader.load([candidate], str(uuid4()), Customer, TargetSettings(table="dec_rows"))


def test_scd2_versions_from_one_batch_share_a_timestamp(sqlite_loader):
    target = TargetSettings(table="readings_scd2", mode="scd2", key=["sensor"])
    sqlite_loader.load([reading(2, sensor="S1"), reading(3, sensor="S2")],
                       str(uuid4()), Reading, target)
    stamps = {row["effective_from"] for row in table_rows(sqlite_loader.engine, "readings_scd2")}
    assert len(stamps) == 1


# CLI and profile additions ------------------------------------------------------------

def test_validate_json_output_is_machine_readable(example_dir):
    import json

    from typer.testing import CliRunner

    from etlguard.cli import app

    runner = CliRunner()
    passing = runner.invoke(app, ["validate", "--json",
                                  str(example_dir / "pipelines" / "customers_clean.yaml")])
    assert passing.exit_code == 0
    assert json.loads(passing.stdout)["status"] == "dry_run"
    failing = runner.invoke(app, ["validate", "--json",
                                  str(example_dir / "pipelines" / "customers.yaml")])
    summary = json.loads(failing.stdout)
    assert failing.exit_code == 1
    assert (summary["rows_read"], summary["rows_valid"], summary["rows_rejected"],
            summary["duplicates_dropped"]) == (8, 4, 3, 1)


def test_validate_json_reports_config_errors(tmp_path):
    import json

    from typer.testing import CliRunner

    from etlguard.cli import app

    bad = tmp_path / "bad.yaml"
    bad.write_text("pipeline: x\n", encoding="utf-8")
    result = CliRunner().invoke(app, ["validate", "--json", str(bad)])
    assert result.exit_code == 2
    assert json.loads(result.stdout)["status"] == "config_error"


def test_profile_infers_dates_numbers_and_reads_excel(tmp_path, example_dir):
    from etlguard.profile import profile_file

    feed = tmp_path / "feed.csv"
    feed.write_text("id;joined;amount\nA;2025-01-05;$1,200.50\nB;13/01/2025;(30)\nB;;NA\n",
                    encoding="utf-8")
    by_column = {entry["column"]: entry for entry in profile_file(feed, delimiter=";")}
    assert by_column["joined"]["inferred_type"] == "date"
    assert (by_column["joined"]["min"], by_column["joined"]["max"]) == ("2025-01-05", "2025-01-13")
    assert by_column["amount"]["inferred_type"] == "number"
    assert (by_column["amount"]["min"], by_column["amount"]["max"]) == (-30.0, 1200.5)
    assert (by_column["id"]["top_value"], by_column["id"]["top_count"]) == ("B", 2)
    assert by_column["amount"]["null_pct"] == round(1 / 3, 4)

    excel = profile_file(example_dir / "data" / "customers_messy.xlsx")
    assert excel[0]["column"] == "Customer ID"
    assert max(entry["max_length"] for entry in excel) > 0


def test_profile_cli_json(tmp_path):
    import json

    from typer.testing import CliRunner

    from etlguard.cli import app

    feed = tmp_path / "feed.csv"
    feed.write_text("a,b\n1,x\n2,y\n", encoding="utf-8")
    result = CliRunner().invoke(app, ["profile", "--json", str(feed)])
    assert result.exit_code == 0
    assert json.loads(result.stdout)[0]["inferred_type"] == "number"


def test_profile_counts_ambiguous_dates_and_warns(tmp_path):
    from typer.testing import CliRunner

    from etlguard.cli import app
    from etlguard.profile import profile_file

    feed = tmp_path / "feed.csv"
    feed.write_text("joined,amount\n03/04/2026,\"1,200\"\n13/04/2026,5\n02/02/2026,7\n",
                    encoding="utf-8")
    by_column = {entry["column"]: entry for entry in profile_file(feed)}
    # 03/04 reads as two days; 13/04 and 02/02 each have only one reading.
    assert by_column["joined"]["ambiguous_dates"] == 1
    assert by_column["amount"]["ambiguous_dates"] == 0
    result = CliRunner().invoke(app, ["profile", str(feed)], env={"COLUMNS": "160"})
    assert result.exit_code == 0
    assert "ambiguous_date" in result.output
    # Whole numbers show without a trailing .0 in the table; JSON keeps the number.
    assert "1200.0" not in result.output and "1200" in result.output
