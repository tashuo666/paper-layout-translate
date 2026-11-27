#!/usr/bin/env python3
"""Create a self-authored, synthetic PDF translation fixture, not a real paper.

All prose, figure geometry, and table values below were written for this test.
They do not reproduce a published paper or report scientific measurements.
The two English pages contain twenty body paragraphs in genuine two-column
layouts, native text captions and a vector table, an in-memory raster figure,
and Times Italic formulas with independently positioned super/subscripts.

Usage:
    python scripts/make_demo.py "./demo-workspace/demo.pdf"

Dependencies: PyMuPDF and Pillow. This script does not download any assets.
"""
from __future__ import annotations

import argparse
from io import BytesIO
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageDraw


PAGE_WIDTH = 595.0
PAGE_HEIGHT = 842.0
LEFT_COLUMN = (48.0, 285.0)
RIGHT_COLUMN = (310.0, 547.0)
BODY_FONT = "tiro"  # Built-in Times Roman.
BOLD_FONT = "tibo"  # Built-in Times Bold.
MATH_FONT = "tiit"  # Built-in Times Italic, distinct from the body font.
BODY_SIZE = 10.8

# Exactly twenty short body paragraphs; headings, captions and equations are
# separate native PDF text. Keep these strings stable for cache replay tests.
PARAGRAPHS = (
    (
        (
            "Scientific reports combine prose with visual structure. A useful translation should preserve both the words and their locations.",
            "This synthetic study uses two narrow columns. The wide central gap makes the intended reading order easy to inspect.",
            "Each paragraph states one small idea. Short sentences leave enough space for a clear Chinese translation.",
            "Formula symbols carry information that differs from ordinary prose. Their shapes and relative baselines must remain stable.",
            "No experimental claim is made here. All measurements and examples were created only for software verification.",
        ),
        (
            "We place each text block inside a fixed column. The page title and section headings remain outside the paragraph sequence.",
            "A small image contains two colored signal traces. Its English caption is native PDF text rather than part of the image.",
            "The mean accuracy = 0.95 is stable.",
            "The energy equation uses a smaller raised numeral. A second equation uses lower indices to exercise baseline preservation.",
            "A reviewer can compare the original and translated pages. Missing words and accidental column jumps should be visible.",
        ),
    ),
    (
        (
            "The illustrative table lists two operating modes. Its cell borders are vector lines and its labels remain selectable text.",
            "Both modes use the same number of samples. The listed mean values are convenient markers for checking numeric fidelity.",
            "Page selection is part of the test. Translating only the first page should leave this page visually unchanged.",
            "A searchable result must contain actual Chinese characters. A screenshot of Chinese text does not satisfy that requirement.",
            "The document keeps generous margins around every object. This reduces ambiguity when a layout model detects the columns.",
        ),
        (
            "A complete check examines both appearance and text extraction. The two views reveal different classes of failures.",
            "Figure positions should remain stable after translation. Captions must stay close to the objects they describe.",
            "Numbers in the table should survive without changes. Decimal points and row associations are checked independently.",
            "A repeated run can use previously reviewed translations. A cache miss must be reported instead of silently calling a remote service.",
            "This fixture supports a small reproducible demonstration. Passing it does not establish accuracy on every scientific paper.",
        ),
    ),
)


def text_box(
    page: fitz.Page,
    rect: fitz.Rect,
    text: str,
    *,
    font: str = BODY_FONT,
    size: float = BODY_SIZE,
    align: int = fitz.TEXT_ALIGN_LEFT,
) -> None:
    remaining = page.insert_textbox(
        rect,
        text,
        fontname=font,
        fontsize=size,
        lineheight=1.28,
        color=(0, 0, 0),
        align=align,
        overlay=True,
    )
    if remaining < 0:
        raise ValueError(f"Text does not fit on page {page.number + 1}: {text!r}")


