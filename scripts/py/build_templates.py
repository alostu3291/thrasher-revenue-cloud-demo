"""Build the Thrasher-branded DocGen templates (.docx) from code.

    .venv/bin/python scripts/py/build_templates.py

Writes docgen/Thrasher_Proposal.docx (quote: RLMQuoteExtractBasic / RLMQuoteTransformBasic)
and docgen/Thrasher_Invoice.docx (invoice: BillingDocumentGenerationGetInvoiceDetails /
BillingDocumentGenerationTransformInvoiceDetails). Every {{token}} is written as a single run
so the DocGen engine can find it.
"""
import pathlib

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = pathlib.Path(__file__).resolve().parents[2]
LOGO = ROOT / "assets/thrasher-logo-color.png"
OUT = ROOT / "docgen"

NAVY, BLUE, ACCENT, GRAY, LIGHT = "003A5D", "0096C9", "CF411C", "505759", "E9F1F5"
FONT = "Arial"
COMPANY = "Thrasher Foundation Repair"
TAGLINE = "Foundation Repair · Basement Waterproofing · Concrete Lifting"
PORTAL = "trailsignup-7228fe0f137932.my.site.com/billing"


def rgb(hex_):
    return RGBColor.from_string(hex_)


def shade(cell, hex_):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_)
    tc_pr.append(shd)


def borders(table, color="D5DEE4", inside=True):
    tbl_pr = table._tbl.tblPr
    el = OxmlElement("w:tblBorders")
    edges = ["top", "left", "bottom", "right"] + (["insideH", "insideV"] if inside else [])
    for edge in edges:
        b = OxmlElement(f"w:{edge}")
        b.set(qn("w:val"), "single" if edge in ("top", "bottom", "insideH") else "nil")
        b.set(qn("w:sz"), "4")
        b.set(qn("w:color"), color)
        el.append(b)
    tbl_pr.append(el)


def no_borders(table):
    tbl_pr = table._tbl.tblPr
    el = OxmlElement("w:tblBorders")
    for edge in ["top", "left", "bottom", "right", "insideH", "insideV"]:
        b = OxmlElement(f"w:{edge}")
        b.set(qn("w:val"), "nil")
        el.append(b)
    tbl_pr.append(el)


def bar(paragraph, hex_, size=18):
    p_pr = paragraph._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:color"), hex_)
    bdr.append(bottom)
    p_pr.append(bdr)


def write(container, text, size=9.5, bold=False, color=GRAY, align=None, space_after=2, caps=False):
    p = container.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.space_before = Pt(0)
    if align:
        p.alignment = align
    if text:
        r = p.add_run(text.upper() if caps else text)
        r.font.size, r.font.bold, r.font.color.rgb, r.font.name = Pt(size), bold, rgb(color), FONT
    return p


def cell_text(cell, text, **kw):
    cell.paragraphs[0].text = ""
    first = cell.paragraphs[0]
    lines = text.split("\n")
    p = first
    for i, line in enumerate(lines):
        if i:
            p = cell.add_paragraph()
        p.paragraph_format.space_after = Pt(kw.get("space_after", 1))
        p.paragraph_format.space_before = Pt(0)
        if kw.get("align"):
            p.alignment = kw["align"]
        r = p.add_run(line)
        r.font.size = Pt(kw.get("size", 9))
        r.font.bold = kw.get("bold", False)
        r.font.color.rgb = rgb(kw.get("color", GRAY))
        r.font.name = FONT
    return cell


