# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_parser_office.py
#  Reading PowerPoint, Excel and Jupyter notebooks. The files are real ones,
#  written by the libraries people's own files come closest to.
# ─────────────────────────────────────────

import json
import re
import time
import zipfile
from datetime import datetime

import pytest
import xlsxwriter
from openpyxl import Workbook
from pptx import Presentation
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml import parse_xml
from pptx.util import Inches

from ingestion import parser
from ingestion.chunker import Chunker
from ingestion.parser import parse_file


def _edit_zip(path, edit) -> None:
    """Rewrite each part of an Office file with `edit(name, data)`."""
    with zipfile.ZipFile(path) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as target:
        for name, data in parts.items():
            target.writestr(name, edit(name, data))


# ── PowerPoint ─────────────────────────────

class _Picture:
    shape_id = -1

class TestPresentation:

    @pytest.fixture
    def deck(self, tmp_path):
        deck = Presentation()
        first = deck.slides.add_slide(deck.slide_layouts[1])
        first.shapes.title.text = "Launch plan"
        first.placeholders[1].text = "Ship in March\nHire two testers"
        first.notes_slide.notes_text_frame.text = "Mention the Lisbon office"

        second = deck.slides.add_slide(deck.slide_layouts[5])
        second.shapes.title.text = "Costs"
        table = second.shapes.add_table(2, 2, 0, 0, Inches(4), Inches(1)).table
        for (row, col), text in {(0, 0): "Item", (0, 1): "Price", (1, 0): "Venue", (1, 1): "900"}.items():
            table.cell(row, col).text = text
        group = second.shapes.add_group_shape()
        group.shapes.add_textbox(0, 0, Inches(1), Inches(1)).text_frame.text = "inside a group"

        path = tmp_path / "plan.pptx"
        deck.save(path)
        return path

    def test_reads_slides_tables_groups_and_notes(self, deck):
        text = parse_file(deck)
        for expected in ("Ship in March", "Hire two testers", "Venue | 900", "inside a group",
                         "Notes: Mention the Lisbon office"):
            assert expected in text

    def test_slides_are_numbered_and_in_order(self, deck):
        slides = parse_file(deck).split("\n\n")
        assert [s.splitlines()[0] for s in slides] == ["Slide 1: Launch plan", "Slide 2: Costs"]

    def test_one_unreadable_shape_does_not_lose_the_deck(self, deck, monkeypatch):
        real = parser._shape_lines

        def picky(shape):
            if getattr(shape, "has_table", False):
                raise AttributeError("odd shape")
            return real(shape)

        monkeypatch.setattr(parser, "_shape_lines", picky)
        text = parse_file(deck)
        assert "Ship in March" in text and "inside a group" in text

    def test_title_that_holds_no_text(self, deck, monkeypatch):
        """A picture can sit in the title's place."""
        monkeypatch.setattr(
            "pptx.shapes.shapetree.SlideShapes.title", property(lambda self: object.__new__(_Picture))
        )
        assert "Ship in March" in parse_file(deck)

    def test_reads_smartart(self, tmp_path):
        a = "http://schemas.openxmlformats.org/drawingml/2006/main"
        dgm = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
        rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        data = Part(
            PackURI("/ppt/diagrams/data1.xml"),
            "application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml",
            deck.part.package,
            f'<dgm:dataModel xmlns:dgm="{dgm}" xmlns:a="{a}"><a:p><a:r><a:t>Plan </a:t></a:r>'
            f"<a:r><a:t>first</a:t></a:r></a:p><a:p/><a:p><a:r><a:t>Build next</a:t></a:r></a:p>"
            f"</dgm:dataModel>".encode(),
        )
        rid = slide.part.relate_to(data, f"{rel}/diagramData")
        slide.shapes._spTree.append(parse_xml(
            '<p:graphicFrame xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
            f' xmlns:a="{a}" xmlns:r="{rel}"><p:nvGraphicFramePr><p:cNvPr id="9" name="d"/>'
            '<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="1" cy="1"/></p:xfrm><a:graphic><a:graphicData uri="{dgm}">'
            f'<dgm:relIds xmlns:dgm="{dgm}" r:dm="{rid}"/></a:graphicData></a:graphic></p:graphicFrame>'
        ))
        deck.save(tmp_path / "art.pptx")
        assert parse_file(tmp_path / "art.pptx") == "Slide 1\nPlan first\nBuild next"

    def test_empty_slides_are_left_out(self, tmp_path):
        deck = Presentation()
        deck.slides.add_slide(deck.slide_layouts[6])
        deck.save(tmp_path / "blank.pptx")
        assert parse_file(tmp_path / "blank.pptx") == ""


# ── Excel ──────────────────────────────────

