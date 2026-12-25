"""Keep documents-v1 page text reproducible with the pinned pypdf layout engine."""

from pypdf import PageObject
from pypdf._page import _create_fonts, _get_font_resources, _get_page_resources
from pypdf._text_extraction import _layout_mode as layout
from pypdf._text_extraction._layout_mode._fixed_width_page import BTGroup
from pypdf.constants import FontFlags
from pypdf.generic import ContentStream


def page_text_v1(page: PageObject) -> str:
    stream: ContentStream | None = page.get_contents()
    if stream is None:
        return ""
    # The public layout mode does not expose the fallback glyph width. Keep
    # the version-specific calls here and adjust only this page's font objects.
    fonts: dict[str, layout.Font] = _create_fonts(_get_font_resources(_get_page_resources(page)))
    font: layout.Font
    for font in fonts.values():
        if font.sub_type == "Type0" and not font.character_widths.get(font.space_char):
            # v1 inferred a missing space from the final CID default width (/DW).
            # pypdf 7 infers it before applying /DW, shifting saved quote ranges.
            width: float = font.character_widths["default"]
            fixed: bool = bool(font.font_descriptor.flags & FontFlags.FIXED_PITCH)
            font.space_width = width if fixed else width // 2
    stream.forced_encoding = "bytes"
    groups: list[BTGroup] = layout.text_show_operations(
        iter(stream.operations), fonts, strip_rotated=False
    )
    if not groups:
        return ""
    return layout.fixed_width_page(
        layout.y_coordinate_groups(groups),
        layout.fixed_char_width(groups),
        space_vertically=True,
        font_height_weight=1,
    )
