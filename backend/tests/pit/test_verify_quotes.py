import hashlib
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "research/universe/cases"))
import verify_quotes as v  # noqa: E402


@pytest.mark.parametrize("quote", ["Café ... amount -1.25", "payment amount", "Café payment ... -1.25"])
def test_allowed_changes(quote):
    assert v.matches("Cafe\u0301  pay-\nment  amount -1.25", quote)


@pytest.mark.parametrize("quote", ["a ... b", "b ... b", "A", "pay ment", "1.25", "-125", "-1.2",
                                   "-1.26", "+1.25", "pay", "...", "b ... -1.25 ... a"])
def test_do_not_change_order_words_or_numbers(quote):
    assert not v.matches("b a payment -1.25", quote)


def test_verify_again(tmp_path):
    path = tmp_path / "x.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("a.html", "<p>One &amp; <b>two</b></p><script>hidden</script>")
        z.writestr("b.csv", "no,match")
        z.writestr("c.json", '{"value":"other"}')
    fact = dict(file=path.name, page="a.html#1", quote="One & two",
                sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    cases = [dict(id="case", facts=dict(one=fact))]
    for page, quote, expected in [("a.html#1", "One & two", True), ("b.csv#1", "One & two", False),
                                  ("c.json#1", "other", True), ("a.html#1", "hidden", False),
                                  ("b.csv#1", "no,match", True), ("b.csv#2", "no,match", False)]:
        fact.update(page=page, quote=quote)
        v.verify(cases, tmp_path)
        assert fact["quote_verified"] is expected
        assert fact.get("verified_by") == ("text" if expected else None)
    fact.update(page="b.csv#1", sha256="0"*64, quote_verified=True)
    v.verify(cases, tmp_path)
    assert not fact["quote_verified"]
    path.unlink()
    v.verify(cases, tmp_path)
    assert not fact["quote_verified"]


def test_pdf_pages(tmp_path):
    fitz = pytest.importorskip("pymupdf")
    with fitz.open() as doc:
        for word in ("first", "second"):
            doc.new_page().insert_text((50, 50), word)
        data = doc.tobytes()
    assert "second" in v.page_text(data, "2")
    assert "second" not in v.page_text(data, "1")


def test_declared_encoding_and_page_prefix(tmp_path):
    path = tmp_path / "x.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("a.html", b'<html><meta charset=windows-1252><p>\x95 text</p></html>')
    assert "• text" in v.page_text(path.read_bytes(), "pa.html#1")
    assert "• text" in v.page_text(path.read_bytes(), "1")


def test_case_review():
    import json
    cases = json.loads(Path(v.__file__).with_name("cases.json").read_bytes())
    assert len(cases) == 147
    for c in cases:
        for path, fact in v.quotes(c, c["id"]):
            assert fact.get("quote_verified") is True, path
            assert fact["verified_by"] in ("text", "page image")
        if c["list"] == 1 and c["symbol"] in {"JSWENERGY", "NFL", "LAKSHVILAS", "SINTEX"}:
            for key in ("dividend_per_share", "rights_issue_price"):
                if key in c["facts"]:
                    assert c["facts"][key]["part"] in c["purpose"]
        if c["id"] == "L2-DALMIABHA":
            assert c["open"]
            assert all(r["quote"] for r in c["facts"]["acquirer_face_value_change"]["readings"])
        if c["id"] == "L2-BHARATFIN":
            assert c["events"][9]["quote"] == "8,96,17,781"