def inline_paragraph(page: fitz.Page, x: float, y: float) -> None:
    """Insert one grammatical sentence with an actual inline font change."""
    baseline = y + 12.0
    for text, font in (
        ("The mean ", BODY_FONT),
        ("accuracy = 0.95", MATH_FONT),
        (" is stable.", BODY_FONT),
    ):
        page.insert_text(
            (x, baseline), text, fontname=font, fontsize=BODY_SIZE, color=(0, 0, 0)
        )
        x += fitz.get_text_length(text, fontname=font, fontsize=BODY_SIZE)
    if x > RIGHT_COLUMN[1]:
        raise ValueError("The inline equation sentence exceeds its column.")


def header(page: fitz.Page, number: int, subtitle: str) -> None:
    text_box(
        page,
        fitz.Rect(48, 43, 547, 75),
        "Layout-Aware Translation: A Synthetic Study",
        font=BOLD_FONT,
        size=18,
        align=fitz.TEXT_ALIGN_CENTER,
    )
    text_box(
        page,
        fitz.Rect(48, 81, 547, 99),
        subtitle,
        size=10,
        align=fitz.TEXT_ALIGN_CENTER,
    )
    page.draw_line((48, 112), (547, 112), color=(0.45, 0.45, 0.45), width=0.5)
    text_box(
        page,
        fitz.Rect(48, 787, 547, 808),
        f"Self-authored test fixture | Page {number} of 2",
        size=9,
        align=fitz.TEXT_ALIGN_CENTER,
    )


def body_columns(page: fitz.Page, number: int) -> None:
    headings = (
        ("1. Introduction", "2. Method")
        if number == 1
        else ("3. Illustrative Results", "4. Verification")
    )
    for column, blocks, heading in zip(
        (LEFT_COLUMN, RIGHT_COLUMN), PARAGRAPHS[number - 1], headings
    ):
        x0, x1 = column
        text_box(
            page,
            fitz.Rect(x0, 128, x1, 150),
            heading,
            font=BOLD_FONT,
            size=12,
        )
        for index, paragraph in enumerate(blocks):
            y = 158.0 + 64.0 * index
            if number == 1 and column == RIGHT_COLUMN and index == 2:
                inline_paragraph(page, x0, y)
            else:
                text_box(page, fitz.Rect(x0, y, x1, y + 55), paragraph)


def formula_run(
    page: fitz.Page,
    x: float,
    baseline: float,
    text: str,
    *,
    size: float = 17,
    offset: float = 0,
) -> float:
    page.insert_text(
        (x, baseline + offset),
        text,
        fontname=MATH_FONT,
        fontsize=size,
        color=(0, 0, 0),
    )
    return x + fitz.get_text_length(text, fontname=MATH_FONT, fontsize=size)


def equations(page: fitz.Page) -> None:
    x = formula_run(page, 92, 534, "E = mc")
    formula_run(page, x + 1, 534, "2", size=10, offset=-9)
    page.insert_text((258, 534), "(1)", fontname=BODY_FONT, fontsize=10)
    text_box(
        page,
        fitz.Rect(48, 551, 285, 581),
        "The raised numeral is a separate glyph on its own baseline.",
        size=9.5,
    )
    x = formula_run(page, 80, 616, "s")
    x = formula_run(page, x, 616, "i", size=10, offset=4)
    x = formula_run(page, x + 2, 616, " = a")
    x = formula_run(page, x, 616, "i", size=10, offset=4)
    x = formula_run(page, x + 2, 616, " + b")
    formula_run(page, x, 616, "i", size=10, offset=4)
    page.insert_text((258, 616), "(2)", fontname=BODY_FONT, fontsize=10)
    text_box(
        page,
        fitz.Rect(48, 633, 285, 663),
        "The lower indices use smaller italic glyphs beneath the main baseline.",
        size=9.5,
    )


