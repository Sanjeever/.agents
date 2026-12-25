"""国内正式书面报告风格的 Word 样式配置。

配合 office-files 技能的 references/word.md 使用。直接修改 Word 内置样式
（Normal、Heading 1-9、Title、Caption、Header、Footer、Table Grid），
使后续在 Word 中新增同级标题或正文段落时保持相同格式。
"""

from __future__ import annotations

import re
from pathlib import Path
from zipfile import ZipFile

from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from lxml import etree

LATIN_FONT = "Times New Roman"
BODY_CJK_FONT = "宋体"
HEADING_CJK_FONT = "黑体"
BLACK_HEX = "000000"

BODY_PT = 12.0  # 小四
BODY_LINE_SPACING = 1.5
FIRST_LINE_CHARS = 200  # 首行缩进 2 字符

# (级别, 字号 pt, 加粗, 段前 pt, 段后 pt, 对齐)
HEADING_SPECS = (
    (1, 16.0, True, 18.0, 12.0, WD_ALIGN_PARAGRAPH.CENTER),  # 三号
    (2, 14.0, True, 12.0, 6.0, WD_ALIGN_PARAGRAPH.LEFT),  # 四号
    (3, 12.0, True, 10.0, 4.0, WD_ALIGN_PARAGRAPH.LEFT),  # 小四
    (4, 12.0, True, 8.0, 4.0, WD_ALIGN_PARAGRAPH.LEFT),
)
DEFAULT_HEADING_SPEC = (12.0, True, 8.0, 4.0, WD_ALIGN_PARAGRAPH.LEFT)

TABLE_PT = 10.5  # 五号
TABLE_STYLE_NAME = "表格文字"
HEADER_FOOTER_PT = 9.0  # 小五
PAGE_WIDTH_CM = 21.0
PAGE_HEIGHT_CM = 29.7
MARGIN_TB_CM = 2.54
MARGIN_LR_CM = 3.17
HEADER_FOOTER_DISTANCE_CM = 1.5


def _clean_rpr(rpr):
    """去掉主题字体、主题色、底纹、高亮和字符边框。"""
    for rfonts in rpr.findall(qn("w:rFonts")):
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            rfonts.attrib.pop(qn(attr), None)
    for color in rpr.findall(qn("w:color")):
        for attr in ("w:themeColor", "w:themeShade", "w:themeTint"):
            color.attrib.pop(qn(attr), None)
        color.set(qn("w:val"), BLACK_HEX)
    for tag in ("w:shd", "w:highlight", "w:bdr"):
        for el in rpr.findall(qn(tag)):
            rpr.remove(el)


def _set_font(rpr, *, latin, east_asia, size_pt, bold):
    _clean_rpr(rpr)
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:cs"), latin)
    rfonts.set(qn("w:eastAsia"), east_asia)

    color = rpr.get_or_add_color()
    color.set(qn("w:val"), BLACK_HEX)

    rpr.get_or_add_sz().set(qn("w:val"), str(int(round(size_pt * 2))))
    szcs = rpr.find(qn("w:szCs"))
    if szcs is not None:
        szcs.set(qn("w:val"), str(int(round(size_pt * 2))))

    if bold:
        rpr.get_or_add_b()
        rpr.get_or_add_bCs()
    else:
        rpr._remove_b()
        rpr._remove_bCs()
    rpr._remove_i()
    rpr._remove_iCs()


def _set_paragraph(
    style, *, align, line_spacing, before_pt, after_pt, first_line_chars, font_pt
):
    pf = style.paragraph_format
    pf.alignment = align
    pf.space_before = Pt(before_pt)
    pf.space_after = Pt(after_pt)
    pf.line_spacing = line_spacing

    ppr = style.element.get_or_add_pPr()
    for tag in ("w:pBdr", "w:shd"):
        for el in ppr.findall(qn(tag)):
            ppr.remove(el)

    ind = ppr.get_or_add_ind()
    for attr in (
        "w:left",
        "w:leftChars",
        "w:right",
        "w:rightChars",
        "w:hanging",
        "w:hangingChars",
    ):
        ind.attrib.pop(qn(attr), None)
    if first_line_chars:
        ind.set(qn("w:firstLineChars"), str(first_line_chars))
        ind.set(qn("w:firstLine"), str(int(round(font_pt * 20 * first_line_chars / 100))))
    else:
        ind.set(qn("w:firstLineChars"), "0")
        ind.set(qn("w:firstLine"), "0")


