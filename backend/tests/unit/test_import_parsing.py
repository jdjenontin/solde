from datetime import date
from uuid import uuid4

import pytest

from app.core.errors import UnprocessableError
from app.schemas.imports import CsvMapping
from app.services.import_parsing import (
    detect_format,
    fingerprint,
    inspect_csv,
    normalise,
    parse_csv,
    parse_ofx,
)

FRENCH_CSV = (
    "Date;Libellé;Débit;Crédit\r\n"
    "31/12/2026;CB LECLERC 4412 LYON 12/03;1 234,56;\r\n"
    "01/01/2027;VIR SALAIRE;;2 500,00\r\n"
).encode("latin-1")


class TestDetectFormat:
    def test_ofx_header(self) -> None:
        assert detect_format(b"OFXHEADER:100\nDATA:OFXSGML\n<OFX>...") == "OFX"

    def test_xml_ofx(self) -> None:
        assert detect_format(b"<?xml version='1.0'?>\n<OFX>...</OFX>") == "OFX"

    def test_csv_default(self) -> None:
        assert detect_format(FRENCH_CSV) == "CSV"


class TestParseCsvFrenchLocale:
    def test_parses_amount_and_date(self) -> None:
        rows = parse_csv(FRENCH_CSV, CsvMapping())
        assert len(rows) == 2

        first = rows[0]
        assert first.date == date(2026, 12, 31)
        assert first.amount == -123456
        assert "LECLERC" in first.raw_description

        second = rows[1]
        assert second.date == date(2027, 1, 1)
        assert second.amount == 250000

    def test_keeps_accents_through_latin1_decoding(self) -> None:
        rows = parse_csv(FRENCH_CSV, CsvMapping())
        # The header "Libellé" round-trips correctly only if decoding used
        # the right charset; if description parsing worked at all here, the
        # accented header was matched.
        assert rows[0].raw_description

    def test_rejects_invalid_date(self) -> None:
        bad = "Date;Libellé;Débit;Crédit\r\n2026-12-31;Foo;10,00;\r\n".encode("latin-1")
        with pytest.raises(UnprocessableError):
            parse_csv(bad, CsvMapping())

    def test_signed_amount_column(self) -> None:
        raw = "Date;Libellé;Montant\r\n15/06/2026;Test;-42,50\r\n".encode("latin-1")
        mapping = CsvMapping(amount_column="Montant", debit_column=None, credit_column=None)
        rows = parse_csv(raw, mapping)
        assert rows[0].amount == -4250

    def test_skips_zero_amount_rows(self) -> None:
        raw = "Date;Libellé;Débit;Crédit\r\n15/06/2026;Empty;;\r\n".encode("latin-1")
        assert parse_csv(raw, CsvMapping()) == []


BOURSOBANK_CSV = (
    "dateOp;dateVal;label;suggestedLabel;category;categoryParent;amount;comment;"
    "accountNum;accountLabel;accountbalance;mark\r\n"
    '2026-07-30;2026-07-30;"CARTE 27/07/26 Google One CB*1234";Google;'
    '"Electronique";"Vie quotidienne";-9,99;;00012345678;BoursoBank;100.00;Non\r\n'
    '2026-07-06;2026-07-06;"VIR INST DUPONT";"Vir Inst";"Virements reçus";'
    '"Virements reçus";"1 200,00";;00012345678;BoursoBank;1300.00;Non\r\n'
).encode()