def base_document():
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name, st.font.size = FONT, Pt(9.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    sec.left_margin = sec.right_margin = Inches(0.7)
    sec.top_margin, sec.bottom_margin = Inches(0.55), Inches(0.6)
    sec.header_distance, sec.footer_distance = Inches(0.3), Inches(0.3)
    footer = sec.footer
    fp = footer.paragraphs[0]
    bar(fp, ACCENT, 12)
    fp2 = footer.add_paragraph()
    fp2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp2.add_run(f"{COMPANY}  ·  Omaha, Nebraska  ·  gothrasher.com")
    r.font.size, r.font.color.rgb, r.font.name, r.font.bold = Pt(8), rgb(NAVY), FONT, True
    fp3 = footer.add_paragraph()
    fp3.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp3.add_run(TAGLINE)
    r.font.size, r.font.color.rgb, r.font.name = Pt(7.5), rgb(GRAY), FONT
    return doc


def masthead(doc, title, rows):
    t = doc.add_table(rows=1, cols=2)
    no_borders(t)
    left, right = t.rows[0].cells
    left.width, right.width = Inches(3.6), Inches(3.5)
    left.paragraphs[0].add_run().add_picture(str(LOGO), width=Inches(2.6))
    write(left, TAGLINE, size=7.5, color=GRAY, space_after=0)
    cell_text(right, title, size=20, bold=True, color=NAVY, align=WD_ALIGN_PARAGRAPH.RIGHT, space_after=4)
    for label, token in rows:
        p = right.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p.paragraph_format.space_after = Pt(1)
        a = p.add_run(f"{label}  ")
        a.font.size, a.font.color.rgb, a.font.name, a.font.bold = Pt(8.5), rgb(GRAY), FONT, True
        b = p.add_run(token)
        b.font.size, b.font.color.rgb, b.font.name = Pt(8.5), rgb(NAVY), FONT
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(8)
    bar(p, NAVY, 18)


def heading(doc, text, color=NAVY):
    p = write(doc, text, size=10.5, bold=True, color=color, space_after=4, caps=True)
    p.paragraph_format.space_before = Pt(10)
    return p


def header_row(table, labels, aligns):
    for cell, label, al in zip(table.rows[0].cells, labels, aligns):
        cell_text(cell, label, size=8, bold=True, color="FFFFFF", align=al)
        shade(cell, NAVY)


def two_blocks(doc, left_title, left_lines, right_title, right_lines):
    t = doc.add_table(rows=1, cols=2)
    no_borders(t)
    for cell, title, lines in ((t.rows[0].cells[0], left_title, left_lines),
                               (t.rows[0].cells[1], right_title, right_lines)):
        shade(cell, LIGHT)
        cell_text(cell, title, size=8, bold=True, color=BLUE, space_after=3)
        for i, line in enumerate(lines):
            write(cell, line, size=9.5, bold=(i == 0), color=NAVY if i == 0 else GRAY, space_after=1)
    return t


def totals(doc, rows, strong_last=True):
    t = doc.add_table(rows=len(rows), cols=2)
    t.alignment = WD_TABLE_ALIGNMENT.RIGHT
    no_borders(t)
    for i, (label, token) in enumerate(rows):
        last = strong_last and i == len(rows) - 1
        a, b = t.rows[i].cells
        a.width, b.width = Inches(2.0), Inches(1.4)
        cell_text(a, label, size=10 if last else 9, bold=last, color="FFFFFF" if last else GRAY,
                  align=WD_ALIGN_PARAGRAPH.RIGHT)
        cell_text(b, token, size=11 if last else 9, bold=True, color="FFFFFF" if last else NAVY,
                  align=WD_ALIGN_PARAGRAPH.RIGHT)
        if last:
            shade(a, NAVY)
            shade(b, NAVY)
    return t


def callout(doc, title, lines, accent=ACCENT):
    t = doc.add_table(rows=1, cols=1)
    no_borders(t)
    c = t.rows[0].cells[0]
    shade(c, "FFF4EF" if accent == ACCENT else LIGHT)
    tc_pr = c._tc.get_or_add_tcPr()
    tb = OxmlElement("w:tcBorders")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "24")
    left.set(qn("w:color"), accent)
    tb.append(left)
    tc_pr.append(tb)
    cell_text(c, title, size=9.5, bold=True, color=accent if accent != BLUE else NAVY, space_after=3)
    for line in lines:
        write(c, line, size=8.5, color=GRAY, space_after=2)
    return t