def _find_style(doc, name, style_id=None):
    try:
        return doc.styles[name]
    except KeyError:
        pass
    if style_id:
        for style in doc.styles:
            if style.style_id == style_id:
                return style
    raise KeyError(name)


_THEME_ATTRS = (
    "themeColor",
    "themeFill",
    "themeTint",
    "themeShade",
    "themeFillTint",
    "themeFillShade",
)


def _strip_theme_from_tree(root):
    """清理一棵 styles 类 XML 树中的主题色、主题字体、底纹、边框和高亮。"""
    for rpr in root.iter(qn("w:rPr")):
        _clean_rpr(rpr)
    for tag in ("w:shd", "w:pBdr", "w:highlight"):
        for el in list(root.iter(qn(tag))):
            el.getparent().remove(el)
    for el in root.iter():
        for attr in _THEME_ATTRS:
            el.attrib.pop(qn(f"w:{attr}"), None)
        color = el.get(qn("w:color"))
        if color is not None and color != "auto":
            el.set(qn("w:color"), BLACK_HEX)


def _configure_doc_defaults(doc):
    styles_el = doc.styles.element
    rpr_default = (
        styles_el.find(qn("w:docDefaults")).find(qn("w:rPrDefault")).find(qn("w:rPr"))
    )
    _set_font(
        rpr_default,
        latin=LATIN_FONT,
        east_asia=BODY_CJK_FONT,
        size_pt=BODY_PT,
        bold=False,
    )
    lang = rpr_default.find(qn("w:lang"))
    if lang is not None:
        lang.set(qn("w:eastAsia"), "zh-CN")

    ppr_default = (
        styles_el.find(qn("w:docDefaults")).find(qn("w:pPrDefault")).find(qn("w:pPr"))
    )
    spacing = ppr_default.find(qn("w:spacing"))
    if spacing is None:
        spacing = OxmlElement("w:spacing")
        ppr_default.append(spacing)
    for attr, value in (
        ("w:before", "0"),
        ("w:after", "0"),
        ("w:line", "240"),
        ("w:lineRule", "auto"),
    ):
        spacing.set(qn(attr), value)


def _configure_normal(doc):
    style = _find_style(doc, "Normal", "Normal")
    _set_font(
        style.element.get_or_add_rPr(),
        latin=LATIN_FONT,
        east_asia=BODY_CJK_FONT,
        size_pt=BODY_PT,
        bold=False,
    )
    _set_paragraph(
        style,
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
        line_spacing=BODY_LINE_SPACING,
        before_pt=0.0,
        after_pt=0.0,
        first_line_chars=FIRST_LINE_CHARS,
        font_pt=BODY_PT,
    )


def _configure_headings(doc):
    for level in range(1, 10):
        spec = (
            HEADING_SPECS[level - 1]
            if level <= len(HEADING_SPECS)
            else (level, *DEFAULT_HEADING_SPEC)
        )
        _, size_pt, bold, before_pt, after_pt, align = spec
        style = _find_style(doc, f"Heading {level}", f"Heading{level}")
        _set_font(
            style.element.get_or_add_rPr(),
            latin="Times New Roman",
            east_asia=HEADING_CJK_FONT,
            size_pt=size_pt,
            bold=bold,
        )
        _set_paragraph(
            style,
            align=align,
            line_spacing=1.0,
            before_pt=before_pt,
            after_pt=after_pt,
            first_line_chars=0,
            font_pt=size_pt,
        )
        try:
            char_style = doc.styles[f"Heading {level} Char"]
        except KeyError:
            continue
        _set_font(
            char_style.element.get_or_add_rPr(),
            latin="Times New Roman",
            east_asia=HEADING_CJK_FONT,
            size_pt=size_pt,
            bold=bold,
        )


