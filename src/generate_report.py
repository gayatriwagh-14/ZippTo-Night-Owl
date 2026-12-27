"""Generate the evidence-based PDF report from pipeline outputs."""

from __future__ import annotations

import json
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    KeepTogether,
    LongTable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from src.analysis import CHART_DIR, CLEAN_DIR, REPORT_DIR, run_analysis


NAVY = colors.HexColor("#13233A")
TEAL = colors.HexColor("#12A89D")
GOLD = colors.HexColor("#F2B84B")
PALE = colors.HexColor("#F2F5F8")


def _paragraph(value: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)


def _draw_footer(canvas, document) -> None:
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor("#D7DEE7"))
    canvas.line(0.65 * inch, 0.55 * inch, 7.85 * inch, 0.55 * inch)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#66758A"))
    canvas.drawString(0.68 * inch, 0.35 * inch, "ZippTo Night Owl | India AI Open Round 2")
    canvas.drawRightString(7.82 * inch, 0.35 * inch, f"Page {document.page}")
    canvas.restoreState()


def generate_report() -> Path:
    result = run_analysis()
    metrics = result["metrics"]
    answers = pd.read_csv(REPORT_DIR / "answers.csv")
    quality = json.loads((CLEAN_DIR / "data_quality_report.json").read_text(encoding="utf-8"))
    clean = quality["cleaning_results"]

    pdf_path = REPORT_DIR / "final_report.pdf"
    document = SimpleDocTemplate(
        str(pdf_path),
        pagesize=letter,
        rightMargin=0.65 * inch,
        leftMargin=0.65 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.75 * inch,
        title="ZippTo Night Owl - Business Performance & Profitability Analysis",
        author="ZippTo Night Owl Analytics Project",
    )
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="ProjectTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=22,
            leading=27,
            textColor=NAVY,
            alignment=TA_CENTER,
            spaceAfter=12,
        )
    )
    styles.add(
        ParagraphStyle(
            name="Section",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=15,
            leading=19,
            textColor=NAVY,
            spaceBefore=10,
            spaceAfter=8,
        )
    )
    styles.add(
        ParagraphStyle(
            name="SmallBody",
            parent=styles["BodyText"],
            fontSize=8.5,
            leading=11,
            spaceAfter=5,
        )
    )
    styles.add(
        ParagraphStyle(
            name="AnswerCell",
            parent=styles["BodyText"],
            fontSize=7.5,
            leading=9.5,
        )
    )
    styles.add(
        ParagraphStyle(
            name="QuestionCell",
            parent=styles["BodyText"],
            fontSize=7.5,
            leading=9.5,
            textColor=NAVY,
        )
    )
    story = []
    story.append(Spacer(1, 0.65 * inch))
    story.append(_paragraph("ZippTo Night Owl", styles["ProjectTitle"]))
    story.append(
        _paragraph("Business Performance & Profitability Analysis", styles["Heading2"])
    )
    story.append(Spacer(1, 0.2 * inch))
    story.append(
        _paragraph(
            "India AI Open Round 2 | Data Analyst (Gen AI) Build | Analysis based on the provided 16-week dataset",
            styles["BodyText"],
        )
    )
    story.append(Spacer(1, 0.3 * inch))

    night_cm = metrics["contribution_components"]["Night"]["contribution_margin_per_order"]
    day_cm = metrics["contribution_components"]["Day"]["contribution_margin_per_order"]
    experiment_lift = metrics["experiment"]["lift_percentage"]
    if night_cm < 0:
        verdict = (
            f"Night operations are loss-making on the stated contribution basis: "
            f"INR {night_cm:,.2f} per night order, compared with INR {day_cm:,.2f} "
            "per day order."
        )
    elif night_cm > 0:
        verdict = (
            f"Night operations have positive contribution on the stated basis: "
            f"INR {night_cm:,.2f} per night order, compared with INR {day_cm:,.2f} "
            "per day order."
        )
    else:
        verdict = "Night operations are at break-even on the stated contribution basis."
    intro_table = Table(
        [
            [
                Paragraph(
                    f"<b>{metrics['night_order_percentage']:.2f}%</b><br/>night share",
                    styles["SmallBody"],
                ),
                Paragraph(
                    f"<b>{night_cm:,.2f}</b><br/>night margin / order (INR)",
                    styles["SmallBody"],
                ),
                Paragraph(
                    f"<b>{metrics['night_repeat_rate']:.2f}%</b><br/>night repeat rate",
                    styles["SmallBody"],
                ),
                Paragraph(
                    f"<b>{experiment_lift:+.2f}%</b><br/>experiment order-rate lift",
                    styles["SmallBody"],
                ),
            ]
        ],
        colWidths=[1.8 * inch] * 4,
    )
    intro_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), PALE),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#D7DEE7")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.white),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.extend([intro_table, Spacer(1, 0.2 * inch)])
    story.append(_paragraph(verdict, styles["BodyText"]))
    story.append(
        _paragraph(
            "Experiment lift is an observed difference in night orders per assigned user. "
            "No statistical significance or long-term habit claim is inferred.",
            styles["SmallBody"],
        )
    )
    story.append(PageBreak())

    story.append(_paragraph("1. Business problem and objectives", styles["Section"]))
    story.append(
        _paragraph(
            "ZippTo introduced midnight-to-4 AM grocery delivery in four cities and waived "
            "delivery fees for a randomized half of users. This report evaluates unit "
            "economics, service quality, customer repeat behavior, refunds, and the experiment "
            "with the supplied data. The analysis does not assume in advance that the service "
            "is profitable or unprofitable.",
            styles["BodyText"],
        )
    )
    story.append(
        _paragraph(
            "The objective is to answer the challenge's 12 questions using cleaned, delivered "
            "orders, corrected city names, IST-normalized timestamps, linked refunds, and the "
            "official cost inputs.",
            styles["BodyText"],
        )
    )
    story.append(_paragraph("2. Dataset and data-quality profile", styles["Section"]))
    story.append(
        _paragraph(
            "The supplied orders file contains "
            f"{clean['raw_order_rows']:,} rows; dimension, experiment, rider-hour cost, and "
            "cost-sheet files were also used. The order source spans 3 August through "
            f"{metrics['analysis_end_date']}.",
            styles["BodyText"],
        )
    )
    quality_rows = [
        ["Quality check", "Result"],
        ["Raw order rows", f"{clean['raw_order_rows']:,}"],
        ["Duplicate rows removed by order_id", f"{clean['duplicate_order_rows_removed']:,}"],
        ["Test rows removed", f"{clean['test_rows_removed']:,}"],
        [
            "Raw orders without customer-dimension match",
            f"{quality['input_profile']['relationships']['orders_without_customer']:,} (all test orders)",
        ],
        [
            "Raw missing promo_code values",
            f"{quality['input_profile']['orders']['missing_values']['promo_code']:,}",
        ],
        [
            "Raw missing delivered_minutes values",
            f"{quality['input_profile']['orders']['missing_values']['delivered_minutes']:,}",
        ],
        ["Clean delivered orders (all weeks)", f"{clean['delivered_orders_after_cleaning']:,}"],
        ["Raw UTC-stamped timestamp rows", f"{clean['raw_utc_stamped_rows']:,}"],
        ["Delivered missing delivery duration", f"{clean['delivered_missing_delivery_minutes']:,}"],
        ["Linked refund rows after deduplication", f"{clean['refund_rows_after_deduplication']:,}"],
    ]
    quality_table = Table(quality_rows, colWidths=[3.5 * inch, 3.5 * inch])
    quality_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D7DEE7")),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(quality_table)
    story.append(
        _paragraph(
            "Timestamp handling: legacy_pos values marked with Z were parsed as UTC and "
            "converted to Asia/Kolkata. Naive app timestamps were interpreted as already-IST "
            "and were not shifted. Cities were standardized using the supplied aliases. "
            "Duplicate IDs were removed before test/status filters. Refund rows have -R IDs "
            "and were linked to their delivered parent order.",
            styles["SmallBody"],
        )
    )

    story.append(_paragraph("3. Definitions and methodology", styles["Section"]))
    story.append(
        _paragraph(
            "Night is IST hour 00–03 inclusive; 04:00 is day. Since launch starts at "
            "2026-09-28 00:00 IST. Only unique, non-test, delivered orders form order "
            "denominators. Refund amounts are linked to original delivered orders, so city, "
            "day/night, and refund-rate attribution use the parent order's local timestamp.",
            styles["SmallBody"],
        )
    )
    story.append(
        _paragraph(
            "<b>Contribution method:</b> Net revenue = 0.22 × (GMV − discount + linked "
            "negative refund GMV) + delivery fee. Rider costs use the order's IST hour; "
            "packaging is INR 7 per delivered order. For every calendar night from launch "
            "through the last included order date, each night-enabled store incurs INR 2,300. "
            "The full fixed cost is deducted, including store-nights with zero orders. Night "
            "contribution per order is total night contribution divided by night delivered "
            "orders; day margin excludes night store costs.",
            styles["SmallBody"],
        )
    )
    story.append(
        _paragraph(
            f"On-time rate uses orders with both promised and delivered minutes recorded. "
            f"{metrics['on_time']['missing_observations']:,} since-launch rows with missing "
            "delivery duration are excluded, not imputed.",
            styles["SmallBody"],
        )
    )

    story.append(PageBreak())
    story.append(_paragraph("4. Exploratory analysis", styles["Section"]))
    for chart_name, title in (
        ("night_day_orders.png", "Order volume by operating period"),
        ("city_net_gmv.png", "Net GMV by city since launch"),
        ("contribution_margin.png", "Contribution margin per delivered order"),
        ("on_time_delivery.png", "Observed on-time delivery rate"),
        ("experiment_orders_per_user.png", "Experiment group night order frequency"),
    ):
        chart_path = CHART_DIR / chart_name
        if chart_path.exists():
            image = Image(str(chart_path), width=6.8 * inch, height=3.45 * inch)
            story.append(KeepTogether([_paragraph(title, styles["Heading3"]), image]))
            story.append(Spacer(1, 0.08 * inch))

    story.append(PageBreak())
    story.append(_paragraph("5. Answers to all 12 business questions", styles["Section"]))
    question_data = [
        [
            _paragraph("<b># / Business question</b>", styles["QuestionCell"]),
            _paragraph("<b>Calculation and actual answer</b>", styles["AnswerCell"]),
        ]
    ]
    for row in answers.itertuples(index=False):
        question_data.append(
            [
                _paragraph(
                    f"{row.question_number}. {row.business_question}",
                    styles["QuestionCell"],
                ),
                _paragraph(
                    f"<b>Calculation:</b> {escape(row.calculation_or_sql)}<br/>"
                    f"<b>Answer:</b> {escape(row.actual_answer)}<br/>"
                    f"<b>Interpretation:</b> {escape(row.interpretation)}",
                    styles["AnswerCell"],
                ),
            ]
        )
    question_table = LongTable(
        question_data,
        colWidths=[2.0 * inch, 5.0 * inch],
        repeatRows=1,
        splitByRow=1,
    )
    question_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D7DEE7")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(question_table)

    story.append(PageBreak())
    story.append(_paragraph("6. Business insights", styles["Section"]))
    lowest = metrics["city_night_margin"][0]
    experiment = metrics["experiment"]
    insights = [
        f"Night orders account for {metrics['night_order_percentage']:.2f}% of the delivered orders since launch.",
        f"Night contribution is INR {night_cm:,.2f} per order; day contribution is INR {day_cm:,.2f} per order under the stated cost method.",
        f"{lowest['city']} has the lowest city-level night contribution at INR {lowest['contribution_margin_per_order']:,.2f} per night order.",
        f"Night repeat rate is {metrics['night_repeat_rate']:.2f}% across {metrics['night_customers']:,} customers with at least one night order.",
        f"Free-delivery users placed {experiment['free_delivery_orders_per_user']:.4f} night orders per assigned user versus {experiment['control_orders_per_user']:.4f} in control (observed lift {experiment['lift_percentage']:+.2f}%).",
    ]
    for insight in insights:
        story.append(_paragraph("• " + insight, styles["BodyText"]))

    story.append(_paragraph("7. Recommendations", styles["Section"]))
    if night_cm < 0:
        recommendation = (
            f"Review night coverage in {lowest['city']} first, and test targeted staffing, "
            "store availability, and delivery-fee/promotion choices before expanding. "
            "Use store-night order density and city-level margins as guardrails; do not "
            "remove fixed store costs from the decision."
        )
    else:
        recommendation = (
            "Protect the positive night contribution while monitoring service quality, "
            "refund rates, and city-level variability. Expand coverage only where incremental "
            "demand does not dilute store-night economics."
        )
    story.append(_paragraph(recommendation, styles["BodyText"]))
    if experiment["lift_percentage"] > 0:
        story.append(
            _paragraph(
                "The free-delivery group shows a positive observed frequency difference. "
                "Evaluate margin per incremental order and uncertainty before making a broad "
                "promotion decision; this dataset summary does not contain a significance test.",
                styles["BodyText"],
            )
        )
    else:
        story.append(
            _paragraph(
                "The free-delivery group does not show a positive observed frequency lift. "
                "Avoid assuming that the fee waiver creates more night demand; assess the "
                "economics and uncertainty before changing the experiment.",
                styles["BodyText"],
            )
        )

    story.append(_paragraph("8. Limitations", styles["Section"]))
    for limitation in (
        "Missing delivered duration values are excluded from on-time percentages.",
        "Contribution uses the challenge's provided gross margin and cost inputs; it is not a full company P&L and excludes costs not present in the dataset.",
        "Refund rates and net revenue are based on available linked negative refund rows; no additional refund or payment-fee fields are supplied.",
        "The experiment comparison is an orders-per-assigned-user descriptive lift; this report does not estimate statistical significance, customer lifetime value, or long-term habit formation.",
        "Night fixed cost is charged for all enabled-store calendar nights in the since-launch data window, including zero-order nights, as specified by the challenge.",
    ):
        story.append(_paragraph("• " + limitation, styles["SmallBody"]))

    story.append(_paragraph("9. Conclusion", styles["Section"]))
    story.append(
        _paragraph(
            verdict
            + " The resulting decision should be grounded in city-level profitability, "
            "customer repeat behavior, service quality, and the measured experiment—not "
            "order volume alone.",
            styles["BodyText"],
        )
    )

    document.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    return pdf_path


if __name__ == "__main__":
    print(f"Generated {generate_report()}")
