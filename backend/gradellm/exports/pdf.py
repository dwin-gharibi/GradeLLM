from __future__ import annotations

import io
from dataclasses import dataclass, field

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas as pdfcanvas

from gradellm.exports.fonts import BOLD_NAME, REGULAR_NAME, register_fonts, sanitise
from gradellm.exports.typography import resolve_direction, to_visual, wrap_visual

PAGE_SIZE = A4
MARGIN = 44.0
FOOTER_HEIGHT = 34.0
HEADER_HEIGHT = 26.0

INK = HexColor("#1b1f24")
MUTED = HexColor("#5c6773")
ACCENT = HexColor("#1f4e79")
RULE = HexColor("#d6dde5")
BAND = HexColor("#eef2f7")
POSITIVE = HexColor("#1e7b4f")
NEGATIVE = HexColor("#b3261e")
WARNING = HexColor("#8a5a00")


@dataclass(slots=True)
class TextStyle:
    font: str = REGULAR_NAME
    size: float = 9.5
    leading: float = 13.5
    colour: object = INK
    space_before: float = 0.0
    space_after: float = 4.0
    indent: float = 0.0


BODY = TextStyle()
SMALL = TextStyle(size=8.2, leading=11.4, colour=MUTED, space_after=3.0)
H1 = TextStyle(font=BOLD_NAME, size=19, leading=24, colour=INK, space_after=2.0)
H2 = TextStyle(
    font=BOLD_NAME, size=12.5, leading=17, colour=ACCENT, space_before=14, space_after=6
)
H3 = TextStyle(font=BOLD_NAME, size=10, leading=14, colour=INK, space_before=8, space_after=3)
CITATION = TextStyle(size=7.8, leading=10.8, colour=MUTED, space_after=2.0, indent=12.0)


@dataclass(slots=True)
class Column:
    title: str
    width: float
    numeric: bool = False


@dataclass(slots=True)
class DocumentMeta:
    title: str = ""
    author: str = ""
    subject: str = ""
    footer: str = ""
    keywords: list[str] = field(default_factory=list)


