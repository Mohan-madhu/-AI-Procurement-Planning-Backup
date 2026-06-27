from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pandas as pd
import matplotlib.pyplot as plt
import streamlit as st


ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output"
ENGINE = ROOT / "src" / "ai_procurement_engine.py"


st.set_page_config(
    page_title="AI Procurement + Delay Risk Dashboard",
    page_icon="📊",
    layout="wide",
)


def load_csv(name: str) -> pd.DataFrame:
    p = OUTPUT / name
    if not p.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(p)
    except Exception:
        return pd.DataFrame()


def run_pipeline() -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [sys.executable, str(ENGINE)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            return True, proc.stdout.strip() or "Pipeline completed."
        return False, (proc.stderr.strip() or proc.stdout.strip() or "Pipeline failed.")
    except Exception as exc:
        return False, str(exc)


st.title("AI Procurement + Delay Risk Dashboard")
st.caption("Advanced procurement planning with grouping-based material matching and holiday-aware trigger dates.")

with st.sidebar:
    st.header("Controls")
    if st.button("Run / Refresh Analysis", width="stretch"):
        with st.spinner("Running analysis pipeline..."):
            ok, msg = run_pipeline()
        if ok:
            st.success("Analysis completed successfully.")
        else:
            st.error("Analysis failed.")
        st.code(msg, language="text")

    st.markdown("---")
    st.subheader("System Configuration")
    st.write("- **Working Days:** Mon-Sat")
    st.write("- **Lead Time Calculation:** Median of range")
    st.write("- **Holiday Calendar:** 2022-2024")
    st.write("- **Material Matching:** Grouping-based")


# Load all output files
triggers = load_csv("procurement_triggers.csv")
demand = load_csv("time_phased_demand.csv")
orders = load_csv("optimized_procurement_orders.csv")
risk = load_csv("activity_delay_risk_insights.csv")
kpis = load_csv("presentation_kpis.csv")

if triggers.empty and orders.empty and risk.empty:
    st.warning("No output data found yet. Click 'Run / Refresh Analysis' in the left panel.")
else:
    # KPI Strip
    if not kpis.empty:
        m = dict(zip(kpis["metric"], kpis["value"]))
        col1, col2, col3, col4, col5 = st.columns(5)
        col1.metric("Procurement Triggers", int(float(m.get("total_procurement_triggers", 0))))
        col2.metric("Unique Activities", int(float(m.get("unique_activities", 0))))
        col3.metric("Unique Materials", int(float(m.get("unique_materials", 0))))
        col4.metric("Avg Lead Time (days)", float(m.get("average_lead_time_days", 0)))
        col5.metric("High-Risk Activities", int(float(m.get("high_risk_activity_count", 0))))

    st.markdown("---")

    # Tabs
    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "Executive Overview",
        "Procurement Triggers",
        "Delay Risk Insights",
        "Visual Analytics",
        "Download Center",
    ])

    with tab1:
        st.subheader("Project Summary")
        col_left, col_right = st.columns([1, 1])
        
        with col_left:
            st.write("### Key Deliverables")
            st.write("✓ Grouping-based material assignments")
            st.write("✓ Holiday-aware procurement trigger dates")
            st.write("✓ Median lead-time optimization")
            st.write("✓ Activity delay-risk intelligence")
            st.write("✓ Scenario-based procurement planning")

        with col_right:
            if not triggers.empty:
                trigger_1 = triggers[triggers["priority"] == 1]
                st.write("### Matching Statistics")
                st.write(f"- Triggers Generated: {len(trigger_1)}")
                st.write(f"- Activities Covered: {len(trigger_1['activity_id'].unique())}")
                st.write(f"- Materials Assigned: {len(trigger_1['material_code'].unique())}")
                
                # Grouping distribution
                if "grouping" in trigger_1.columns:
                    grouping_dist = trigger_1["grouping"].value_counts()
                    st.write("### Materials by Grouping")
                    st.bar_chart(grouping_dist)

        if not triggers.empty:
            st.write("### Latest Procurement Triggers (Top 20)")
            trigger_1 = triggers[triggers["priority"] == 1].sort_values("trigger_date", ascending=False)
            show_cols = [c for c in [
                "activity_id", "activity_name", "material_code", "material_description",
                "grouping", "lead_time_days", "trigger_date", "activity_start_date"
            ] if c in trigger_1.columns]
            st.dataframe(trigger_1[show_cols].head(20), width="stretch", height=400)

    with tab2:
        st.subheader("Procurement Trigger Analysis")
        
        if triggers.empty:
            st.info("No procurement trigger data available.")
        else:
            # Filter for priority 1
            trigger_1 = triggers[triggers["priority"] == 1].copy()
            
            col_left, col_right = st.columns([1, 1])
            
            with col_left:
                st.write("**Materials Triggered per Activity**")
                trigger_count = trigger_1.groupby("activity_id").size().sort_values(ascending=False).head(15)
                st.bar_chart(trigger_count)
            
            with col_right:
                st.write("**Lead Time Distribution**")
                if "lead_time_days" in trigger_1.columns:
                    fig, ax = plt.subplots()
                    data_vals = trigger_1["lead_time_days"].astype(float).dropna()
                    ax.hist(data_vals, bins=12, edgecolor='black')
                    ax.set_xlabel("Lead Time (days)")
                    ax.set_ylabel("Count")
                    ax.set_title("Lead Time Distribution")
                    st.pyplot(fig)
            
            st.write("### All Procurement Triggers")
            st.dataframe(
                trigger_1.sort_values("trigger_date", ascending=False),
                width="stretch",
                height=500,
            )
        
        # Scenario-based procurement orders
        if not orders.empty:
            st.write("---")
            st.subheader("Scenario-Based Procurement Orders")
            
            scenarios = sorted(orders["scenario"].dropna().unique().tolist())
            scenario = st.selectbox(
                "Select Storage Scenario",
                scenarios,
                index=scenarios.index("medium") if "medium" in scenarios else 0
            )
            
            filtered = orders[orders["scenario"] == scenario].copy()
            filtered["trigger_date"] = pd.to_datetime(filtered["trigger_date"], errors="coerce")
            
            st.write(f"**{scenario.capitalize()} Scenario Orders:** {len(filtered)} records")
            st.dataframe(filtered.sort_values("trigger_date", ascending=False), width="stretch")

    with tab3:
        st.subheader("Activity Delay-Risk Insights")
        
        if risk.empty:
            st.info("No delay risk data available.")
        else:
            risk["start_date"] = pd.to_datetime(risk["start_date"], errors="coerce")
            
            col_left, col_right = st.columns([1, 1])
            
            with col_left:
                st.write("**Risk Level Distribution**")
                if "delay_risk_level" in risk.columns:
                    level_counts = risk["delay_risk_level"].value_counts()
                    st.bar_chart(level_counts)
            
            with col_right:
                st.write("**Top 15 High-Risk Activities**")
                if "delay_risk_score" in risk.columns:
                    top_risk = risk.sort_values("delay_risk_score", ascending=False).head(15)
                    show_cols = [c for c in [
                        "task_code", "task_name", "delay_risk_score", "delay_risk_level",
                        "material_count", "max_material_lt"
                    ] if c in top_risk.columns]
                    st.dataframe(top_risk[show_cols], width="stretch", height=350)
            
            st.write("### All Activities Risk Scores")
            st.dataframe(
                risk.sort_values("delay_risk_score", ascending=False),
                width="stretch",
                height=600,
            )

    with tab4:
        st.subheader("Visual Analytics (Auto-Generated Charts)")
        
        charts = [
            ("graph_01_procurement_triggers.png", "Procurement Trigger Dates by Material"),
            ("graph_02_materials_per_activity.png", "Materials Required per Activity"),
            ("graph_03_lead_time_distribution.png", "Lead Time Distribution"),
            ("graph_01_time_phased_demand.png", "Time-Phased Material Demand"),
            ("graph_02_monthly_procurement_by_scenario.png", "Monthly Procurement by Scenario"),
            ("graph_03_inventory_vs_rop.png", "Inventory vs Reorder Point"),
            ("graph_04_top_delay_risks.png", "Top Delay-Risk Activities"),
            ("graph_05_delay_risk_distribution.png", "Risk Score Distribution"),
        ]
        
        for chart_file, title in charts:
            p = OUTPUT / chart_file
            if p.exists():
                st.image(str(p), caption=title, width="stretch")

    with tab5:
        st.subheader("Download Center")
        
        files = [
            "procurement_triggers.csv",
            "time_phased_demand.csv",
            "optimized_procurement_orders.csv",
            "procurement_schedule_simulation.csv",
            "activity_delay_risk_insights.csv",
            "presentation_kpis.csv",
            "INSIGHTS_REPORT.md",
        ]
        
        for fn in files:
            p = OUTPUT / fn
            if p.exists():
                data = p.read_bytes()
                st.download_button(
                    label=f"📥 {fn}",
                    data=data,
                    file_name=fn,
                    mime="application/octet-stream",
                    width="stretch",
                    key=f"dl_{fn}",
                )