def _configure_title_and_caption(doc):
    if "Title" in doc.styles:
        style = _find_style(doc, "Title", "Title")
        _set_font(
            style.element.get_or_add_rPr(),
            latin=LATIN_FONT,
            east_asia=HEADING_CJK_FONT,
            size_pt=22.0,
            bold=True,
        )
        _set_paragraph(
            style,
            align=WD_ALIGN_PARAGRAPH.CENTER,
            line_spacing=1.0,
            before_pt=0.0,
            after_pt=12.0,
            first_line_chars=0,
            font_pt=22.0,
        )
    if "Subtitle" in doc.styles:
        style = _find_style(doc, "Subtitle", "Subtitle")
        _set_font(
            style.element.get_or_add_rPr(),
            latin=LATIN_FONT,
            east_asia=HEADING_CJK_FONT,
            size_pt=14.0,
            bold=False,
        )
        _set_paragraph(
            style,
            align=WD_ALIGN_PARAGRAPH.CENTER,
            line_spacing=1.0,
            before_pt=0.0,
            after_pt=12.0,
            first_line_chars=0,
            font_pt=14.0,
        )
    if "Caption" in doc.styles:
        style = _find_style(doc, "Caption", "Caption")
        _set_font(
            style.element.get_or_add_rPr(),
            latin=LATIN_FONT,
            east_asia=BODY_CJK_FONT,
            size_pt=TABLE_PT,
            bold=False,
        )
        _set_paragraph(
            style,
            align=WD_ALIGN_PARAGRAPH.CENTER,
            line_spacing=1.0,
            before_pt=3.0,
            after_pt=3.0,
            first_line_chars=0,
            font_pt=TABLE_PT,
        )


def _configure_header_footer_styles(doc):
    for name, style_id in (("Header", "Header"), ("Footer", "Footer")):
        try:
            style = _find_style(doc, name, style_id)
        except KeyError:
            continue
        _set_font(
            style.element.get_or_add_rPr(),
            latin=LATIN_FONT,
            east_asia=BODY_CJK_FONT,
            size_pt=HEADER_FOOTER_PT,
            bold=False,
        )
        _set_paragraph(
            style,
            align=WD_ALIGN_PARAGRAPH.CENTER,
            line_spacing=1.0,
            before_pt=0.0,
            after_pt=0.0,
            first_line_chars=0,
            font_pt=HEADER_FOOTER_PT,
        )


def _ensure_table_text_style(doc):
    try:
        style = doc.styles[TABLE_STYLE_NAME]
    except KeyError:
        style = doc.styles.add_style(TABLE_STYLE_NAME, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = doc.styles["Normal"]
        style.quick_style = True
    _set_font(
        style.element.get_or_add_rPr(),
        latin=LATIN_FONT,
        east_asia=BODY_CJK_FONT,
        size_pt=TABLE_PT,
        bold=False,
    )
    _set_paragraph(
        style,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        line_spacing=1.0,
        before_pt=0.0,
        after_pt=0.0,
        first_line_chars=0,
        font_pt=TABLE_PT,
    )
    return style


def _configure_table_style(doc):
    style = _find_style(doc, "Table Grid", "TableGrid")
    tblpr = style.element.find(qn("w:tblPr"))
    if tblpr is None:
        tblpr = OxmlElement("w:tblPr")
        style.element.append(tblpr)
    for shd in tblpr.findall(qn("w:shd")):
        tblpr.remove(shd)
    borders = tblpr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tblpr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = borders.find(qn(f"w:{edge}"))
        if el is None:
            el = OxmlElement(f"w:{edge}")
            borders.append(el)
        for attr in list(el.attrib):
            del el.attrib[attr]
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), BLACK_HEX)


def _add_page_number_field(paragraph):
    runs_el = []
    begin_run = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    begin_run._r.append(fld_begin)
    runs_el.append(begin_run)

    instr_run = paragraph.add_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    instr_run._r.append(instr)
    runs_el.append(instr_run)

    sep_run = paragraph.add_run()
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    sep_run._r.append(fld_sep)
    runs_el.append(sep_run)

    runs_el.append(paragraph.add_run("1"))

    end_run = paragraph.add_run()
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    end_run._r.append(fld_end)
    runs_el.append(end_run)
    return runs_el


def _configure_sections(doc, *, page_numbers):
    for section in doc.sections:
        section.page_width = Cm(PAGE_WIDTH_CM)
        section.page_height = Cm(PAGE_HEIGHT_CM)
        section.top_margin = Cm(MARGIN_TB_CM)
        section.bottom_margin = Cm(MARGIN_TB_CM)
        section.left_margin = Cm(MARGIN_LR_CM)
        section.right_margin = Cm(MARGIN_LR_CM)
        section.header_distance = Cm(HEADER_FOOTER_DISTANCE_CM)
        section.footer_distance = Cm(HEADER_FOOTER_DISTANCE_CM)

        header = section.header
        header.is_linked_to_previous = False
        for p in header.paragraphs:
            p.style = _find_style(doc, "Header", "Header")

        footer = section.footer
        footer.is_linked_to_previous = False
        has_page_field = any(
            "PAGE" in (el.text or "")
            for el in footer._element.iter(qn("w:instrText"))
        )
        paragraph = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
        paragraph.style = _find_style(doc, "Footer", "Footer")
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if page_numbers and not has_page_field:
            _add_page_number_field(paragraph)


