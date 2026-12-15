"""Finance setup helpers that need no database: GST lines, the CGST/SGST split, amounts in words, tax setup checks."""

from __future__ import annotations

from decimal import Decimal

import pytest

from enersynvra.finance import setup as fs
from enersynvra.finance.documents import FinanceError


def test_split_70_30_lines():
    assert fs.tax_lines(fs.DEFAULT_TAX, Decimal("100.00"), "intra")[0]["rate"] == "18"     # one rate unless chosen
    lines = fs.tax_lines(fs.DEFAULT_TAX, Decimal("1000000.00"), "intra", "split")
    assert [(x["hsn_sac"], x["taxable"], x["rate"], x["gst"]) for x in lines] == [
        ("8541", "700000.00", "5", "35000.00"), ("9954", "300000.00", "18", "54000.00")]
    assert sum(Decimal(x["cgst"]) + Decimal(x["sgst"]) for x in lines) == Decimal("89000.00")   # 8.9% effective
    inter = fs.tax_lines(fs.DEFAULT_TAX, Decimal("1000000.00"), "inter", "split")
    assert all(x["cgst"] == "0.00" for x in inter) and sum(Decimal(x["igst"]) for x in inter) == Decimal("89000.00")


def test_single_rate_line_and_odd_paisa():
    [line] = fs.tax_lines(fs.DEFAULT_TAX, Decimal("100.05"), "intra", "single", Decimal("18"))
    assert line["gst"] == "18.01" and line["cgst"] == "9.01" and line["sgst"] == "9.00"   # half-up on CGST, rest to SGST


def test_amount_in_words_indian_style():
    assert fs.rupees_in_words(Decimal("11238480")) == "Rupees One Crore Twelve Lakh Thirty Eight Thousand Four Hundred Eighty Only"
    assert fs.rupees_in_words(Decimal("354000.50")) == "Rupees Three Lakh Fifty Four Thousand and Fifty Paise Only"
    assert fs.rupees_in_words(Decimal("0")) == "Rupees Zero Only"


def test_tax_setup_checks():
    good = fs.clean_tax(fs.DEFAULT_TAX)
    assert good["gst_rates"] == ["0", "5", "18", "40"] and good["invoice_treatment"] == "single"
    for bad in ({"gst_rates": []}, {"gst_rates": ["55"]}, {"invoice_treatment": "both"},
                {"split": {**fs.DEFAULT_TAX["split"], "goods_code": "85A1"}},
                {"tds": [{"label": "Contractor", "rate": "2"}, {"label": "Contractor", "rate": "1"}]}):
        with pytest.raises(FinanceError):
            fs.clean_tax({**fs.DEFAULT_TAX, **bad})