def figure_png() -> bytes:
    """Draw deterministic illustrative traces entirely in memory."""
    image = Image.new("RGB", (640, 390), "white")
    draw = ImageDraw.Draw(image)
    left, top, right, bottom = 68, 35, 605, 326
    draw.line((left, top, left, bottom, right, bottom), fill="black", width=3)
    for index in range(5):
        x = left + index * (right - left) // 4
        draw.line((x, bottom, x, bottom + 7), fill="black", width=2)
        draw.text((x - 3, bottom + 13), str(index), fill="black")
    for index in range(4):
        y = bottom - index * (bottom - top) // 3
        draw.line((left - 7, y, left, y), fill="black", width=2)
        draw.text((left - 30, y - 5), str(index), fill="black")
    blue = [(68, 286), (202, 247), (337, 173), (471, 121), (605, 80)]
    orange = [(68, 304), (202, 271), (337, 224), (471, 167), (605, 135)]
    for points, color in ((blue, "#2463A6"), (orange, "#D46A28")):
        draw.line(points, fill=color, width=5)
        for x, y in points:
            draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=color)
    draw.text((265, 366), "Time (arbitrary units)", fill="black")
    draw.text((90, 9), "Illustrative signal traces", fill="black")
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def figure(page: fitz.Page) -> None:
    page.insert_image(fitz.Rect(310, 505, 547, 651), stream=figure_png())
    text_box(
        page,
        fitz.Rect(310, 664, 547, 710),
        "Figure 1. Two synthetic traces increase over time. The image is preserved while this caption can be translated.",
        size=9.5,
    )


def table(page: fitz.Page) -> None:
    text_box(
        page,
        fitz.Rect(48, 501, 285, 525),
        "Table 1. Illustrative measurements.",
        size=9.5,
    )
    xs = (48.0, 139.0, 212.0, 285.0)
    top, row_height = 539.0, 31.0
    rows = (("Mode", "Mean", "Count"), ("A", "0.91", "40"), ("B", "0.95", "40"))
    for x in xs:
        page.draw_line((x, top), (x, top + 3 * row_height), color=(0, 0, 0), width=0.6)
    for index in range(4):
        y = top + index * row_height
        page.draw_line((xs[0], y), (xs[-1], y), color=(0, 0, 0), width=0.6)
    for row_index, row in enumerate(rows):
        for column_index, value in enumerate(row):
            y = top + row_index * row_height + 8
            text_box(
                page,
                fitz.Rect(xs[column_index] + 4, y, xs[column_index + 1] - 4, y + 20),
                value,
                font=BOLD_FONT if row_index == 0 else BODY_FONT,
                size=10.2,
                align=fitz.TEXT_ALIGN_CENTER,
            )
    text_box(
        page,
        fitz.Rect(48, 649, 285, 679),
        "All values are invented and have no empirical meaning.",
        size=9.5,
    )


def create_demo(output: Path) -> Path:
    output = output.expanduser().resolve()
    if output.suffix.lower() != ".pdf":
        raise ValueError("The output path must end in .pdf.")
    if output.exists():
        raise FileExistsError(f"Refusing to replace an existing file: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open() as document:
        for number in (1, 2):
            page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
            subtitle = (
                "Original synthetic material for translation and layout testing"
                if number == 1
                else "Illustrative results and page-selection control"
            )
            header(page, number, subtitle)
            body_columns(page, number)
            if number == 1:
                equations(page)
                figure(page)
            else:
                table(page)
                text_box(
                    page,
                    fitz.Rect(310, 528, 547, 573),
                    "Page Two Control: this text identifies the second physical page during partial-translation tests.",
                    font=BOLD_FONT,
                    size=11,
                )
        document.set_metadata(
            {
                "title": "Layout-Aware Translation: A Synthetic Study",
                "author": "Self-authored layout test fixture",
                "subject": "Synthetic test document, not a published scientific paper",
                "creator": "paper-layout-translate make_demo.py",
                "keywords": "synthetic, two-column, formula, figure, vector table, translation test",
            }
        )
        document.save(output, garbage=4, deflate=True)
    with fitz.open(output) as checked:
        if checked.page_count != 2:
            raise RuntimeError("The sample must contain exactly two pages.")
        if any(not page.get_text().strip() for page in checked):
            raise RuntimeError("The sample must have native, searchable text on both pages.")
        if not checked[0].get_images():
            raise RuntimeError("Page one must contain a raster image.")
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Path of the new two-page PDF fixture")
    args = parser.parse_args()
    print(create_demo(args.output))


if __name__ == "__main__":
    main()