class TestCsvAutoDetection:
    """A single *signed* amount column (BoursoBank's `amount`) is as common as
    the debit/credit pair, and neither the column names nor the ISO date match
    the French defaults — so the mapping has to come from the header row."""

    def test_detects_boursobank_layout(self) -> None:
        layout = inspect_csv(BOURSOBANK_CSV)
        assert layout.delimiter == ";"
        assert layout.headers[0] == "dateOp"
        assert layout.mapping is not None
        assert layout.mapping.date_column == "dateOp"
        assert layout.mapping.date_format == "%Y-%m-%d"
        assert layout.mapping.description_columns == ["label"]
        assert layout.mapping.amount_column == "amount"
        # A signed column and a debit/credit pair must never both be set.
        assert layout.mapping.debit_column is None
        assert layout.mapping.credit_column is None

    def test_returns_sample_rows_for_the_mapping_ui(self) -> None:
        layout = inspect_csv(BOURSOBANK_CSV)
        assert len(layout.sample_rows) == 2
        assert all(len(row) == len(layout.headers) for row in layout.sample_rows)
        assert layout.sample_rows[0][0] == "2026-07-30"

    def test_parses_without_an_explicit_mapping(self) -> None:
        rows = parse_csv(BOURSOBANK_CSV)
        assert [r.amount for r in rows] == [-999, 120000]
        assert rows[0].date == date(2026, 7, 30)

    def test_keeps_income_positive_and_expenses_negative(self) -> None:
        rows = parse_csv(BOURSOBANK_CSV)
        assert rows[1].amount > 0, "a credit in a signed amount column must stay an inflow"

    def test_detects_the_french_debit_credit_layout(self) -> None:
        layout = inspect_csv(FRENCH_CSV)
        assert layout.mapping is not None
        assert layout.mapping.date_column == "Date"
        assert layout.mapping.date_format == "%d/%m/%Y"
        assert layout.mapping.debit_column == "Débit"
        assert layout.mapping.credit_column == "Crédit"
        assert layout.mapping.amount_column is None

    def test_no_mapping_when_no_amount_column_is_recognisable(self) -> None:
        raw = b"foo;bar;baz\r\n1;2;3\r\n"
        assert inspect_csv(raw).mapping is None
        with pytest.raises(UnprocessableError):
            parse_csv(raw)

    def test_wrong_mapping_names_the_available_columns(self) -> None:
        mapping = CsvMapping(date_column="Date", debit_column="Débit", credit_column="Crédit")
        with pytest.raises(UnprocessableError) as exc:
            parse_csv(BOURSOBANK_CSV, mapping)
        assert "dateOp" in str(exc.value)


class TestFingerprint:
    def test_stable_for_same_inputs(self) -> None:
        account_id = uuid4()
        fp1 = fingerprint(account_id, "2026-03-12", -1234, "CB LECLERC LYON")
        fp2 = fingerprint(account_id, "2026-03-12", -1234, "CB LECLERC LYON")
        assert fp1 == fp2

    def test_differs_for_different_day(self) -> None:
        account_id = uuid4()
        fp1 = fingerprint(account_id, "2026-03-12", -1234, "CB LECLERC LYON")
        fp2 = fingerprint(account_id, "2026-03-13", -1234, "CB LECLERC LYON")
        assert fp1 != fp2


class TestNormalise:
    def test_strips_volatile_tokens_but_keeps_stable_prefix(self) -> None:
        normalised, payee_candidate = normalise("CB LECLERC 4412 LYON 12/03")
        assert normalised == "CB LECLERC LYON"
        assert payee_candidate == "LECLERC LYON"

    def test_strips_accents(self) -> None:
        normalised, _ = normalise("Café de l'Été")
        assert "É" not in normalised
        assert "CAFE" in normalised


class TestParseOfx:
    OFX_FIXTURE = (
        "OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\nSECURITY:NONE\n"
        "ENCODING:USASCII\nCHARSET:1252\nCOMPRESSION:NONE\n"
        "OLDFILEUID:NONE\nNEWFILEUID:NONE\n\n"
        "<OFX><SIGNONMSGSRSV1><SONRS><STATUS><CODE>0<SEVERITY>INFO</STATUS>"
        "<DTSERVER>20260101120000<LANGUAGE>ENG</SONRS></SIGNONMSGSRSV1>"
        "<BANKMSGSRSV1><STMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS>"
        "<STMTRS><CURDEF>EUR<BANKACCTFROM><BANKID>12345<ACCTID>67890"
        "<ACCTTYPE>CHECKING</BANKACCTFROM><BANKTRANLIST><DTSTART>20260101"
        "<DTEND>20260131<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260112120000"
        "<TRNAMT>-12.34<FITID>FIT001<NAME>CB LECLERC LYON<MEMO>Some memo"
        "</STMTTRN></BANKTRANLIST><LEDGERBAL><BALAMT>1000.00"
        "<DTASOF>20260131120000</LEDGERBAL></STMTRS></STMTTRNRS>"
        "</BANKMSGSRSV1></OFX>"
    ).encode("ascii")

    def test_parses_fitid_amount_and_date(self) -> None:
        rows = parse_ofx(self.OFX_FIXTURE)
        assert len(rows) == 1
        row = rows[0]
        assert row.date == date(2026, 1, 12)
        assert row.amount == -1234
        assert row.external_id == "FIT001"
        assert "LECLERC" in row.raw_description

    def test_rejects_garbage(self) -> None:
        with pytest.raises(UnprocessableError):
            parse_ofx(b"OFXHEADER:100\nnot really valid ofx content")