class Document:
    def __init__(self, *, rtl: bool, meta: DocumentMeta) -> None:
        register_fonts()
        self.rtl = rtl
        self.meta = meta
        self._buffer = io.BytesIO()
        self._canvas = pdfcanvas.Canvas(self._buffer, pagesize=PAGE_SIZE)
        self._canvas.setTitle(meta.title)
        self._canvas.setAuthor(meta.author)
        self._canvas.setSubject(meta.subject)
        self._canvas.setCreator("GradeLLM")
        if meta.keywords:
            self._canvas.setKeywords(", ".join(meta.keywords))
        self.width, self.height = PAGE_SIZE
        self.content_width = self.width - 2 * MARGIN
        self._page = 1
        self._y = self.height - MARGIN - HEADER_HEIGHT
        self._draw_running_header()

    @property
    def left(self) -> float:
        return MARGIN

    @property
    def right(self) -> float:
        return self.width - MARGIN

    @property
    def bottom(self) -> float:
        return MARGIN + FOOTER_HEIGHT

    def measure(self, text: str, font: str, size: float) -> float:
        return pdfmetrics.stringWidth(text, font, size)

    def ensure(self, height: float) -> None:
        if self._y - height < self.bottom:
            self.page_break()

    def page_break(self) -> None:
        self._draw_footer()
        self._canvas.showPage()
        self._page += 1
        self._y = self.height - MARGIN - HEADER_HEIGHT
        self._draw_running_header()

    def spacer(self, height: float) -> None:
        self._y -= height

    def paragraph(
        self, text: str, style: TextStyle = BODY, *, width: float | None = None
    ) -> None:
        if not text:
            return
        self._y -= style.space_before
        available = (width or self.content_width) - style.indent
        rtl = resolve_direction(text, default_rtl=self.rtl)
        lines = wrap_visual(
            text,
            measure=lambda value: self.measure(value, style.font, style.size),
            max_width=available,
            base_rtl=rtl,
        )
        for line in lines:
            self.ensure(style.leading)
            self._draw_line(line, style, indent=style.indent, rtl=rtl)
            self._y -= style.leading
        self._y -= style.space_after

    def heading(self, text: str, style: TextStyle = H2) -> None:
        self.ensure(style.space_before + style.leading + 2 * BODY.leading)
        self.paragraph(text, style)

    def _draw_line(
        self, line: str, style: TextStyle, *, indent: float = 0.0, rtl: bool | None = None
    ) -> None:
        self._canvas.setFont(style.font, style.size)
        self._canvas.setFillColor(style.colour)
        text = sanitise(line)
        if self.rtl if rtl is None else rtl:
            self._canvas.drawRightString(self.right - indent, self._y, text)
        else:
            self._canvas.drawString(self.left + indent, self._y, text)

    def rule(self, *, colour=RULE, thickness: float = 0.6, gap: float = 6.0) -> None:
        self.ensure(gap * 2)
        self._y -= gap
        self._canvas.setStrokeColor(colour)
        self._canvas.setLineWidth(thickness)
        self._canvas.line(self.left, self._y, self.right, self._y)
        self._y -= gap

    def key_values(self, pairs: list[tuple[str, str]], *, columns: int = 2) -> None:
        if not pairs:
            return
        cell_width = self.content_width / columns
        label_style = TextStyle(size=7.6, leading=10, colour=MUTED, space_after=0)
        value_style = TextStyle(size=9, leading=12, colour=INK, space_after=0)

        for start in range(0, len(pairs), columns):
            chunk = pairs[start : start + columns]
            self.ensure(label_style.leading + value_style.leading + 6)
            top = self._y
            for index, (label, value) in enumerate(chunk):
                offset = index * cell_width
                self._y = top
                self._cell_text(label, label_style, offset, cell_width - 10)
                self._y = top - label_style.leading
                self._cell_text(value, value_style, offset, cell_width - 10)
            self._y = top - label_style.leading - value_style.leading - 6

    def _cell_text(self, text: str, style: TextStyle, offset: float, width: float) -> None:
        lines = wrap_visual(
            text,
            measure=lambda value: self.measure(value, style.font, style.size),
            max_width=width,
            base_rtl=resolve_direction(text, default_rtl=self.rtl),
        )
        line = lines[0] if lines else ""
        self._canvas.setFont(style.font, style.size)
        self._canvas.setFillColor(style.colour)
        drawn = sanitise(line)
        if self.rtl:
            self._canvas.drawRightString(self.right - offset, self._y, drawn)
        else:
            self._canvas.drawString(self.left + offset, self._y, drawn)

    def callout(self, lines: list[tuple[str, TextStyle]], *, fill=BAND, border=RULE) -> None:
        padding = 10.0
        wrapped: list[tuple[list[str], TextStyle]] = [
            (
                wrap_visual(
                    text,
                    measure=lambda value, s=style: self.measure(value, s.font, s.size),
                    max_width=self.content_width - 2 * padding,
                    base_rtl=self.rtl,
                ),
                style,
            )
            for text, style in lines
        ]
        height = sum(len(rows) * style.leading for rows, style in wrapped) + 2 * padding
        self.ensure(height + 6)
        top = self._y + 4
        self._canvas.setFillColor(fill)
        self._canvas.setStrokeColor(border)
        self._canvas.setLineWidth(0.6)
        self._canvas.roundRect(
            self.left, top - height, self.content_width, height, 4, stroke=1, fill=1
        )
        self._y = top - padding
        for rows, style in wrapped:
            for row in rows:
                self._y -= style.leading * 0.78
                self._draw_line(row, style, indent=padding)
                self._y -= style.leading * 0.22
        self._y = top - height - 8

    def table(
        self, columns: list[Column], rows: list[list[str]], *, zebra: bool = True
    ) -> None:
        if not rows:
            return
        header_style = TextStyle(font=BOLD_NAME, size=8.4, leading=11.5, colour=INK)
        cell_style = TextStyle(size=8.6, leading=11.5, colour=INK)
        padding = 5.0

        order = list(reversed(range(len(columns)))) if self.rtl else list(range(len(columns)))
        widths = [columns[index].width for index in order]
        offsets: list[float] = []
        running = 0.0
        for width in widths:
            offsets.append(running)
            running += width

        self.ensure(header_style.leading + 2 * padding + cell_style.leading)
        self._table_band(header_style.leading + 2 * padding, BAND)
        header_top = self._y
        for position, index in enumerate(order):
            self._table_cell(
                columns[index].title,
                header_style,
                offsets[position],
                widths[position],
                padding,
                numeric=columns[index].numeric,
                top=header_top - padding,
            )
        self._y = header_top - header_style.leading - 2 * padding

        for row_index, row in enumerate(rows):
            wrapped = [
                wrap_visual(
                    str(row[index]),
                    measure=lambda value: self.measure(value, cell_style.font, cell_style.size),
                    max_width=columns[index].width - 2 * padding,
                    base_rtl=resolve_direction(str(row[index]), default_rtl=self.rtl),
                )
                for index in range(len(columns))
            ]
            row_height = max(len(lines) for lines in wrapped) * cell_style.leading + padding
            if self._y - row_height < self.bottom:
                self.page_break()
                self._table_band(header_style.leading + 2 * padding, BAND)
                header_top = self._y
                for position, index in enumerate(order):
                    self._table_cell(
                        columns[index].title,
                        header_style,
                        offsets[position],
                        widths[position],
                        padding,
                        numeric=columns[index].numeric,
                        top=header_top - padding,
                    )
                self._y = header_top - header_style.leading - 2 * padding

            if zebra and row_index % 2 == 1:
                self._table_band(row_height, HexColor("#f7f9fb"))
            top = self._y
            for position, index in enumerate(order):
                self._draw_cell_lines(
                    wrapped[index],
                    cell_style,
                    offsets[position],
                    widths[position],
                    padding,
                    numeric=columns[index].numeric,
                    top=top - padding * 0.5,
                )
            self._y = top - row_height
            self._canvas.setStrokeColor(RULE)
            self._canvas.setLineWidth(0.4)
            self._canvas.line(self.left, self._y, self.right, self._y)

        self._y -= 6

    def _table_band(self, height: float, colour) -> None:
        self._canvas.setFillColor(colour)
        self._canvas.rect(
            self.left, self._y - height, self.content_width, height, stroke=0, fill=1
        )

    def _table_cell(
        self,
        text: str,
        style: TextStyle,
        offset: float,
        width: float,
        padding: float,
        *,
        numeric: bool,
        top: float,
    ) -> None:
        self._draw_cell_lines(
            [to_visual(text, base_rtl=resolve_direction(text, default_rtl=self.rtl))],
            style,
            offset,
            width,
            padding,
            numeric=numeric,
            top=top,
        )

    def _draw_cell_lines(
        self,
        lines: list[str],
        style: TextStyle,
        offset: float,
        width: float,
        padding: float,
        *,
        numeric: bool,
        top: float,
    ) -> None:
        self._canvas.setFont(style.font, style.size)
        self._canvas.setFillColor(style.colour)
        y = top
        for line in lines:
            y -= style.leading * 0.8
            drawn = sanitise(line)
            if self.rtl:
                anchor = self.right - offset - padding
                if numeric:
                    self._canvas.drawString(anchor - width + 2 * padding, y, drawn)
                else:
                    self._canvas.drawRightString(anchor, y, drawn)
            else:
                anchor = self.left + offset + padding
                if numeric:
                    self._canvas.drawRightString(anchor + width - 2 * padding, y, drawn)
                else:
                    self._canvas.drawString(anchor, y, drawn)
            y -= style.leading * 0.2

    def _draw_running_header(self) -> None:
        if not self.meta.title:
            return
        style = TextStyle(size=7.6, leading=10, colour=MUTED)
        self._canvas.setFont(style.font, style.size)
        self._canvas.setFillColor(style.colour)
        y = self.height - MARGIN + 6
        text = sanitise(to_visual(self.meta.title, base_rtl=self.rtl))
        if self.rtl:
            self._canvas.drawRightString(self.right, y, text)
        else:
            self._canvas.drawString(self.left, y, text)
        self._canvas.setStrokeColor(RULE)
        self._canvas.setLineWidth(0.6)
        self._canvas.line(self.left, y - 5, self.right, y - 5)

    def _draw_footer(self) -> None:
        style = TextStyle(size=7.2, leading=9, colour=MUTED)
        y = MARGIN + 12
        self._canvas.setStrokeColor(RULE)
        self._canvas.setLineWidth(0.6)
        self._canvas.line(self.left, y + 10, self.right, y + 10)
        self._canvas.setFont(style.font, style.size)
        self._canvas.setFillColor(style.colour)

        page_label = f"{self._page}"
        footer = sanitise(to_visual(self.meta.footer, base_rtl=self.rtl))
        if self.rtl:
            self._canvas.drawRightString(self.right, y, footer)
            self._canvas.drawString(self.left, y, page_label)
        else:
            self._canvas.drawString(self.left, y, footer)
            self._canvas.drawRightString(self.right, y, page_label)

    def render(self) -> bytes:
        self._draw_footer()
        self._canvas.save()
        return self._buffer.getvalue()
