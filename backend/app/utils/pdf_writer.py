"""Pure-Python standards-compliant ISO-32000 PDF 1.4 A4 clinical referral packet writer."""

from dataclasses import dataclass
import textwrap
import zlib

A4_WIDTH = 595.28
A4_HEIGHT = 841.89
MARGIN_X = 44.0
CONTENT_WIDTH = A4_WIDTH - (2 * MARGIN_X)
HEADER_BOTTOM_Y = 744.0
FOOTER_TOP_Y = 54.0


def _pdf_escape(text: str) -> str:
    """Escape Latin-1 compatible string literal safely for PDF content streams."""
    normalized = (
        text.replace("\r\n", " ")
        .replace("\n", " ")
        .replace("\t", " ")
        .encode("latin-1", errors="replace")
        .decode("latin-1")
    )
    return (
        normalized.replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
    )


def _wrap_text(text: str, *, font_size: float, max_width: float) -> list[str]:
    """Wrap paragraph text conservatively to fit within max_width points in Helvetica."""
    approx_char_width = font_size * 0.52
    max_chars = max(18, int(max_width / max(approx_char_width, 1.0)))
    lines: list[str] = []
    for paragraph in (text or "").splitlines() or [""]:
        stripped = paragraph.strip()
        if not stripped:
            lines.append("")
            continue
        lines.extend(
            textwrap.wrap(
                stripped,
                width=max_chars,
                break_long_words=True,
                break_on_hyphens=True,
            )
        )
    return lines or [""]


@dataclass(frozen=True)
class PDFSectionField:
    """Single key-value clinical datum rendered inside an A4 referral section."""

    label: str
    value: str
    status_tag: str


@dataclass(frozen=True)
class PDFSection:
    """Logical titled section of a referral document."""

    title: str
    fields: tuple[PDFSectionField, ...]


@dataclass(frozen=True)
class PDFReferralPacketSpec:
    """Complete structured specification required to render an institutional A4 PDF packet."""

    reference_number: str
    document_title: str
    generated_at_iso: str
    document_version: int
    draft_version: int
    referring_hospital_name: str
    referring_hospital_code: str
    referring_hospital_city: str
    receiving_hospital_name: str | None
    receiving_hospital_code: str | None
    requested_specialty: str
    urgency_level: str
    clinician_name: str
    clinician_role_label: str
    sections: tuple[PDFSection, ...]


class _PageCanvas:
    """Accumulates PDF drawing commands for a single A4 page."""

    def __init__(self) -> None:
        self.commands: list[str] = []

    def draw_rect_fill(self, x: float, y: float, w: float, h: float, rgb: tuple[float, float, float]) -> None:
        r, g, b = rgb
        self.commands.append(f"q {r:.3f} {g:.3f} {b:.3f} rg {x:.2f} {y:.2f} {w:.2f} {h:.2f} re f Q")

    def draw_rect_stroke(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        rgb: tuple[float, float, float],
        line_width: float = 0.6,
    ) -> None:
        r, g, b = rgb
        self.commands.append(
            f"q {line_width:.2f} w {r:.3f} {g:.3f} {b:.3f} RG {x:.2f} {y:.2f} {w:.2f} {h:.2f} re S Q"
        )

    def draw_line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        rgb: tuple[float, float, float],
        line_width: float = 0.6,
    ) -> None:
        r, g, b = rgb
        self.commands.append(
            f"q {line_width:.2f} w {r:.3f} {g:.3f} {b:.3f} RG {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S Q"
        )

    def draw_text(
        self,
        x: float,
        y: float,
        text: str,
        *,
        font: str = "F1",
        size: float = 9.5,
        rgb: tuple[float, float, float] = (0.08, 0.12, 0.18),
    ) -> None:
        r, g, b = rgb
        escaped = _pdf_escape(text)
        self.commands.append(
            f"BT /{font} {size:.2f} Tf {r:.3f} {g:.3f} {b:.3f} rg 1 0 0 1 {x:.2f} {y:.2f} Tm ({escaped}) Tj ET"
        )


