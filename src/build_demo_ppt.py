from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from pptx import Presentation
from pptx.util import Inches, Pt


ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output"
ASSET = OUT / "ppt_assets"
ASSET.mkdir(exist_ok=True)


def df_to_image(df: pd.DataFrame, out_path: Path, title: str, max_rows: int = 12):
    d = df.head(max_rows).copy()
    if d.empty:
        d = pd.DataFrame({"Info": ["No data available"]})

    fig_h = 0.55 * (len(d) + 2)
    fig, ax = plt.subplots(figsize=(13, max(2.8, fig_h)))
    ax.axis("off")
    ax.set_title(title, fontsize=14, pad=10)

    table = ax.table(
        cellText=d.values,
        colLabels=d.columns,
        loc="center",
        cellLoc="center",
    )
    table.auto_set_font_size(False)
    table.set_fontsize(9)
    table.scale(1, 1.3)

    plt.tight_layout()
    fig.savefig(out_path, dpi=190)
    plt.close(fig)


def add_bullets(slide, title: str, bullets: list[str]):
    slide.shapes.title.text = title
    body = slide.shapes.placeholders[1].text_frame
    body.clear()
    for i, b in enumerate(bullets):
        if i == 0:
            body.text = b
            body.paragraphs[0].font.size = Pt(20)
        else:
            p = body.add_paragraph()
            p.text = b
            p.level = 0
            p.font.size = Pt(20)


