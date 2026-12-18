"""Quick per-column quality profile for ad-hoc feed triage (CSV or Excel)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from etlguard.cleaning import AmbiguousDateError, date_iso, decimal_number
from etlguard.config import CleaningSettings

BLANK = {"", "na", "n/a", "null", "-"}


def _read(path: Path, encoding: str, delimiter: str, sheet: str | int) -> pd.DataFrame:
    if path.suffix.lower() in {".xlsx", ".xlsm"}:
        frame = pd.read_excel(path, sheet_name=sheet, dtype=str, keep_default_na=False,
                              na_filter=False, engine="openpyxl")
    else:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False, encoding=encoding,
                            sep=delimiter)
    if len(frame.columns) != len({str(column) for column in frame.columns}):
        raise ValueError("Duplicate column headers are not allowed")
    return frame


def _date_or_none(value: str, formats: list[str]) -> str | None:
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _is_ambiguous(value: str, formats: list[str]) -> bool:
    """True when two formats read the value as different days, e.g. ``03/04/2026``."""
    try:
        date_iso(value, formats, reject_ambiguous=True)
    except AmbiguousDateError:
        return True
    return False


def profile_file(
    path: str | Path,
    encoding: str = "utf-8-sig",
    delimiter: str = ",",
    sheet: str | int = 0,
) -> list[dict[str, Any]]:
    """Profile every column: inferred type, nulls, distinct values, range and top value.

    Types are ``number`` (every value parses as a number, currency and thousands
    separators allowed), ``date`` (every value matches a default date format) or
    ``string``. Use the result to decide cleaning rules before writing a pipeline.

    For date columns, ``ambiguous_dates`` counts values such as ``03/04/2026`` that
    two default formats read as different days. A pipeline rejects those rows as
    ``ambiguous_date`` unless ``date_formats`` lists only the format the feed uses.
    """
    frame = _read(Path(path), encoding, delimiter, sheet)
    formats = CleaningSettings().date_formats
    profiles = []
    for column in frame.columns:
        series = frame[column].astype("string").str.strip()
        series = series.mask(series.str.casefold().isin(BLANK))
        nonnull = series.dropna()
        values = [str(value) for value in nonnull]
        numbers = [decimal_number(value) for value in values]
        ambiguous = 0
        dates = [_date_or_none(value, formats) for value in values]
        if values and all(not isinstance(number, str) for number in numbers):
            inferred = "number"
            ordered: list[Any] = [float(number) for number in numbers]
        elif values and all(day is not None for day in dates):
            inferred = "date"
            ordered = list(dates)
            ambiguous = sum(_is_ambiguous(value, formats) for value in values)
        else:
            inferred = "string"
            ordered = values
        top = nonnull.value_counts()
        profiles.append({
            "column": str(column),
            "inferred_type": inferred,
            "rows": int(len(series)),
            "null_pct": round(float(series.isna().mean()), 4) if len(series) else 0.0,
            "distinct": int(nonnull.nunique()),
            "min": min(ordered) if ordered else None,
            "max": max(ordered) if ordered else None,
            "top_value": str(top.index[0]) if len(top) else None,
            "top_count": int(top.iloc[0]) if len(top) else 0,
            "max_length": max((len(value) for value in values), default=0),
            "ambiguous_dates": ambiguous,
        })
    return profiles


def profile_csv(path: str | Path, encoding: str = "utf-8-sig") -> list[dict[str, Any]]:
    """Backward-compatible 0.1.x entry point."""
    return profile_file(path, encoding=encoding)
