import pytest

from app.core.money import format_centimes, parse_centimes, sum_centimes


class TestParseCentimes:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("12,34", 1234),
            ("12,3", 1230),
            ("12", 1200),
            ("0,01", 1),
            ("-12,34", -1234),
            ("+12,34", 1234),
            ("1 234,56", 123456),
            ("1 234,56", 123456),
            ("1 234,56", 123456),
            ("1.234,56", 123456),
            ("12,34 €", 1234),
            ("12,34€", 1234),
            ("EUR 12,34", 1234),
            ("12.34", 1234),
            ("0", 0),
            ("0,00", 0),
            ("  12,34  ", 1234),
        ],
    )
    def test_parses_french_and_plain_formats(self, text: str, expected: int) -> None:
        assert parse_centimes(text) == expected

    def test_rejects_float(self) -> None:
        with pytest.raises(TypeError):
            parse_centimes(12.34)  # type: ignore[arg-type]

    def test_rejects_non_string(self) -> None:
        with pytest.raises(TypeError):
            parse_centimes(1234)  # type: ignore[arg-type]

    @pytest.mark.parametrize("text", ["", "   ", "abc", "12,345", "12,3,4", "--12,34"])
    def test_rejects_invalid_input(self, text: str) -> None:
        with pytest.raises(ValueError):
            parse_centimes(text)


class TestFormatCentimes:
    @pytest.mark.parametrize(
        ("cents", "expected"),
        [
            (1234, "12,34 €"),
            (-1234, "-12,34 €"),
            (0, "0,00 €"),
            (100, "1,00 €"),
            (123456, "1 234,56 €"),
            (1, "0,01 €"),
        ],
    )
    def test_formats_as_french_currency(self, cents: int, expected: str) -> None:
        assert format_centimes(cents) == expected

    def test_without_currency_suffix(self) -> None:
        assert format_centimes(1234, with_currency=False) == "12,34"

    def test_rejects_float(self) -> None:
        with pytest.raises(TypeError):
            format_centimes(12.34)  # type: ignore[arg-type]

    def test_rejects_bool(self) -> None:
        with pytest.raises(TypeError):
            format_centimes(True)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("text", "expected"),
        [("12,34", "12,34 €"), ("1 234,56", "1 234,56 €")],
    )
    def test_round_trips_with_parse(self, text: str, expected: str) -> None:
        assert format_centimes(parse_centimes(text)) == expected


class TestSumCentimes:
    def test_sums_ints(self) -> None:
        assert sum_centimes([100, -50, 25]) == 75

    def test_empty_list_is_zero(self) -> None:
        assert sum_centimes([]) == 0

    def test_rejects_float_member(self) -> None:
        with pytest.raises(TypeError):
            sum_centimes([100, 1.5])  # type: ignore[list-item]

    def test_split_sum_invariant_example(self) -> None:
        # From docs/api.md: splits (-4000, -1678) sum to (-5678).
        assert sum_centimes([-4000, -1678]) == -5678