class TestParseOfxNonConformant:
    """Real French bank exports break the OFX spec in ways unrelated to the
    data we read. ofxtools validates the whole document and aborts; the
    lenient fallback must still recover the transactions."""

    # Every quirk below is from a real BoursoBank export: a 32-char BANKID
    # (max 9), `CHECKINGS` instead of `CHECKING`, and AVAILBAL children in
    # the wrong order.
    BOURSOBANK_OFX = (
        b'<?xml version="1.0" encoding="utf-8"?>\n'
        b'<?OFX OFXHEADER="200" VERSION="220" SECURITY="NONE" '
        b'OLDFILEUID="NONE" NEWFILEUID="NONE" ?>\n'
        b"<OFX><BANKMSGSRSV1><STMTTRNRS><STATUS><CODE>0</CODE>"
        b"<SEVERITY>INFO</SEVERITY></STATUS><STMTRS><CURDEF>EUR</CURDEF>"
        b"<BANKACCTFROM><BANKID>0123456789abcdef0123456789abcdef</BANKID>"
        b"<ACCTID>00012345678</ACCTID><ACCTTYPE>CHECKINGS</ACCTTYPE></BANKACCTFROM>"
        b"<AVAILBAL><DTASOF>20260730000000</DTASOF><BALAMT>100.00</BALAMT></AVAILBAL>"
        b"<BANKTRANLIST><STMTTRN><DTPOSTED>20260730</DTPOSTED><TRNTYPE>DEBIT</TRNTYPE>"
        b"<TRNAMT>-9.99</TRNAMT><FITID>a1b2c3d4e5f60718293a4b5c</FITID>"
        b"<NAME>CARTE 27/07/26 Google One CB*1234</NAME></STMTTRN>"
        b"<STMTTRN><DTPOSTED>20260706</DTPOSTED><TRNTYPE>CREDIT</TRNTYPE>"
        b"<TRNAMT>1200.00</TRNAMT><FITID>b2c3d4e5f60718293a4b5c6d</FITID>"
        b"<NAME>VIR INST DUPONT &amp; CO</NAME></STMTTRN>"
        b"<DTSTART>20260701</DTSTART><DTEND>20260730</DTEND>"
        b"</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"
    )

    def test_recovers_transactions_ofxtools_rejects(self) -> None:
        rows = parse_ofx(self.BOURSOBANK_OFX)
        assert len(rows) == 2
        assert rows[0].date == date(2026, 7, 30)
        assert rows[0].amount == -999
        assert rows[0].external_id == "a1b2c3d4e5f60718293a4b5c"
        assert "Google One" in rows[0].raw_description

    def test_keeps_credits_positive(self) -> None:
        assert parse_ofx(self.BOURSOBANK_OFX)[1].amount == 120000

    def test_unescapes_xml_entities_in_the_description(self) -> None:
        assert "&" in parse_ofx(self.BOURSOBANK_OFX)[1].raw_description
        assert "&amp;" not in parse_ofx(self.BOURSOBANK_OFX)[1].raw_description

    def test_still_raises_when_nothing_is_recoverable(self) -> None:
        broken = b'<?xml version="1.0"?>\n<OFX><BANKMSGSRSV1>garbage</BANKMSGSRSV1></OFX>'
        with pytest.raises(UnprocessableError):
            parse_ofx(broken)