def _strip_styles_with_effects(doc):
    for part in doc.part.package.iter_parts():
        if str(part.partname) != "/word/stylesWithEffects.xml":
            continue
        root = etree.fromstring(part.blob)
        _strip_theme_from_tree(root)
        part._blob = etree.tostring(
            root, xml_declaration=True, encoding="UTF-8", standalone=True
        )


def apply_formal_report_style(doc, *, page_numbers=True):
    """把文档样式配置为国内正式书面报告版式，返回传入的 doc。"""
    _strip_theme_from_tree(doc.styles.element)
    _strip_styles_with_effects(doc)
    _configure_doc_defaults(doc)
    _configure_normal(doc)
    _configure_headings(doc)
    _configure_title_and_caption(doc)
    _configure_header_footer_styles(doc)
    _ensure_table_text_style(doc)
    _configure_table_style(doc)
    _configure_sections(doc, page_numbers=page_numbers)
    return doc


def add_formal_body(doc, text=""):
    """新增正文段落，使用修改后的 Normal 样式（宋体小四、1.5 倍行距、首行缩进 2 字符）。"""
    return doc.add_paragraph(text)


def add_formal_table(doc, data, *, header=True, col_widths_cm=None):
    """新增纯黑白细框线表格。data 为二维序列，空值允许行长不齐。"""
    if not data:
        raise ValueError("表格数据不能为空")
    n_rows = len(data)
    n_cols = max(len(row) for row in data)
    table = doc.add_table(rows=n_rows, cols=n_cols)
    table.style = _find_style(doc, "Table Grid", "TableGrid")
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table_text_style = _ensure_table_text_style(doc)

    for ri, row in enumerate(data):
        for ci in range(n_cols):
            value = row[ci] if ci < len(row) else ""
            cell = table.cell(ri, ci)
            tcpr = cell._tc.get_or_add_tcPr()
            for shd in tcpr.findall(qn("w:shd")):
                tcpr.remove(shd)
            paragraph = cell.paragraphs[0]
            paragraph.style = table_text_style
            paragraph.alignment = (
                WD_ALIGN_PARAGRAPH.CENTER if header and ri == 0 else WD_ALIGN_PARAGRAPH.LEFT
            )
            run = paragraph.add_run(str(value))
            if header and ri == 0:
                run.bold = True

    if header:
        trpr = table.rows[0]._tr.get_or_add_trPr()
        trpr.append(OxmlElement("w:tblHeader"))

    if col_widths_cm:
        for row in table.rows:
            for ci, width in enumerate(col_widths_cm):
                if ci < n_cols:
                    row.cells[ci].width = Cm(width)
    return table


def check_formal_style(docx_path):
    """检查已保存的 docx 是否残留主题色、底纹、边框、高亮或非黑文字，返回问题列表。"""
    path = Path(docx_path)
    problems = []
    with ZipFile(path) as zf:
        parts = [
            name
            for name in zf.namelist()
            if name == "word/document.xml"
            or name == "word/styles.xml"
            or name == "word/stylesWithEffects.xml"
            or (name.startswith("word/header") and name.endswith(".xml"))
            or (name.startswith("word/footer") and name.endswith(".xml"))
        ]
        for name in parts:
            xml = zf.read(name).decode("utf-8")
            if "themeColor" in xml or "themeFill" in xml:
                problems.append(f"{name}: 含主题颜色引用")
            if "<w:shd" in xml:
                problems.append(f"{name}: 含底纹 shd")
            if "<w:pBdr" in xml:
                problems.append(f"{name}: 含段落边框 pBdr")
            if "<w:highlight" in xml:
                problems.append(f"{name}: 含文本高亮")
            colors = re.findall(r'<w:color [^>]*w:val="([^"]+)"', xml)
            colors += re.findall(r'w:color="([^"]+)"', xml)
            bad = sorted({c for c in colors if c not in ("auto", BLACK_HEX)})
            if bad:
                problems.append(f"{name}: 非黑色文字 {bad}")
    return problems
