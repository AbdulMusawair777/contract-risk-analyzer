"""
Generates downloadable PDF and DOCX risk assessment reports from a
completed analysis record.
"""
import os
import uuid
from datetime import datetime, timezone

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
)
from docx import Document as DocxDocument
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH

from core.database import get_connection, init_db

REPORTS_DIR = os.environ.get("REPORTS_DIR", "data/reports")

SEVERITY_COLORS = {
    "critical": colors.HexColor("#7f1d1d"),
    "high": colors.HexColor("#b91c1c"),
    "medium": colors.HexColor("#b45309"),
    "low": colors.HexColor("#15803d"),
}

SEVERITY_COLORS_DOCX = {
    "critical": RGBColor(0x7f, 0x1d, 0x1d),
    "high": RGBColor(0xb9, 0x1c, 0x1c),
    "medium": RGBColor(0xb4, 0x53, 0x09),
    "low": RGBColor(0x15, 0x80, 0x3d),
}


def _reports_dir():
    os.makedirs(REPORTS_DIR, exist_ok=True)
    return REPORTS_DIR


def _record_report(document_id: int, fmt: str, file_path: str):
    init_db()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO reports (document_id, format, file_path, generated_at) VALUES (?, ?, ?, ?)",
            (document_id, fmt, file_path, datetime.now(timezone.utc).isoformat()),
        )


def generate_pdf_report(document: dict, analysis: dict) -> str:
    filename = f"report_{document['id']}_{uuid.uuid4().hex[:8]}.pdf"
    file_path = os.path.join(_reports_dir(), filename)

    doc = SimpleDocTemplate(file_path, pagesize=letter, topMargin=0.75 * inch, bottomMargin=0.75 * inch)
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle("TitleCustom", parent=styles["Title"], fontSize=20, spaceAfter=6)
    h2_style = ParagraphStyle("H2Custom", parent=styles["Heading2"], fontSize=14, spaceBefore=16, spaceAfter=8,
                               textColor=colors.HexColor("#1e293b"))
    body_style = ParagraphStyle("BodyCustom", parent=styles["Normal"], fontSize=10, leading=14, spaceAfter=6)
    meta_style = ParagraphStyle("MetaCustom", parent=styles["Normal"], fontSize=9, textColor=colors.grey)

    elements = []

    elements.append(Paragraph("AI Contract Risk Assessment Report", title_style))
    elements.append(Paragraph(f"Document: {document['filename']}", meta_style))
    elements.append(Paragraph(f"Generated: {datetime.now(timezone.utc).strftime('%B %d, %Y at %H:%M UTC')}", meta_style))
    elements.append(Spacer(1, 16))

    # Risk score banner
    score = analysis.get("overall_risk_score", 0)
    score_label = "LOW RISK" if score < 30 else "MODERATE RISK" if score < 60 else "HIGH RISK" if score < 80 else "CRITICAL RISK"
    score_color = colors.HexColor("#15803d") if score < 30 else colors.HexColor("#b45309") if score < 60 else colors.HexColor("#b91c1c")
    score_table = Table([[f"Overall Risk Score: {score:.0f}/100  —  {score_label}"]], colWidths=[6.5 * inch])
    score_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), score_color),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 12),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    elements.append(score_table)
    elements.append(Spacer(1, 12))

    # Executive summary
    elements.append(Paragraph("Executive Summary", h2_style))
    elements.append(Paragraph(analysis.get("executive_summary") or "Not available.", body_style))

    # Contract details
    elements.append(Paragraph("Contract Details", h2_style))
    details_data = [
        ["Contract Type", analysis.get("contract_type") or "Not identified"],
        ["Parties", ", ".join(analysis.get("parties", [])) or "Not identified"],
        ["Effective Date", analysis.get("effective_date") or "Not specified"],
        ["Expiry Date", analysis.get("expiry_date") or "Not specified"],
    ]
    details_table = Table(details_data, colWidths=[1.8 * inch, 4.7 * inch])
    details_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f5f9")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    elements.append(details_table)
    elements.append(Spacer(1, 12))

    # Key clauses
    elements.append(Paragraph("Clause Analysis", h2_style))
    for label, key in [
        ("Payment Terms", "payment_terms"),
        ("Renewal Clause", "renewal_clause"),
        ("Confidentiality Clause", "confidentiality_clause"),
        ("Termination Clause", "termination_clause"),
        ("Responsibilities", "responsibilities"),
    ]:
        value = analysis.get(key)
        if value:
            elements.append(Paragraph(f"<b>{label}:</b> {value}", body_style))

    # Risk findings
    elements.append(PageBreak())
    elements.append(Paragraph("AI Risk Assessment — Detailed Findings", h2_style))
    findings = analysis.get("findings", [])
    if not findings:
        elements.append(Paragraph("No specific risks were flagged by the AI system.", body_style))
    for f in findings:
        sev = f.get("severity", "medium")
        color = SEVERITY_COLORS.get(sev, colors.grey)
        header = Table([[f"[{sev.upper()}] {f.get('title', '')}"]], colWidths=[6.5 * inch])
        header.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), color),
            ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
            ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ]))
        elements.append(header)
        elements.append(Spacer(1, 4))
        elements.append(Paragraph(f.get("description", ""), body_style))
        elements.append(Paragraph(f"<i>Confidence: {f.get('confidence_score', 0) * 100:.0f}%</i>", meta_style))
        if f.get("source_excerpt"):
            excerpt_style = ParagraphStyle("Excerpt", parent=body_style, leftIndent=12, textColor=colors.grey, fontSize=9)
            elements.append(Paragraph(f"\u201c{f['source_excerpt']}\u201d", excerpt_style))
        elements.append(Spacer(1, 10))

    # Recommendations
    elements.append(Paragraph("Recommended Actions", h2_style))
    recommendations = analysis.get("recommended_actions", [])
    if recommendations:
        for rec in recommendations:
            elements.append(Paragraph(f"• {rec}", body_style))
    else:
        elements.append(Paragraph("No specific recommendations generated.", body_style))

    doc.build(elements)
    _record_report(document["id"], "pdf", file_path)
    return file_path