def proposal():
    doc = base_document()
    masthead(doc, "Proposal & Agreement", [
        ("Proposal", "{{QuoteNumber}}"),
        ("Prepared", "{{CreatedDate}}"),
        ("Valid through", "{{ExpirationDate}}"),
    ])
    two_blocks(doc,
               "PREPARED FOR", ["{{AccountName}}", "{{BillingStreet}}",
                                "{{BillingCity}}, {{BillingState}} {{BillingPostalCode}}"],
               "PREPARED BY", ["{{SalesRep}}", "Design Specialist, " + COMPANY, "Omaha, Nebraska"])

    heading(doc, "Scope of work")
    cols = ["Scope", "Qty", "List price", "Discount %", "Price", "Total"]
    right = WD_ALIGN_PARAGRAPH.RIGHT
    aligns = [None, WD_ALIGN_PARAGRAPH.CENTER, right, WD_ALIGN_PARAGRAPH.CENTER, right, right]
    t = doc.add_table(rows=2, cols=len(cols))
    borders(t)
    header_row(t, cols, aligns)
    row = ["{{#Line}}{{ProductName}}", "{{Quantity}}", "{{ListPrice}}", "{{Discount}}",
           "{{NetUnitPrice}}", "{{NetTotalPrice}}{{/Line}}"]
    for cell, token, al in zip(t.rows[1].cells, row, aligns):
        cell_text(cell, token, size=9, color=NAVY, align=al)
    widths = [2.6, 0.5, 1.0, 0.85, 1.0, 1.05]
    for r in t.rows:
        for cell, w in zip(r.cells, widths):
            cell.width = Inches(w)
    write(doc, "", space_after=4)
    totals(doc, [("Project total", "{{GrandTotal}}")])

    heading(doc, "Payment schedule")
    t = doc.add_table(rows=3, cols=3)
    borders(t)
    header_row(t, ["Milestone", "When it's billed", "Share of each scope"], [None, None, right])
    for i, (m, w, s) in enumerate([
        ("Deposit", "When you sign this agreement", "20%"),
        ("Completion", "When the crew finishes that scope and you've walked it with us", "80%"),
    ], start=1):
        cell_text(t.rows[i].cells[0], m, size=9, bold=True, color=NAVY)
        cell_text(t.rows[i].cells[1], w, size=9)
        cell_text(t.rows[i].cells[2], s, size=9, bold=True, color=NAVY, align=right)
    for r in t.rows:
        for cell, w in zip(r.cells, [1.4, 4.4, 1.3]):
            cell.width = Inches(w)
    write(doc, "", space_after=4)
    callout(doc, "What happens next", [
        "1.  Sign and pay your 20% deposit. Your project is scheduled as soon as the deposit posts.",
        "2.  Our crew installs each scope of work. You can follow every stage in your Thrasher customer "
        f"portal ({PORTAL}).",
        "3.  When a scope is complete we walk it with you, then send the completion invoice for the "
        "remaining 80%.",
    ], accent=BLUE)
    write(doc, "", space_after=4)
    callout(doc, "Changes to your project", [
        "Changes after signing are made by written change order. If a change reduces the work, the "
        "difference is credited against your completion invoice. You never pay for work we didn't do.",
        "Special financing offers can't be combined with same-day discounts.",
    ])

    heading(doc, "Acceptance")
    write(doc, "By signing below you accept this proposal, the scope of work and the payment schedule above.",
          size=8.5, space_after=10)
    t = doc.add_table(rows=2, cols=2)
    no_borders(t)
    for col, who in enumerate(["Homeowner", COMPANY]):
        c = t.rows[0].cells[col]
        cell_text(c, "\n\n________________________________________", size=9, color=NAVY)
        cell_text(t.rows[1].cells[col], f"{who}        Date ____________", size=8, bold=True, color=GRAY)
    doc.save(OUT / "Thrasher_Proposal.docx")


def invoice():
    doc = base_document()
    masthead(doc, "Invoice", [
        ("Invoice", "{{InvoiceNumber}}"),
        ("Date", "{{InvoiceDate}}"),
        ("Due", "{{InvoiceDueDate}}"),
    ])
    two_blocks(doc,
               "BILL TO", ["{{AccountName}}", "{{BillingStreet}}",
                           "{{BillingCity}}, {{BillingState}} {{BillingPostalCode}}",
                           "{{AccountContact}}  ·  {{AccountEmail}}"],
               "PROJECT ADDRESS", ["{{AccountName}}", "{{ShippingStreet}}",
                                   "{{ShippingCity}}, {{ShippingState}} {{ShippingPostalCode}}"])

    heading(doc, "Work billed on this invoice")
    cols = ["Scope of work", "Service period", "Tax", "Amount"]
    right = WD_ALIGN_PARAGRAPH.RIGHT
    aligns = [None, None, right, right]
    t = doc.add_table(rows=2, cols=len(cols))
    borders(t)
    header_row(t, cols, aligns)
    row = ["{{#InvoiceLines}}{{ProductName}}", "{{StartDate}} – {{EndDate}}", "{{Tax}}",
           "{{Subtotal}}{{/InvoiceLines}}"]
    for cell, token, al in zip(t.rows[1].cells, row, aligns):
        cell_text(cell, token, size=9, color=NAVY, align=al)
    for r in t.rows:
        for cell, w in zip(r.cells, [3.3, 1.9, 0.8, 1.1]):
            cell.width = Inches(w)
    write(doc, "", space_after=4)
    totals(doc, [
        ("Invoice total", "{{SubTotal}}"),
        ("Tax", "{{TotalTax}}"),
        ("Credits applied", "{{NetCreditsApplied}}"),
        ("Balance due", "{{TotalAmnt}}"),
    ])
    write(doc, "", space_after=6)
    callout(doc, "How to pay", [
        f"Pay online any time in your Thrasher customer portal: {PORTAL}",
        "The portal also shows your agreement, each stage of the work, every invoice and every payment.",
        "Please include the invoice number with any check payment.",
    ], accent=BLUE)
    write(doc, "", space_after=4)
    callout(doc, "About your billing", [
        "Thrasher bills each scope of work in two milestones: a 20% deposit when you sign and 80% when "
        "the work is complete. Credits from approved change orders are applied to your next invoice.",
    ])
    write(doc, "", space_after=8)
    write(doc, "Thank you for trusting Thrasher with your home.", size=10, bold=True, color=NAVY,
          align=WD_ALIGN_PARAGRAPH.CENTER)
    doc.save(OUT / "Thrasher_Invoice.docx")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    proposal()
    invoice()
    print("built", OUT / "Thrasher_Proposal.docx", OUT / "Thrasher_Invoice.docx")
