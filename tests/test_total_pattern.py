"""The PDF total pattern must find the amount without mistaking quantities for it."""
import pytest

from apps.processing.services import _parse_invoice_text


def total_of(text):
    result = _parse_invoice_text(text, "test", 0.72)
    return result["total_amount"]["value"] if "total_amount" in result else None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Grand Total: 99.50", "99.50"),
        ("Total Amount: ₹1,200.50", "1,200.50"),
        ("Total Due: $99", "99"),
        ("Total (incl. GST) 1,180.00", "1,180.00"),
        ("Grand Total INR 5,000", "5,000"),
        ("Total: Rs. 450", "450"),
        ("Grand Total: ·2,310.75", "2,310.75"),  # a font without the rupee glyph
        ("Grand Total: ?1,000", "1,000"),
    ],
)
def test_amounts_are_found_with_currency_noise(text, expected):
    assert total_of(text) == expected


@pytest.mark.parametrize("text", ["Total items: 3", "Total quantity: 12", "Total weight 4 kg"])
def test_quantities_are_not_read_as_the_amount(text):
    assert total_of(text) is None


def test_the_grand_total_wins_over_an_earlier_quantity_line():
    assert total_of("Total items: 3\nTotal weight 4 kg\nGrand Total: 900.00") == "900.00"