def generate_docx_report(document: dict, analysis: dict) -> str:
    filename = f"report_{document['id']}_{uuid.uuid4().hex[:8]}.docx"
    file_path = os.path.join(_reports_dir(), filename)

    doc = DocxDocument()

    title = doc.add_heading("AI Contract Risk Assessment Report", level=0)
    meta = doc.add_paragraph()
    meta.add_run(f"Document: {document['filename']}\n").italic = True
    meta.add_run(f"Generated: {datetime.now(timezone.utc).strftime('%B %d, %Y at %H:%M UTC')}").italic = True

    score = analysis.get("overall_risk_score", 0)
    score_label = "LOW RISK" if score < 30 else "MODERATE RISK" if score < 60 else "HIGH RISK" if score < 80 else "CRITICAL RISK"
    score_para = doc.add_paragraph()
    score_run = score_para.add_run(f"Overall Risk Score: {score:.0f}/100 — {score_label}")
    score_run.bold = True
    score_run.font.size = Pt(14)
    score_run.font.color.rgb = (
        RGBColor(0x15, 0x80, 0x3d) if score < 30 else
        RGBColor(0xb4, 0x53, 0x09) if score < 60 else
        RGBColor(0xb9, 0x1c, 0x1c)
    )

    doc.add_heading("Executive Summary", level=1)
    doc.add_paragraph(analysis.get("executive_summary") or "Not available.")

    doc.add_heading("Contract Details", level=1)
    table = doc.add_table(rows=4, cols=2)
    table.style = "Light Grid Accent 1"
    details = [
        ("Contract Type", analysis.get("contract_type") or "Not identified"),
        ("Parties", ", ".join(analysis.get("parties", [])) or "Not identified"),
        ("Effective Date", analysis.get("effective_date") or "Not specified"),
        ("Expiry Date", analysis.get("expiry_date") or "Not specified"),
    ]
    for i, (label, value) in enumerate(details):
        table.cell(i, 0).text = label
        table.cell(i, 1).text = str(value)

    doc.add_heading("Clause Analysis", level=1)
    for label, key in [
        ("Payment Terms", "payment_terms"),
        ("Renewal Clause", "renewal_clause"),
        ("Confidentiality Clause", "confidentiality_clause"),
        ("Termination Clause", "termination_clause"),
        ("Responsibilities", "responsibilities"),
    ]:
        value = analysis.get(key)
        if value:
            p = doc.add_paragraph()
            p.add_run(f"{label}: ").bold = True
            p.add_run(str(value))

    doc.add_page_break()
    doc.add_heading("AI Risk Assessment — Detailed Findings", level=1)
    findings = analysis.get("findings", [])
    if not findings:
        doc.add_paragraph("No specific risks were flagged by the AI system.")
    for f in findings:
        sev = f.get("severity", "medium")
        p = doc.add_paragraph()
        run = p.add_run(f"[{sev.upper()}] {f.get('title', '')}")
        run.bold = True
        run.font.color.rgb = SEVERITY_COLORS_DOCX.get(sev, RGBColor(0x40, 0x40, 0x40))
        doc.add_paragraph(f.get("description", ""))
        conf_p = doc.add_paragraph()
        conf_p.add_run(f"Confidence: {f.get('confidence_score', 0) * 100:.0f}%").italic = True
        if f.get("source_excerpt"):
            excerpt_p = doc.add_paragraph(f"\u201c{f['source_excerpt']}\u201d")
            excerpt_p.paragraph_format.left_indent = Inches(0.3)
        doc.add_paragraph()

    doc.add_heading("Recommended Actions", level=1)
    recommendations = analysis.get("recommended_actions", [])
    if recommendations:
        for rec in recommendations:
            doc.add_paragraph(rec, style="List Bullet")
    else:
        doc.add_paragraph("No specific recommendations generated.")

    doc.save(file_path)
    _record_report(document["id"], "docx", file_path)
    return file_path


def get_reports_for_document(document_id: int) -> list:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM reports WHERE document_id = ? ORDER BY generated_at DESC", (document_id,)
        ).fetchall()
    return [dict(r) for r in rows]