class TestSpreadsheet:

    @staticmethod
    def _save(tmp_path, sheets: dict[str, list[list]], name="book.xlsx"):
        book = Workbook()
        book.remove(book.active)
        for title, rows in sheets.items():
            sheet = book.create_sheet(title)
            for row in rows:
                sheet.append(row)
        book.save(tmp_path / name)
        return tmp_path / name

    def test_every_row_carries_its_column_names(self, tmp_path):
        """A long sheet is cut into chunks; "900" alone says nothing."""
        path = self._save(tmp_path, {"Costs": [
            ["Item", "Price", "Paid"], ["Venue", 900, "yes"], ["Food", 250.5, None],
        ]})
        lines = parse_file(path).splitlines()
        assert "Item: Venue | Price: 900 | Paid: yes" in lines
        assert "Item: Food | Price: 250.5" in lines

    def test_title_above_the_table_is_kept(self, tmp_path):
        path = self._save(tmp_path, {"Costs": [
            ["Party budget"], [], ["Item", "Price", "Paid"], ["Venue", 900, "yes"],
        ]})
        text = parse_file(path)
        assert "Party budget" in text
        assert "Item: Venue | Price: 900 | Paid: yes" in text

    def test_second_table_below_gets_its_own_names(self, tmp_path):
        path = self._save(tmp_path, {"S": [
            ["Item", "Price", "Paid"], ["Venue", 900, "yes"], [],
            ["Guest", "Seat", "Meal"], ["Ann", 4, "fish"],
        ]})
        assert parse_file(path).splitlines()[-1] == "Guest: Ann | Seat: 4 | Meal: fish"

    def test_gap_inside_a_table_keeps_the_names(self, tmp_path):
        path = self._save(tmp_path, {"S": [
            ["Item", "Price", "Paid"], ["Venue", 900, "yes"], [], ["Food", 250, "no"],
        ]})
        assert parse_file(path).splitlines()[-1] == "Item: Food | Price: 250 | Paid: no"

    def test_label_and_value_rows_are_left_as_they_are(self, tmp_path):
        path = self._save(tmp_path, {"Me": [["Name", "Bob"], ["City", "Paris"], ["Age", 42]]})
        assert parse_file(path).splitlines()[-3:] == ["Name | Bob", "City | Paris", "Age | 42"]

    def test_rows_name_their_sheet_when_there_are_several(self, tmp_path):
        """Yearly sheets look alike: without this, whose rent is 900?"""
        rows = [["Item", "Price", "Paid"]] + [[f"Item {i}", i, "yes"] for i in range(200)]
        path = self._save(tmp_path, {"2023": rows, "2024": rows, "Empty": []})
        chunks = Chunker().split(parse_file(path))
        assert len(chunks) > 4
        assert all("2023" in c.text or "2024" in c.text for c in chunks)
        # Not in brackets: "[2023] Item" made the re-ranker prefer the wrong year.
        assert "2023: Item: Item 5 | Price: 5 | Paid: yes" in parse_file(path).splitlines()
        assert "Empty" not in parse_file(path)

    def test_numbers_and_dates_read_naturally(self, tmp_path):
        path = self._save(tmp_path, {"S": [
            [datetime(2026, 3, 14), datetime(2026, 3, 14, 10, 30), 900.0, 0.1 + 0.2, True, 0],
        ]})
        assert parse_file(path).splitlines()[-1] == (
            "2026-03-14 | 2026-03-14 10:30 | 900 | 0.3 | yes | 0"
        )

    def test_very_long_sheets_are_cut(self, tmp_path, monkeypatch):
        monkeypatch.setattr(parser, "_MAX_SHEET_ROWS", 10)
        path = self._save(tmp_path, {"S": [[f"row {i}", i] for i in range(50)]})
        text = parse_file(path)
        assert "row 9 |" in text and "row 10 |" not in text
        assert "50" not in text

    def test_huge_text_does_not_hold_up_indexing(self, tmp_path):
        """A small file can repeat one long text in thousands of cells."""
        path = tmp_path / "book.xlsx"
        with xlsxwriter.Workbook(path) as book:         # stores a repeated text once
            sheet = book.add_worksheet()
            for row in range(20):
                sheet.write_row(row, 0, ["MARK"] * 2000)
        _edit_zip(path, lambda name, data: data.replace(b"MARK", b"a b " * 250_000)
                  if name == "xl/sharedStrings.xml" else data)
        started = time.perf_counter()
        text = parse_file(path)
        assert time.perf_counter() - started < 5
        assert 0 < len(text) < 2_000_000

    def test_large_workbook_is_cut_but_no_sheet_is_left_out(self, tmp_path, monkeypatch):
        monkeypatch.setattr(parser, "_MAX_WORKBOOK_CHARS", 20_000)
        long = [["A long column name", "Another one", "Third"]] + [[f"x{i}", i, "y"] for i in range(2000)]
        path = self._save(tmp_path, {"Big": long, "Big too": long, "Small": [["the end", 1]]})
        text = parse_file(path)
        assert len(text) < 25_000         # plus the sheet names
        assert "Big too: A long column name: x5 " in text
        assert "Small: the end | 1" in text

    def test_nothing_is_cut_while_the_whole_workbook_fits(self, tmp_path, monkeypatch):
        monkeypatch.setattr(parser, "_MAX_WORKBOOK_CHARS", 20_000)
        most = [[f"row {i} of many", i] for i in range(700)]
        path = self._save(tmp_path, {"Most": most, **{f"S{n}": [["few", n]] for n in range(5)}})
        assert "row 699 of many | 699" in parse_file(path)

    def test_file_that_unpacks_to_something_enormous_is_refused(self, tmp_path, monkeypatch):
        path = self._save(tmp_path, {"S": [["a", 1]]})
        monkeypatch.setattr(parser, "_MAX_UNPACKED_BYTES", 100)
        assert parse_file(path) == ""

    @pytest.mark.parametrize("styles", [
        # Both written by other programs, and opened by Excel without complaint.
        lambda data: re.sub(rb"(<fills[^>]*>)<fill>.*?</fill>", rb"\1<fill></fill>", data),
        lambda data: data.replace(b'name="Normal"', b"", 1),
    ])
    def test_odd_styling_does_not_lose_the_contents(self, tmp_path, styles):
        path = self._save(tmp_path, {"S": [["Rent", 900]]})
        _edit_zip(path, lambda name, data: styles(data) if name == "xl/styles.xml" else data)
        assert "Rent | 900" in parse_file(path)

    def test_strict_format(self, tmp_path):
        """Excel's "Strict Open XML" option writes the same thing under other names."""
        path = self._save(tmp_path, {"S": [["Rent", 900]]})
        _edit_zip(path, lambda name, data: data.replace(
            b"http://schemas.openxmlformats.org/spreadsheetml/2006/main",
            b"http://purl.oclc.org/ooxml/spreadsheetml/main",
        ).replace(
            b"http://schemas.openxmlformats.org/officeDocument/2006/relationships",
            b"http://purl.oclc.org/ooxml/officeDocument/relationships",
        ))
        assert "Rent | 900" in parse_file(path)

    def test_file_is_released(self, tmp_path):
        """An open handle would stop the user from moving or saving the file."""
        path = self._save(tmp_path, {"S": [["a", 1]]})
        parse_file(path)
        path.rename(tmp_path / "moved.xlsx")

    def test_macro_workbook(self, tmp_path):
        path = self._save(tmp_path, {"S": [["hello", 1]]}, name="book.xlsm")
        assert "hello | 1" in parse_file(path)


