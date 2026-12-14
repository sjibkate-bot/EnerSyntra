import pytest

from enersynvra.platform import branding as br


def test_clean_normalises_and_validates():
    b = br.clean({"colour": "#007A32", "pan": "aagci 5501n", "bank_ifsc": "hdfc0001234", "bank_account_number": "5020 0012 3456",
                  "address": "  Line 1 \n\n Line 2  "})
    assert (b.colour, b.pan, b.bank_ifsc, b.bank_account_number, b.address) == ("#007a32", "AAGCI5501N", "HDFC0001234", "502000123456", "Line 1\nLine 2")
    for bad in ({"pan": "ABC"}, {"bank_ifsc": "HDFC1234"}, {"cin": "X1"}, {"email": "nope"}, {"bank_account_number": "12ab"}):
        with pytest.raises(br.BrandingError):
            br.clean({"colour": "#007a32", **bad})


def test_colour_must_be_readable_on_white():
    assert br.contrast_on_white("#000000") == pytest.approx(21, rel=0.01)
    with pytest.raises(br.BrandingError, match="too light"):
        br.clean({"colour": "#ffd84d"})
    with pytest.raises(br.BrandingError, match="6-digit"):
        br.clean({"colour": "green"})


def test_logo_must_be_a_small_png_or_jpeg():
    assert br.logo_from_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 10)["content_type"] == "image/png"
    assert br.logo_from_bytes(b"\xff\xd8\xff" + b"0" * 10)["content_type"] == "image/jpeg"
    with pytest.raises(br.BrandingError, match="PNG or JPEG"):
        br.logo_from_bytes(b"<svg onload=alert(1)>")
    with pytest.raises(br.BrandingError, match="300 KB"):
        br.logo_from_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * (br.MAX_LOGO + 1))
