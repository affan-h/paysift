"""Read an uploaded CSV or Excel file. Used by the web app and the API."""

from __future__ import annotations

import io

import pandas as pd


def read_table(name: str, data: bytes) -> pd.DataFrame:
    """Everything is read as text, so invoice '00042' keeps its zeros. Raises ValueError if unreadable."""
    if name.lower().endswith((".xlsx", ".xls")):
        try:
            return pd.read_excel(io.BytesIO(data), dtype=str)
        except Exception as error:
            raise ValueError(f"not a readable Excel file ({error})") from error
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    header = text.split("\n", 1)[0]
    separator = max([",", ";", "\t", "|"], key=header.count)
    try:
        return pd.read_csv(io.StringIO(text), dtype=str, sep=separator)
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as error:
        raise ValueError(f"not a readable CSV file ({error})") from error