def _draw_page_chrome(
    canvas: _PageCanvas,
    spec: PDFReferralPacketSpec,
    *,
    page_num: int,
    total_pages: int,
) -> None:
    """Draw institutional header banner and compliant audit footer on every A4 page."""
    # Top deep clinical teal header bar
    canvas.draw_rect_fill(0, A4_HEIGHT - 64.0, A4_WIDTH, 64.0, (0.059, 0.369, 0.349))
    canvas.draw_text(
        MARGIN_X,
        A4_HEIGHT - 28.0,
        "REFERRIX AI | CLINICAL PATIENT REFERRAL PACKET",
        font="F2",
        size=13.0,
        rgb=(1.0, 1.0, 1.0),
    )
    canvas.draw_text(
        MARGIN_X,
        A4_HEIGHT - 46.0,
        (
            f"Reference: {spec.reference_number}   |   "
            f"Doc v{spec.document_version} (Draft v{spec.draft_version})   |   "
            f"Generated UTC: {spec.generated_at_iso}"
        ),
        font="F1",
        size=8.5,
        rgb=(0.88, 0.96, 0.95),
    )

    # Bottom footer separator & disclaimer + page numbering
    canvas.draw_line(MARGIN_X, FOOTER_TOP_Y + 12.0, A4_WIDTH - MARGIN_X, FOOTER_TOP_Y + 12.0, (0.78, 0.82, 0.86), 0.7)
    canvas.draw_text(
        MARGIN_X,
        FOOTER_TOP_Y - 2.0,
        (
            "Informational clinical summary only. Not an automated clinical approval, medical signature, "
            "or hospital stamp."
        ),
        font="F3",
        size=7.5,
        rgb=(0.38, 0.43, 0.49),
    )
    canvas.draw_text(
        MARGIN_X,
        FOOTER_TOP_Y - 14.0,
        f"Ref: {spec.reference_number}  ·  Referring: {spec.referring_hospital_code}",
        font="F1",
        size=7.5,
        rgb=(0.45, 0.50, 0.56),
    )
    canvas.draw_text(
        A4_WIDTH - MARGIN_X - 58.0,
        FOOTER_TOP_Y - 14.0,
        f"Page {page_num} of {total_pages}",
        font="F2",
        size=8.0,
        rgb=(0.20, 0.25, 0.32),
    )


