"""Ensure the browser's SQLite demonstration uses the production validation core."""

import json
import csv
import io

import pytest

from etlguard.browser_demo import validate_csv
from etlguard.config import SourceSettings
from etlguard.sources.csv import CsvSource


def test_browser_customer_feed_and_sqlite(example_dir):
    text = (example_dir / "data" / "customers_messy.csv").read_text()
    result = json.loads(validate_csv(text, "Customer"))
    assert (result["rows_read"], result["rows_valid"], result["rows_rejected"]) == (8, 4, 3)
    assert result["rows_loaded_sqlite"] == result["rows_valid"]
    assert len(result["rejected_rows"]) == 3
    assert "raw_row_json" in result["rejects_csv"]


def test_browser_transaction_debit_rule(example_dir):
    text = (example_dir / "data" / "transactions_messy.csv").read_text()
    result = json.loads(validate_csv(text, "Transaction"))
    assert result["rows_valid"] == 3
    assert result["rows_rejected"] == 2
    assert result["duplicates_dropped"] == 1


def test_browser_invalid_csv_headers():
    with pytest.raises(ValueError, match="header"):
        validate_csv("", "Customer")
    with pytest.raises(ValueError, match="Unknown"):
        validate_csv("data\n", "Unknown")
    with pytest.raises(ValueError, match="CSV row 2 has 3 fields; its header has 2"):
        validate_csv("customer_id,full_name\nC001,Alice,extra\n", "Customer")
    with pytest.raises(ValueError, match="CSV row 2 has 1 fields; its header has 2"):
        validate_csv("customer_id,full_name\nC001\n", "Customer")
    with pytest.raises(ValueError, match="Duplicate"):
        validate_csv("customer_id,customer_id\nC001,C002\n", "Customer")
    with pytest.raises(ValueError, match="header"):
        validate_csv("customer_id,\nC001,Alice\n", "Customer")


def test_browser_reject_download_escapes_formulas_but_preserves_json(example_dir):
    text = (example_dir / "data" / "customers_messy.csv").read_text()
    text = text.replace("bad-at-email", "=1+1")
    result = json.loads(validate_csv(text, "Customer"))
    raw = next(row for row in result["rejected_rows"] if row["field"] == "email")
    exported = next(row for row in csv.DictReader(io.StringIO(result["rejects_csv"]))
                    if row["field"] == "email")
    assert raw["raw_value"] == "=1+1"
    assert exported["raw_value"] == "'=1+1"


def test_browser_counts_blank_records_and_preserves_multiline_cells(example_dir):
    text = (example_dir / "data" / "customers_clean.csv").read_text()
    text = text.replace("Amina Khan", '"Amina\nKhan"') + "\n"
    result = json.loads(validate_csv(text))
    assert (result["rows_read"], result["rows_valid"], result["rows_rejected"]) == (4, 3, 1)
    assert result["valid_rows"][0]["full_name"] == "Amina\nKhan"
    assert {row["source_row_number"] for row in result["rejected_rows"]} == {5}


CUSTOMER_HEADER = "customer_id,full_name,email,signup_date,end_date,status,credit_limit\n"
# The quoted multiline name makes physical line numbers differ from logical record numbers.
CUSTOMER_VALID = '"C101","Amina\nKhan",amina@example.com,2026-01-01,,active,1200.00\n'


@pytest.mark.parametrize(("bad_record", "found"), [
    ("C102,Rohan Das,rohan@example.com,2026-01-02,,active\n", 6),
    ("C102,Rohan Das,rohan@example.com,2026-01-02,,active,500.00,EXTRA\n", 8),
])
def test_browser_field_count_error_matches_cli(tmp_path, bad_record, found):
    text = CUSTOMER_HEADER + CUSTOMER_VALID + bad_record
    expected = f"CSV row 3 has {found} fields; its header has 7"
    # The whole upload fails: no JSON payload, so no partial valid rows are exposed.
    with pytest.raises(ValueError) as browser_error:
        validate_csv(text, "Customer")
    assert expected in str(browser_error.value)

    path = tmp_path / "customers.csv"
    path.write_text(text, newline="")
    with pytest.raises(ValueError) as cli_error:
        list(CsvSource(SourceSettings(type="csv", path=path.name), tmp_path).read("b"))
    assert str(cli_error.value) == expected


def test_browser_valid_customer_csv_still_loads_sqlite():
    result = json.loads(validate_csv(CUSTOMER_HEADER + CUSTOMER_VALID, "Customer"))
    assert (result["rows_read"], result["rows_valid"], result["rows_loaded_sqlite"]) == (1, 1, 1)
    assert result["valid_rows"][0]["full_name"] == "Amina\nKhan"
