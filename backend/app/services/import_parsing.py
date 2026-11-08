"""Stage 1-3 of the import pipeline (`docs/import.md`): detect the
file format, parse OFX/CSV into `RawTxn` rows, then normalise the
description for fingerprinting and payee matching. Dedup (stage 4) lives in
`import_dedup.py`; orchestration + the draft store live in `imports.py`.
"""

import csv
import hashlib
import html
import io
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date as date_type
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from io import BytesIO
from typing import Literal
from uuid import UUID

from charset_normalizer import from_bytes
from ofxtools.Parser import OFXTree

from app.core.errors import UnprocessableError
from app.core.money import parse_centimes
from app.schemas.imports import CsvMapping

ImportFormat = Literal["OFX", "CSV"]


@dataclass
class RawTxn:
    date: date_type
    amount: int  # signed integer centimes, inflow positive
    raw_description: str
    external_id: str | None = None
    row_id: str = ""
    # filled in by `normalise()` during classification
    normalised_desc: str = field(default="")
    payee_candidate: str = field(default="")


def detect_format(raw: bytes) -> ImportFormat:
    head = raw[:4096].lstrip()
    if head.startswith(b"OFXHEADER") or b"<OFX>" in head[:2048]:
        return "OFX"
    return "CSV"


def _decimal_to_centimes(value: Decimal) -> int:
    return int((value * 100).to_integral_value(rounding=ROUND_HALF_UP))


def parse_ofx(raw: bytes) -> list[RawTxn]:
    """Strict parse via ofxtools, falling back to a lenient scan of the
    `<STMTTRN>` blocks when the bank's file violates the OFX spec.

    Real French bank exports are routinely non-conformant in ways that have
    nothing to do with the data we need — BoursoBank alone ships a 32-char
    `BANKID` (max is 9), `CHECKINGS` instead of `CHECKING`, and `AVAILBAL`
    children out of spec order. ofxtools validates the whole document, so any
    one of those aborts the parse of an otherwise perfectly readable
    statement. Rather than sanitise each quirk (an unwinnable game against
    every bank), fall back to reading only the five fields the pipeline
    actually consumes. The strict path stays first: it handles SGML v1,
    encodings and typing properly whenever the file is well-formed.
    """
    try:
        tree = OFXTree()
        tree.parse(BytesIO(raw))
        ofx = tree.convert()
    except Exception as exc:  # ofxtools raises a variety of internal errors
        rows = _parse_ofx_lenient(raw)
        if not rows:
            raise UnprocessableError(f"Could not parse OFX file: {exc}") from exc
        return rows

    rows = []
    for stmt in ofx.statements:
        for txn in stmt.transactions:
            amount = _decimal_to_centimes(txn.trnamt)
            if amount == 0:
                continue
            description = " ".join(
                part.strip() for part in (txn.name, txn.memo) if part and part.strip()
            )
            rows.append(
                RawTxn(
                    date=txn.dtposted.date(),
                    amount=amount,
                    raw_description=description or "(sans libellé)",
                    external_id=txn.fitid or None,
                )
            )
    return rows


_STMTTRN_RE = re.compile(r"<STMTTRN>(.*?)</STMTTRN>", re.IGNORECASE | re.DOTALL)


def _ofx_tag(block: str, tag: str) -> str:
    """Read one tag's value from an OFX element. Handles both XML (`<T>v</T>`)
    and the SGML v1 dialect where the value simply runs to the next tag or
    end of line (`<T>v`)."""
    match = re.search(rf"<{tag}>([^<\r\n]*)", block, re.IGNORECASE)
    return html.unescape(match.group(1)).strip() if match else ""


def _parse_ofx_datetime(value: str) -> date_type | None:
    """OFX dates are `YYYYMMDD` optionally followed by `HHMMSS`, `.milli` and
    a `[-5:EST]` timezone. Only the calendar day matters here."""
    digits = re.match(r"(\d{8})", value)
    if digits is None:
        return None
    try:
        return date_type(
            int(digits.group(1)[0:4]), int(digits.group(1)[4:6]), int(digits.group(1)[6:8])
        )
    except ValueError:
        return None


def _parse_ofx_lenient(raw: bytes) -> list[RawTxn]:
    text = _decode(raw)
    rows: list[RawTxn] = []
    for block in _STMTTRN_RE.findall(text):
        txn_date = _parse_ofx_datetime(_ofx_tag(block, "DTPOSTED"))
        if txn_date is None:
            continue
        try:
            amount = _decimal_to_centimes(Decimal(_ofx_tag(block, "TRNAMT")))
        except (InvalidOperation, ValueError):
            continue
        if amount == 0:
            continue
        description = " ".join(
            part for part in (_ofx_tag(block, "NAME"), _ofx_tag(block, "MEMO")) if part
        )
        rows.append(
            RawTxn(
                date=txn_date,
                amount=amount,
                raw_description=description or "(sans libellé)",
                external_id=_ofx_tag(block, "FITID") or None,
            )
        )
    return rows