def main():
    # Load output data
    kpis = pd.read_csv(OUT / "presentation_kpis.csv") if (OUT / "presentation_kpis.csv").exists() else pd.DataFrame()
    triggers = pd.read_csv(OUT / "procurement_triggers.csv") if (OUT / "procurement_triggers.csv").exists() else pd.DataFrame()
    risk = pd.read_csv(OUT / "activity_delay_risk_insights.csv") if (OUT / "activity_delay_risk_insights.csv").exists() else pd.DataFrame()
    demand = pd.read_csv(OUT / "time_phased_demand.csv") if (OUT / "time_phased_demand.csv").exists() else pd.DataFrame()

    # Build table snapshots
    if not kpis.empty:
        df_to_image(kpis, ASSET / "kpi_table.png", "Project KPI Summary", max_rows=15)

    if not triggers.empty:
        trigger_1 = triggers[triggers["prority"] == 1.0] if "prority" in triggers.columns else triggers[triggers["priority"] == 1]
        cols = [c for c in [
            "activity_id", "activity_name", "material_code", "material_description",
            "grouping", "lead_time_days", "trigger_date"
        ] if c in trigger_1.columns]
        df_to_image(trigger_1[cols], ASSET / "triggers_table.png", "Procurement Trigger Schedule", max_rows=12)

    if not risk.empty:
        cols = [c for c in [
            "task_code", "task_name", "delay_risk_score", "delay_risk_level",
            "material_count", "max_material_lt"
        ] if c in risk.columns]
        df_to_image(
            risk.sort_values("delay_risk_score", ascending=False)[cols],
            ASSET / "risk_table.png",
            "Top Delay-Risk Activities",
            max_rows=12
        )

    # Create presentation
    prs = Presentation()

    # Slide 1: Title
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "AI Procurement & Delay-Risk Decision System"
    s.placeholders[1].text = "Grouping-Based Material Matching\nHoliday-Aware Procurement Triggers\nCivil Engineering MSc Project"

    # Slide 2: Objectives
    s = prs.slides.add_slide(prs.slide_layouts[1])
    add_bullets(
        s,
        "Project Objectives",
        [
            "Match activities to materials using grouping-based classification",
            "Calculate procurement trigger dates accounting for holidays",
            "Use median lead times for risk-aware scheduling",
            "Score activity delay risk based on material complexity",
            "Provide dashboard for non-technical stakeholder review",
        ],
    )

    # Slide 3: Input Data
    s = prs.slides.add_slide(prs.slide_layouts[1])
    add_bullets(
        s,
        "Input Data Structure",
        [
            "File 1: RES_G.xlsx - Activity schedule with resource lists",
            "File 2: RES_G-Activity Resource Assignments.xlsx - Material quantities",
            "File 3: G_materials_list.xlsx - Material master data",
            "File 4: G_holiday-calendar_2022_2024.xlsx - Holiday exclusions",
            "File 5: material_codes.xlsx - Grouping & lead times",
        ],
    )

    # Slide 4: Processing Pipeline
    s = prs.slides.add_slide(prs.slide_layouts[1])
    add_bullets(
        s,
        "Data Processing Pipeline",
        [
            "Step 1: Filter material-only assignments from activities",
            "Step 2: Match resource lists against material groupings",
            "Step 3: Assign priority-1 material from matched group",
            "Step 4: Calculate median lead time from range",
            "Step 5: Calculate trigger date (activity start - lead time - holidays)",
            "Step 6: Generate scenario-based procurement schedules",
        ],
    )

    # Slide 5: KPI Summary
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Executive KPI Snapshot"
    kpi_img = ASSET / "kpi_table.png"
    if kpi_img.exists():
        s.shapes.add_picture(str(kpi_img), Inches(0.6), Inches(1.4), width=Inches(12.1))

    # Slide 6: Procurement Triggers
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Procurement Trigger Schedule"
    triggers_img = ASSET / "triggers_table.png"
    if triggers_img.exists():
        s.shapes.add_picture(str(triggers_img), Inches(0.4), Inches(1.3), width=Inches(12.5))

    # Slide 7: Procurement Triggers Chart
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Trigger Date Timeline (Top 6 Materials)"
    p = OUT / "graph_01_procurement_triggers.png"
    if p.exists():
        s.shapes.add_picture(str(p), Inches(0.5), Inches(1.3), width=Inches(12.3))

    # Slide 8: Materials per Activity
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Material Complexity Analysis"
    p = OUT / "graph_02_materials_per_activity.png"
    if p.exists():
        s.shapes.add_picture(str(p), Inches(0.5), Inches(1.3), width=Inches(12.3))

    # Slide 9: Lead Time Distribution
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Lead Time Distribution"
    p = OUT / "graph_03_lead_time_distribution.png"
    if p.exists():
        s.shapes.add_picture(str(p), Inches(0.5), Inches(1.3), width=Inches(12.3))

    # Slide 10: Time-Phased Demand
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Time-Phased Material Demand"
    p = OUT / "graph_01_time_phased_demand.png"
    if p.exists():
        s.shapes.add_picture(str(p), Inches(0.5), Inches(1.3), width=Inches(12.3))

    # Slide 11: Scenario Comparison
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Procurement Under Storage Scenarios"
    p = OUT / "graph_02_monthly_procurement_by_scenario.png"
    if p.exists():
        s.shapes.add_picture(str(p), Inches(0.5), Inches(1.3), width=Inches(12.3))

    # Slide 12: Inventory Dynamics
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Inventory vs Reorder Point (Medium Scenario)"
    p = OUT / "graph_03_inventory_vs_rop.png"
    if p.exists():
        s.shapes.add_picture(str(p), Inches(0.5), Inches(1.3), width=Inches(12.3))

    # Slide 13: Delay Risk Table
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Activity Delay-Risk Scoring"
    risk_img = ASSET / "risk_table.png"
    if risk_img.exists():
        s.shapes.add_picture(str(risk_img), Inches(0.4), Inches(1.3), width=Inches(12.5))

    # Slide 14: Top Risk Activities
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Top 15 Delay-Risk Activities"
    p = OUT / "graph_04_top_delay_risks.png"
    if p.exists():
        s.shapes.add_picture(str(p), Inches(0.5), Inches(1.3), width=Inches(12.3))

    # Slide 15: Risk Distribution
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Risk Score Distribution"
    p = OUT / "graph_05_delay_risk_distribution.png"
    if p.exists():
        s.shapes.add_picture(str(p), Inches(0.5), Inches(1.3), width=Inches(12.3))

    # Slide 16: Key Assumptions
    s = prs.slides.add_slide(prs.slide_layouts[1])
    add_bullets(
        s,
        "System Assumptions & Features",
        [
            "Working calendar: Mon-Sat (excludes Sunday & holidays)",
            "Lead time: Median of stated range (not max or average)",
            "Grouping-based matching for material assignment",
            "Holiday calendar integration for realistic scheduling",
            "Scenario-based procurement (low/medium/high storage)",
            "Delay risk scoring based on material load & dependencies",
        ],
    )

    # Slide 17: Conclusion
    s = prs.slides.add_slide(prs.slide_layouts[1])
    add_bullets(
        s,
        "Conclusion & Next Steps",
        [
            "System is live with grouping-based material matching",
            "Holiday-aware trigger dates improve planning accuracy",
            "Delay-risk dashboard ready for stakeholder engagement",
            "Next phase: cost optimization & supplier integration",
            "Can extend to multi-project portfolio analysis",
            "Scalable for use in real construction projects",
        ],
    )

    # Save presentation
    out_ppt = OUT / "AI_Procurement_Delay_Risk_Demo.pptx"
    prs.save(str(out_ppt))
    print(f"PPT generated: {out_ppt}")


if __name__ == "__main__":
    main()