def _assemble_pdf_document(page_streams: list[bytes]) -> bytes:
    """Serialize PDF 1.4 objects, zlib content streams, xref offsets, and trailer cleanly."""
    objects: list[bytes] = []

    # 1: Catalog, 2: Pages, 3: F1 Helvetica, 4: F2 Helvetica-Bold, 5: F3 Helvetica-Oblique
    page_obj_ids = [6 + (i * 2) for i in range(len(page_streams))]
    kids_refs = " ".join(f"{pid} 0 R" for pid in page_obj_ids)

    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids_refs}] /Count {len(page_obj_ids)} >>".encode("ascii"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique /Encoding /WinAnsiEncoding >>")

    font_dict = "/Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >>"
    for idx, raw_stream in enumerate(page_streams):
        page_id = 6 + (idx * 2)
        content_id = page_id + 1
        page_dict = (
            f"<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 {A4_WIDTH:.2f} {A4_HEIGHT:.2f}] "
            f"/Resources << {font_dict} >> /Contents {content_id} 0 R >>"
        ).encode("ascii")
        compressed = zlib.compress(raw_stream, level=6)
        stream_obj = (
            f"<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
            + compressed
            + b"\nendstream"
        )
        objects.append(page_dict)
        objects.append(stream_obj)

    chunks: list[bytes] = [b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"]
    offsets: list[int] = [0]
    current_offset = len(chunks[0])

    for index, obj_body in enumerate(objects, start=1):
        offsets.append(current_offset)
        entry = f"{index} 0 obj\n".encode("ascii") + obj_body + b"\nendobj\n"
        chunks.append(entry)
        current_offset += len(entry)

    xref_offset = current_offset
    xref_lines = [f"xref\n0 {len(objects) + 1}\n".encode("ascii"), b"0000000000 65535 f \n"]
    for off in offsets[1:]:
        xref_lines.append(f"{off:010d} 00000 n \n".encode("ascii"))

    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")

    return b"".join(chunks + xref_lines + [trailer])


def render_referral_packet_pdf(spec: PDFReferralPacketSpec) -> bytes:
    """Render an institutional multi-page A4 PDF packet from structured referral data."""
    pages: list[_PageCanvas] = []

    def new_page() -> tuple[_PageCanvas, float]:
        canvas = _PageCanvas()
        pages.append(canvas)
        return canvas, HEADER_BOTTOM_Y

    canvas, cursor_y = new_page()

    # Executive facility & routing summary box on page 1
    box_height = 88.0
    box_y = cursor_y - box_height
    canvas.draw_rect_fill(MARGIN_X, box_y, CONTENT_WIDTH, box_height, (0.965, 0.980, 0.982))
    canvas.draw_rect_stroke(MARGIN_X, box_y, CONTENT_WIDTH, box_height, (0.76, 0.85, 0.85), 0.75)

    col2_x = MARGIN_X + (CONTENT_WIDTH / 2.0) + 8.0
    canvas.draw_text(MARGIN_X + 10.0, cursor_y - 16.0, "REFERRING FACILITY", font="F2", size=8.0, rgb=(0.059, 0.369, 0.349))
    canvas.draw_text(
        MARGIN_X + 10.0,
        cursor_y - 29.0,
        f"{spec.referring_hospital_name[:44]} ({spec.referring_hospital_code})",
        font="F2",
        size=9.5,
    )
    canvas.draw_text(MARGIN_X + 10.0, cursor_y - 42.0, f"City: {spec.referring_hospital_city}", font="F1", size=8.5, rgb=(0.28, 0.34, 0.40))

    dest_label = (
        f"{spec.receiving_hospital_name[:44]} ({spec.receiving_hospital_code})"
        if spec.receiving_hospital_name
        else "Pending Destination Hospital Selection"
    )
    canvas.draw_text(col2_x, cursor_y - 16.0, "RECEIVING FACILITY", font="F2", size=8.0, rgb=(0.059, 0.369, 0.349))
    canvas.draw_text(col2_x, cursor_y - 29.0, dest_label, font="F2", size=9.5)
    canvas.draw_text(
        col2_x,
        cursor_y - 42.0,
        f"Specialty: {spec.requested_specialty}  |  Urgency: {spec.urgency_level}",
        font="F1",
        size=8.5,
        rgb=(0.28, 0.34, 0.40),
    )

    canvas.draw_line(MARGIN_X + 10.0, box_y + 28.0, A4_WIDTH - MARGIN_X - 10.0, box_y + 28.0, (0.83, 0.89, 0.90), 0.5)
    canvas.draw_text(
        MARGIN_X + 10.0,
        box_y + 12.0,
        f"Prepared By: {spec.clinician_name} ({spec.clinician_role_label})   |   Title: {spec.document_title[:52]}",
        font="F1",
        size=8.5,
        rgb=(0.22, 0.28, 0.35),
    )

    cursor_y = box_y - 18.0

    # Clinical sections with automatic page-break management
    for section in spec.sections:
        if cursor_y < FOOTER_TOP_Y + 72.0:
            canvas, cursor_y = new_page()

        # Section banner bar
        canvas.draw_rect_fill(MARGIN_X, cursor_y - 18.0, CONTENT_WIDTH, 18.0, (0.918, 0.953, 0.953))
        canvas.draw_text(
            MARGIN_X + 8.0,
            cursor_y - 13.0,
            section.title.upper(),
            font="F2",
            size=9.0,
            rgb=(0.059, 0.369, 0.349),
        )
        cursor_y -= 30.0

        for field in section.fields:
            label_x = MARGIN_X + 6.0
            value_x = MARGIN_X + 154.0
            value_max_width = CONTENT_WIDTH - 160.0
            wrapped_lines = _wrap_text(field.value, font_size=9.0, max_width=value_max_width)
            block_height = max(14.0, len(wrapped_lines) * 12.5) + 12.0

            if cursor_y - block_height < FOOTER_TOP_Y + 26.0:
                canvas, cursor_y = new_page()
                canvas.draw_rect_fill(MARGIN_X, cursor_y - 18.0, CONTENT_WIDTH, 18.0, (0.918, 0.953, 0.953))
                canvas.draw_text(
                    MARGIN_X + 8.0,
                    cursor_y - 13.0,
                    f"{section.title.upper()} (CONTINUED)",
                    font="F2",
                    size=9.0,
                    rgb=(0.059, 0.369, 0.349),
                )
                cursor_y -= 30.0

            canvas.draw_text(label_x, cursor_y, field.label[:30], font="F2", size=8.8, rgb=(0.15, 0.20, 0.26))
            canvas.draw_text(
                label_x,
                cursor_y - 11.0,
                f"[{field.status_tag}]",
                font="F3",
                size=7.4,
                rgb=(0.40, 0.46, 0.52),
            )

            line_y = cursor_y
            for line in wrapped_lines:
                canvas.draw_text(
                    value_x,
                    line_y,
                    line,
                    font="F1",
                    size=9.0,
                    rgb=(0.09, 0.13, 0.19) if field.value != "Not provided" else (0.50, 0.55, 0.60),
                )
                line_y -= 12.0

            sep_y = min(line_y, cursor_y - 16.0) - 2.0
            canvas.draw_line(MARGIN_X, sep_y, A4_WIDTH - MARGIN_X, sep_y, (0.91, 0.93, 0.95), 0.4)
            cursor_y = sep_y - 12.0

        cursor_y -= 6.0

    # Render consistent headers and page numbers across all finalized pages
    total_pages = len(pages)
    rendered_streams: list[bytes] = []
    for idx, page_canvas in enumerate(pages, start=1):
        _draw_page_chrome(page_canvas, spec, page_num=idx, total_pages=total_pages)
        rendered_streams.append("\n".join(page_canvas.commands).encode("latin-1", errors="replace"))

    return _assemble_pdf_document(rendered_streams)