# ── Jupyter notebooks ──────────────────────

class TestNotebook:

    @staticmethod
    def _save(tmp_path, notebook: dict):
        path = tmp_path / "study.ipynb"
        path.write_text(json.dumps(notebook, ensure_ascii=False), encoding="utf-8")
        return path

    def test_reads_notes_code_and_text_output(self, tmp_path):
        text = parse_file(self._save(tmp_path, {"cells": [
            {"cell_type": "markdown", "source": ["# Raft — étude\n", "Leader election"]},
            {"cell_type": "code", "source": "print(acc)", "outputs": [
                {"output_type": "stream", "name": "stdout", "text": ["accuracy 0.91\n"]},
                {"output_type": "execute_result", "data": {
                    "text/plain": ["42"], "image/png": "iVBORw0KGgoAAAANS", "text/html": "<b>42</b>",
                }},
                {"output_type": "error", "ename": "ValueError", "evalue": "bad shape",
                 "traceback": ["\u001b[31mlong trace\u001b[0m"]},
            ]},
        ]}))
        for expected in ("# Raft — étude\nLeader election", "print(acc)", "accuracy 0.91", "42",
                         "ValueError: bad shape"):
            assert expected in text
        for noise in ("iVBOR", "<b>", "\\n", "cell_type", "long trace"):
            assert noise not in text

    def test_output_noise_is_trimmed(self, tmp_path):
        text = parse_file(self._save(tmp_path, {"cells": [
            {"cell_type": "code", "source": "train()", "outputs": [
                {"output_type": "stream", "text": "10%\r50%\r100% done\n\u001b[32mgreen\u001b[0m\n"},
                {"output_type": "stream", "text": "x" * 50_000},
            ]},
        ]}))
        assert "100% done\ngreen" in text
        assert "50%" not in text
        assert len(text) < 3000

    def test_old_format(self, tmp_path):
        text = parse_file(self._save(tmp_path, {"nbformat": 3, "worksheets": [{"cells": [
            {"cell_type": "code", "input": ["x = 1"], "outputs": []},
        ]}]}))
        assert text == "x = 1"


# ── All three ──────────────────────────────

@pytest.mark.parametrize("name", ["a.pptx", "a.xlsx", "a.ipynb"])
@pytest.mark.parametrize("content", [b"", b"not really this kind of file", b'["a", 1]'])
def test_broken_file_gives_no_text(tmp_path, name, content):
    path = tmp_path / name
    path.write_bytes(content)
    assert parse_file(path) == ""
