"""A small PDF writer: lines of text in, a fixed-width PDF out, with no PDF library.

It writes just enough of the format for `pdftotext -layout` to give the
lines back with their columns: one built-in font, Courier, and one block of
text per page. A synthetic statement then goes through text extraction
exactly as a real one does (decision 69).
"""

from collections.abc import Sequence

# An A4 page in points. At 8 points Courier is 4.8 points a character, so a
# page holds 75 lines of up to 108 characters inside these margins.
_PAGE_WIDTH, _PAGE_HEIGHT = 595, 842
_LEFT, _TOP = 36, 806
_FONT_SIZE, _LINE_HEIGHT = 8, 10

_CATALOG, _PAGE_TREE, _FONT = 1, 2, 3


def write_pdf(pages: Sequence[Sequence[str]]) -> bytes:
    """A PDF with one page per list of lines. The same lines give the same bytes.

    The lines are plain ASCII. Anything else is refused with a `UnicodeEncodeError`.
    """
    objects = [
        b"<< /Type /Catalog /Pages %d 0 R >>" % _PAGE_TREE,
        b"",  # the page tree, filled in once the pages are numbered
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
    ]
    page_numbers: list[int] = []
    for lines in pages:
        text = _text_block(lines)
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text))
        objects.append(
            b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d]"
            b" /Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>"
            % (_PAGE_TREE, _PAGE_WIDTH, _PAGE_HEIGHT, _FONT, len(objects))
        )
        page_numbers.append(len(objects))
    objects[_PAGE_TREE - 1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (
        len(page_numbers),
        b" ".join(b"%d 0 R" % number for number in page_numbers),
    )

    # The file ends with a table saying where each object starts.
    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table_offset = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        pdf += b"%010d 00000 n \n" % offset
    pdf += b"trailer\n<< /Size %d /Root %d 0 R >>\n" % (len(objects) + 1, _CATALOG)
    pdf += b"startxref\n%d\n%%%%EOF\n" % table_offset
    return bytes(pdf)


def _text_block(lines: Sequence[str]) -> bytes:
    """One page's lines as PDF text commands, each line one line height below the last."""
    commands = [b"BT /F1 %d Tf %d TL %d %d Td" % (_FONT_SIZE, _LINE_HEIGHT, _LEFT, _TOP)]
    for line in lines:
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        commands.append(b"(%s) '" % escaped.encode("ascii"))
    commands.append(b"ET")
    return b"\n".join(commands)