def _decode(raw: bytes) -> str:
    match = from_bytes(raw).best()
    text = raw.decode("utf-8", errors="replace") if match is None else str(match)
    return text.lstrip("﻿")


def _sniff_delimiter(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=";,\t").delimiter
    except csv.Error:
        return ";"


# --- Column auto-detection -------------------------------------------------
#
# Banks name the same column a dozen ways (BoursoBank: `dateOp`/`label`/
# `amount`; Crédit Agricole: `Date`/`Libellé`/`Débit euros`). Rather than
# make the user hand-type a mapping that a header row already states, match
# the headers against known aliases and sniff the date format off the data.
# The client still sees and can override the result (`POST /imports/inspect`).

_DATE_ALIASES = (
    "dateop",
    "dateoperation",
    "datedoperation",
    "datecomptable",
    "datecomptabilisation",
    "datetransaction",
    "date",
    "dateval",
    "datevaleur",
    "datedevaleur",
)
_DESCRIPTION_ALIASES = (
    "label",
    "libelle",
    "libelleoperation",
    "libelledeloperation",
    "libellesimplifie",
    "description",
    "natureoperation",
    "naturedeloperation",
    "nature",
    "intitule",
    "motif",
    "communication",
    "details",
)
_AMOUNT_ALIASES = (
    "amount",
    "montant",
    "montanteur",
    "montanteuro",
    "montanteneuros",
    "montantoperation",
    "montantdeloperation",
)
_DEBIT_ALIASES = ("debit", "debiteur", "debiteuros", "depense", "retrait", "sortie")
_CREDIT_ALIASES = ("credit", "crediteur", "crediteuros", "recette", "depot", "entree")

# `%m/%d` is deliberately absent: this is a French-first app, and an ambiguous
# `03/04/2026` must read as 3 April, not 4 March.
_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%Y%m%d")


def _normalise_header(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _strip_accents(header).lower())


def _find_column(headers: list[str], aliases: tuple[str, ...]) -> str | None:
    """First header (in alias-preference order) whose normalised form matches."""
    by_normalised: dict[str, str] = {}
    for header in headers:
        by_normalised.setdefault(_normalise_header(header), header)
    for alias in aliases:
        if alias in by_normalised:
            return by_normalised[alias]
    return None


def _detect_date_format(values: list[str]) -> str:
    samples = [v.strip() for v in values if v.strip()][:20]
    if not samples:
        return "%d/%m/%Y"
    for fmt in _DATE_FORMATS:
        if all(_parses_as(sample, fmt) for sample in samples):
            return fmt
    return "%d/%m/%Y"


def _parses_as(value: str, fmt: str) -> bool:
    try:
        time.strptime(value, fmt)
    except ValueError:
        return False
    return True


@dataclass
class CsvLayout:
    delimiter: str
    headers: list[str]
    sample_rows: list[list[str]]
    # `None` when no amount column could be recognised — the caller (UI) then
    # asks the user to map the columns by hand against `headers`.
    mapping: CsvMapping | None


def inspect_csv(raw: bytes, *, sample_size: int = 5) -> CsvLayout:
    """Read the header row and a few data rows, and infer the column mapping."""
    text = _decode(raw)
    delimiter = _sniff_delimiter(text[:4096])
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        headers = [h.strip() for h in next(reader)]
    except StopIteration as exc:
        raise UnprocessableError("CSV file has no header row.") from exc

    records = [row for _, row in zip(range(sample_size), reader, strict=False) if any(row)]
    sample_rows = [[(row[i] if i < len(row) else "") for i in range(len(headers))] for row in records]

    date_column = _find_column(headers, _DATE_ALIASES)
    description_column = _find_column(headers, _DESCRIPTION_ALIASES)
    amount_column = _find_column(headers, _AMOUNT_ALIASES)
    debit_column = _find_column(headers, _DEBIT_ALIASES)
    credit_column = _find_column(headers, _CREDIT_ALIASES)

    # A debit/credit *pair* is unambiguous; a lone signed column is the other
    # common shape. Never mix the two — that would double-count a row.
    if debit_column and credit_column:
        amount_column = None
    elif amount_column:
        debit_column = credit_column = None

    date_values = []
    if date_column and date_column in headers:
        index = headers.index(date_column)
        date_values = [row[index] for row in sample_rows]

    mapping = None
    if date_column and (amount_column or debit_column or credit_column):
        mapping = CsvMapping(
            date_column=date_column,
            date_format=_detect_date_format(date_values),
            description_columns=[description_column] if description_column else [],
            amount_column=amount_column,
            debit_column=debit_column,
            credit_column=credit_column,
            delimiter=delimiter,
        )
    return CsvLayout(
        delimiter=delimiter, headers=headers, sample_rows=sample_rows, mapping=mapping
    )


def parse_csv(raw: bytes, mapping: CsvMapping | None = None) -> list[RawTxn]:
    """Parse a CSV into raw rows. With no `mapping`, the columns are
    auto-detected from the header row."""
    text = _decode(raw)
    if mapping is None:
        layout = inspect_csv(raw)
        if layout.mapping is None:
            raise UnprocessableError(
                "Could not recognise the date and amount columns automatically. "
                "Map them by hand. Available columns: "
                + ", ".join(repr(h) for h in layout.headers)
                + ".",
                details={"headers": layout.headers},
            )
        mapping = layout.mapping

    delimiter = mapping.delimiter or _sniff_delimiter(text[:4096])
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if reader.fieldnames is None:
        raise UnprocessableError("CSV file has no header row.")

    _check_columns_exist(mapping, [f.strip() for f in reader.fieldnames])

    rows: list[RawTxn] = []
    for line_no, record in enumerate(reader, start=2):
        row = _row_from_record({(k or "").strip(): v for k, v in record.items()}, mapping, line_no)
        if row is not None:
            rows.append(row)
    return rows


def _check_columns_exist(mapping: CsvMapping, headers: list[str]) -> None:
    """Fail loudly on a mapping that doesn't match the file. Without this a
    wrong column name silently yields zero rows and a baffling "no
    transactions found"."""
    required = [("date", mapping.date_column)]
    if mapping.amount_column:
        required.append(("montant", mapping.amount_column))
    else:
        if mapping.debit_column:
            required.append(("débit", mapping.debit_column))
        if mapping.credit_column:
            required.append(("crédit", mapping.credit_column))
    required += [("libellé", col) for col in mapping.description_columns if col]

    missing = [f"{label} -> {column!r}" for label, column in required if column not in headers]
    if missing:
        raise UnprocessableError(
            "Column mapping doesn't match the file. Missing: "
            + ", ".join(missing)
            + ". Available columns: "
            + ", ".join(repr(h) for h in headers)
            + ".",
            details={"headers": headers},
        )


def _row_from_record(record: dict[str, str], mapping: CsvMapping, line_no: int) -> RawTxn | None:
    date_str = (record.get(mapping.date_column) or "").strip()
    if not date_str:
        return None
    try:
        parsed = time.strptime(date_str, mapping.date_format)
        txn_date = date_type(parsed.tm_year, parsed.tm_mon, parsed.tm_mday)
    except ValueError as exc:
        raise UnprocessableError(
            f"Row {line_no}: invalid date {date_str!r} (expected format {mapping.date_format!r}).",
            details={"row": line_no},
        ) from exc

    try:
        amount = _amount_from_record(record, mapping)
    except ValueError as exc:
        raise UnprocessableError(
            f"Row {line_no}: {exc}", details={"row": line_no}
        ) from exc

    if amount == 0:
        return None

    description = " ".join(
        (record.get(col) or "").strip() for col in mapping.description_columns if col
    ).strip()

    return RawTxn(date=txn_date, amount=amount, raw_description=description or "(sans libellé)")


def _amount_from_record(record: dict[str, str], mapping: CsvMapping) -> int:
    if mapping.amount_column:
        text = (record.get(mapping.amount_column) or "").strip()
        return parse_centimes(text) if text else 0

    debit = (record.get(mapping.debit_column) if mapping.debit_column else None) or ""
    credit = (record.get(mapping.credit_column) if mapping.credit_column else None) or ""
    debit, credit = debit.strip(), credit.strip()
    if credit:
        return abs(parse_centimes(credit))
    if debit:
        return -abs(parse_centimes(debit))
    return 0


_NATURE_PREFIXES = ("CB", "PRLV", "VIR", "PAIEMENT", "ACHAT", "RETRAIT", "CHEQUE", "CHQ")
_DATE_TOKEN_RE = re.compile(r"\b\d{1,2}[/\-]\d{1,2}(?:[/\-]\d{2,4})?\b")
_DIGIT_RUN_RE = re.compile(r"\b\d{2,}\b")
_WHITESPACE_RE = re.compile(r"\s+")


def _strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def normalise(raw_description: str) -> tuple[str, str]:
    """Returns `(normalised_desc, payee_candidate)` per doc §5: uppercase,
    strip accents, collapse whitespace, drop volatile digit runs/dates.
    `payee_candidate` additionally drops the leading nature prefix."""
    text = _strip_accents(raw_description).upper()
    text = _DATE_TOKEN_RE.sub(" ", text)
    text = _DIGIT_RUN_RE.sub(" ", text)
    normalised = _WHITESPACE_RE.sub(" ", text).strip()

    payee_candidate = normalised
    for prefix in _NATURE_PREFIXES:
        if payee_candidate.startswith(prefix + " "):
            payee_candidate = payee_candidate[len(prefix) :].strip()
            break

    return normalised, payee_candidate


def fingerprint(account_id: UUID, iso_date: str, amount: int, normalised_desc: str) -> str:
    payload = f"{account_id}|{iso_date}|{amount}|{normalised_desc}"
    return hashlib.sha256(payload.encode()).hexdigest()
