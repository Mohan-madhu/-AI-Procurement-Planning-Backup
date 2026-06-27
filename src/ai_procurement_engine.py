import math
import re
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Dict, List, Tuple, Optional

import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = ROOT / "new_inputs"
OUTPUT_DIR = ROOT / "output"
OUTPUT_DIR.mkdir(exist_ok=True)
WORKABLE_DIR = OUTPUT_DIR / "workable_files"
WORKABLE_DIR.mkdir(exist_ok=True)


@dataclass
class Assumptions:
    working_days: Tuple[int, ...] = (0, 1, 2, 3, 4, 5)  # Mon-Sat (0=Mon, 5=Sat, 6=Sun)
    default_safety_days: int = 2
    storage_scenarios: Dict[str, int] = None

    def __post_init__(self):
        if self.storage_scenarios is None:
            self.storage_scenarios = {
                "low": 80,
                "medium": 150,
                "high": 250,
            }


def parse_lead_time_median(value: str) -> int:
    """
    Parse lead time range (e.g., "3-5") and return MEDIAN.
    If single value, return that value.
    """
    if pd.isna(value):
        return 5
    
    txt = str(value).strip()
    if "-" in txt:
        parts = txt.split("-", 1)
        try:
            low = int(re.sub(r"\D", "", parts[0]) or 0)
            high = int(re.sub(r"\D", "", parts[1]) or low)
            median = int(math.ceil((low + high) / 2))
            return max(1, median)
        except (ValueError, IndexError):
            return 5
    else:
        try:
            num = int(re.sub(r"\D", "", txt) or 5)
            return max(1, num)
        except ValueError:
            return 5


def is_working_day(date_val: pd.Timestamp, holiday_dates: set) -> bool:
    """Check if date is a working day (not in holidays and weekday in 0-5)."""
    if pd.isna(date_val):
        return False
    d = pd.Timestamp(date_val).normalize()
    # Check if it's a holiday
    if d in holiday_dates:
        return False
    # Check if it's weekday (Mon-Sat = 0-5)
    if d.weekday() in (0, 1, 2, 3, 4, 5):  # Mon-Sat
        return True
    return False


def subtract_working_days(date_val: pd.Timestamp, days: int, holiday_dates: set) -> pd.Timestamp:
    """
    Subtract working days from a date, skipping holidays and weekends.
    Returns the trigger date (order release date).
    """
    cur = pd.Timestamp(date_val).normalize()
    remaining = int(days)
    
    while remaining > 0:
        cur = cur - timedelta(days=1)
        if is_working_day(cur, holiday_dates):
            remaining -= 1
    
    return cur


def load_holiday_dates(root: Path) -> set:
    """Load holiday calendar and return set of holiday dates."""
    holiday_file = root / "new_inputs" / "G_holiday-calendar_2022_2024.xlsx"
    if not holiday_file.exists():
        return set()
    
    try:
        cal = pd.read_excel(holiday_file, sheet_name="Calendar")
        # Filter rows where Holiday column is not NaN
        holidays = cal[cal["Holiday"].notna()].copy()
        holiday_dates = set(pd.to_datetime(holidays["Date"]).dt.normalize())
        return holiday_dates
    except Exception:
        return set()


def load_data(root: Path) -> Dict[str, pd.DataFrame]:
    """Load all 5 input files from new_inputs folder."""
    
    # File 1: RES_G.xlsx - TASK sheet
    task = pd.read_excel(root / "new_inputs" / "RES_G.xlsx", sheet_name="TASK", header=0)
    # Remove header row (row where task_code == "Activity ID")
    task = task[task["task_code"] != "Activity ID"].copy()
    task["start_date"] = pd.to_datetime(task["start_date"], errors="coerce")
    task["end_date"] = pd.to_datetime(task["end_date"], errors="coerce")
    
    # File 2: RES_G-Activity Resource Assignments.xlsx - TASKRSRC sheet
    taskrsrc = pd.read_excel(root / "new_inputs" / "RES_G-Activity Resource Assignments.xlsx", sheet_name="TASKRSRC", header=0)
    # Remove header row
    taskrsrc = taskrsrc[taskrsrc["rsrc_id"] != "Resource ID"].copy()
    # Filter for material only
    taskrsrc = taskrsrc[taskrsrc["rsrc_type"].str.lower() == "material"].copy()
    taskrsrc["target_qty"] = pd.to_numeric(taskrsrc["target_qty"], errors="coerce").fillna(0)
    taskrsrc["act_qty"] = pd.to_numeric(taskrsrc["act_qty"], errors="coerce").fillna(0)
    taskrsrc["start_date"] = pd.to_datetime(taskrsrc["start_date"], errors="coerce")
    taskrsrc["end_date"] = pd.to_datetime(taskrsrc["end_date"], errors="coerce")
    
    # File 3: G_materials_list.xlsx - Materials sheet
    materials_list = pd.read_excel(root / "new_inputs" / "G_materials_list.xlsx", sheet_name="Materials", header=0)
    
    # File 4: G_holiday-calendar_2022_2024.xlsx - Calendar sheet (handled separately via load_holiday_dates)
    
    # File 5: material_codes.xlsx - Sheet1
    material_codes = pd.read_excel(root / "new_inputs" / "material_codes.xlsx", sheet_name="Sheet1", header=0)
    
    return {
        "task": task,
        "taskrsrc": taskrsrc,
        "materials_list": materials_list,
        "material_codes": material_codes,
    }


def export_preprocessing_inputs(data: Dict[str, pd.DataFrame]) -> None:
    """Save only the cleaned, workable tables used by the pipeline."""
    data["task"].to_csv(WORKABLE_DIR / "01_task_filtered.csv", index=False)
    data["taskrsrc"].to_csv(WORKABLE_DIR / "02_taskrsrc_material_only.csv", index=False)


def match_resource_to_grouping(resource_list_str: str, material_codes: pd.DataFrame) -> Optional[pd.Series]:
    """
    Match resource_list string against Grouping column in material_codes.
    Returns the priority=1 row from matched group, or None if no match.
    
    Example: resource_list_str = "G_Concrete, G_Labor, G_Supervisor"
    Looks for any Grouping that matches these terms.
    """
    if pd.isna(resource_list_str):
        return None
    
    resource_list_str = str(resource_list_str).lower()
    resource_tokens = set([t.strip().lower() for t in resource_list_str.split(",")])
    
    # Try to find matching grouping
    best_match = None
    for _, row in material_codes.iterrows():
        grouping = str(row.get("Grouping", "")).lower().strip()
        
        if not grouping or grouping == "nan":
            continue
        
        # Check if any resource token matches the grouping
        for token in resource_tokens:
            if grouping in token or token in grouping:
                # Found a match - now get priority=1 from this grouping
                group_rows = material_codes[
                    (material_codes["Grouping"].str.lower().str.strip() == grouping) &
                    (material_codes["prority"] == 1.0)
                ]
                if not group_rows.empty:
                    return group_rows.iloc[0]
                # If no priority=1, return the lowest priority number
                group_rows = material_codes[
                    (material_codes["Grouping"].str.lower().str.strip() == grouping)
                ]
                if not group_rows.empty:
                    return group_rows.loc[group_rows["prority"].idxmin()]
    
    return None


def build_procurement_triggers(task: pd.DataFrame, taskrsrc: pd.DataFrame, 
                               materials_list: pd.DataFrame, material_codes: pd.DataFrame,
                               holiday_dates: set) -> pd.DataFrame:
    """
    New procurement trigger generation logic.
    """
    
    # Filter out header rows first
    task_clean = task[task["task_code"] != "Activity ID"].copy()
    taskrsrc_clean = taskrsrc[taskrsrc["rsrc_id"] != "Resource ID"].copy()
    
    # Ensure date columns are properly parsed
    task_clean["start_date"] = pd.to_datetime(task_clean["start_date"], errors="coerce")
    task_clean["end_date"] = pd.to_datetime(task_clean["end_date"], errors="coerce")
    taskrsrc_clean["start_date"] = pd.to_datetime(taskrsrc_clean["start_date"], errors="coerce")
    taskrsrc_clean["end_date"] = pd.to_datetime(taskrsrc_clean["end_date"], errors="coerce")
    
    # Filter for material resources only
    taskrsrc_clean = taskrsrc_clean[taskrsrc_clean["rsrc_type"].str.lower() == "material"].copy()
    
    # Merge taskrsrc with task on task_id
    merged = taskrsrc_clean.merge(
        task_clean[["task_code", "task_name", "start_date", "end_date", "resource_list", "wbs_id"]],
        left_on="task_id",
        right_on="task_code",
        how="inner",
        suffixes=("_rsrc", "_task")
    )

    if not merged.empty:
        merged.to_csv(WORKABLE_DIR / "03_task_taskrsrc_joined.csv", index=False)
    
    if merged.empty:
        return pd.DataFrame()
    
    rows = []
    mapping_rows = []
    
    for _, row in merged.iterrows():
        activity_id = row["task_id"]
        activity_name = row["task_name"]
        activity_start = row["start_date_task"]  # Use the task's start date
        resource_list_str = row["resource_list"]
        
        # Step 1: Match resource_list against Grouping
        matched_material = match_resource_to_grouping(resource_list_str, material_codes)
        
        if matched_material is None:
            continue
        
        material_code = matched_material.get("Code")
        material_desc = matched_material.get("Description")
        lead_time_range = matched_material.get("Lead Time")
        priority = int(matched_material.get("prority", 1))
        grouping = matched_material.get("Grouping")
        
        # Step 2: Get material details from materials_list via Code
        material_details = materials_list[materials_list["Code"] == material_code]
        if not material_details.empty:
            material_item = material_details.iloc[0].get("Item", "")
            material_category = material_details.iloc[0].get("Category", "")
            unit = material_details.iloc[0].get("Unit", "")
            rate = material_details.iloc[0].get("Rate", "")
        else:
            material_item = ""
            material_category = ""
            unit = ""
            rate = ""
        
        # Step 3: Calculate median lead time
        lead_time_days = parse_lead_time_median(lead_time_range)

        mapping_rows.append({
            "activity_id": activity_id,
            "activity_name": activity_name,
            "resource_code": row.get("rsrc_id"),
            "resource_list": resource_list_str,
            "grouping": grouping,
            "material_code": material_code,
            "material_description": material_desc,
            "material_item": material_item,
            "material_category": material_category,
            "unit": unit,
            "rate": rate,
            "lead_time_range": lead_time_range,
            "lead_time_days": lead_time_days,
            "priority": priority,
            "target_qty": row.get("target_qty", 0),
        })
        
        # Step 4: Calculate trigger date
        trigger_date = subtract_working_days(activity_start, lead_time_days, holiday_dates)
        
        rows.append({
            "activity_id": activity_id,
            "activity_name": activity_name,
            "wbs_id": row.get("wbs_id"),
            "activity_start_date": activity_start,
            "activity_end_date": row.get("end_date_task"),
            "resource_code": row.get("rsrc_id"),
            "resource_list": resource_list_str,
            "grouping": grouping,
            "material_code": material_code,
            "material_description": material_desc,
            "material_item": material_item,
            "material_category": material_category,
            "unit": unit,
            "rate": rate,
            "lead_time_range": lead_time_range,
            "lead_time_days": lead_time_days,
            "priority": priority,
            "target_qty": row.get("target_qty", 0),
            "trigger_date": trigger_date,
            "lead_time_offset_days": lead_time_days,
        })
    
    triggers = pd.DataFrame(rows)
    mapping = pd.DataFrame(mapping_rows)

    if not mapping.empty:
        mapping = mapping.sort_values(["activity_id", "priority"])
        mapping.to_csv(WORKABLE_DIR / "04_resource_material_mapping.csv", index=False)

    if not triggers.empty:
        triggers = triggers.sort_values(["activity_id", "priority"])
        triggers.to_csv(OUTPUT_DIR / "procurement_triggers.csv", index=False)
    
    return triggers


def build_daily_demand(triggers: pd.DataFrame, assumptions: Assumptions) -> pd.DataFrame:
    """
    Generate time-phased demand from procurement triggers.
    """
    if triggers.empty:
        return pd.DataFrame()
    
    # Filter for priority=1 only for demand calculation
    priority_1 = triggers[triggers["priority"] == 1].copy()
    
    rows = []
    for _, row in priority_1.iterrows():
        activity_start = row["activity_start_date"]
        activity_end = row["activity_end_date"]
        material_code = row["material_code"]
        qty = float(row["target_qty"])
        
        # Calculate working days in activity duration
        if pd.isna(activity_start) or pd.isna(activity_end):
            continue
        
        start = pd.Timestamp(activity_start).normalize()
        end = pd.Timestamp(activity_end).normalize()
        
        if end < start:
            start, end = end, start
        
        # Get all dates in range
        date_range = pd.date_range(start, end, freq="D")
        # Filter for working days (Mon-Sat)
        working_dates = [d for d in date_range if d.weekday() in (0, 1, 2, 3, 4, 5)]
        
        if not working_dates:
            continue
        
        daily_qty = qty / len(working_dates)
        
        for d in working_dates:
            rows.append({
                "date": d,
                "activity_id": row["activity_id"],
                "material_code": material_code,
                "daily_demand": daily_qty,
            })
    
    demand = pd.DataFrame(rows)
    if not demand.empty:
        demand = demand.groupby(["date", "material_code"], as_index=False)["daily_demand"].sum()
        demand = demand.sort_values(["material_code", "date"]).reset_index(drop=True)
        demand.to_csv(OUTPUT_DIR / "time_phased_demand.csv", index=False)
    
    return demand


def generate_procurement_schedule(demand: pd.DataFrame, material_codes: pd.DataFrame, assumptions: Assumptions) -> pd.DataFrame:
    """
    Capacity-constrained procurement simulation (3 scenarios).
    Same logic as before but working with new data structure.
    """
    if demand.empty:
        return pd.DataFrame()
    
    # Build lead time map
    lt_map = {}
    for _, row in material_codes.iterrows():
        code = row.get("Code")
        lt = parse_lead_time_median(row.get("Lead Time", "5"))
        lt_map[code] = lt
    
    all_rows = []
    
    for material_code, g in demand.groupby("material_code"):
        g = g.sort_values("date").reset_index(drop=True)
        avg_daily = float(g["daily_demand"].mean())
        lt = int(lt_map.get(material_code, 5))
        safety_stock = avg_daily * assumptions.default_safety_days
        rop = avg_daily * lt + safety_stock
        
        for scenario_name, cap in assumptions.storage_scenarios.items():
            inventory = cap * 0.50
            pipeline_orders: List[Tuple[pd.Timestamp, float]] = []
            
            for _, row in g.iterrows():
                current_date = row["date"]
                
                # Receive incoming orders
                receipts = 0.0
                remaining_orders = []
                for rdate, qty in pipeline_orders:
                    if rdate <= current_date:
                        receipts += qty
                    else:
                        remaining_orders.append((rdate, qty))
                pipeline_orders = remaining_orders
                
                demand_today = float(row["daily_demand"])
                opening = inventory
                inventory = inventory + receipts - demand_today
                
                order_qty = 0.0
                req_date = pd.NaT
                release_date = pd.NaT
                storage_check = "PASS"
                
                if inventory <= rop:
                    cover_days = max(lt + assumptions.default_safety_days, 3)
                    desired_qty = avg_daily * cover_days
                    feasible_qty = max(0.0, cap - max(inventory, 0.0))
                    order_qty = min(desired_qty, feasible_qty)
                    
                    if order_qty > 0:
                        req_date = current_date + timedelta(days=lt)
                        release_date = req_date - timedelta(days=lt)
                        pipeline_orders.append((req_date, order_qty))
                
                if inventory > cap:
                    storage_check = "FAIL"
                
                all_rows.append({
                    "scenario": scenario_name,
                    "material_code": material_code,
                    "date": current_date,
                    "opening_inventory": round(opening, 3),
                    "receipts": round(receipts, 3),
                    "daily_demand": round(demand_today, 3),
                    "closing_inventory": round(inventory, 3),
                    "lead_time_days": lt,
                    "reorder_point": round(rop, 3),
                    "order_qty": round(order_qty, 3),
                    "required_date": req_date,
                    "order_release_date": release_date,
                    "storage_capacity_units": cap,
                    "storage_check": storage_check,
                })
    
    sched = pd.DataFrame(all_rows)
    sched.to_csv(OUTPUT_DIR / "procurement_schedule_simulation.csv", index=False)
    
    # Extract purchase orders
    po = sched[sched["order_qty"] > 0].copy()
    po = po[[
        "scenario", "material_code", "date", "lead_time_days", "reorder_point",
        "order_release_date", "required_date", "order_qty", "storage_capacity_units"
    ]]
    po.rename(columns={"date": "trigger_date"}, inplace=True)
    po.to_csv(OUTPUT_DIR / "optimized_procurement_orders.csv", index=False)
    
    return sched


def build_delay_risk_insights(task: pd.DataFrame, triggers: pd.DataFrame) -> pd.DataFrame:
    """
    Calculate delay risk for each activity based on:
    - Number of assigned materials
    - Lead time pressure
    - Activity duration
    """
    
    # Count materials per activity
    material_count = triggers.groupby("activity_id").size().reset_index(name="material_count")
    
    # Get lead time pressure per activity
    max_lt = triggers.groupby("activity_id")["lead_time_days"].max().reset_index(name="max_material_lt")
    
    # Merge with task details
    risk = task[["task_code", "task_name", "start_date", "end_date", "wbs_id"]].copy()
    risk["duration_days"] = ((risk["end_date"] - risk["start_date"]).dt.total_seconds() / 86400.0).clip(lower=1)
    
    risk = risk.merge(material_count, left_on="task_code", right_on="activity_id", how="left")
    risk = risk.merge(max_lt, left_on="task_code", right_on="activity_id", how="left")
    
    risk["material_count"] = risk["material_count"].fillna(0)
    risk["max_material_lt"] = risk["max_material_lt"].fillna(0)
    
    # Simple risk scoring
    feature_cols = ["duration_days", "material_count", "max_material_lt"]
    for c in feature_cols:
        mx = float(risk[c].max())
        mn = float(risk[c].min())
        if mx - mn <= 1e-9:
            risk[f"n_{c}"] = 0.0
        else:
            risk[f"n_{c}"] = (risk[c] - mn) / (mx - mn)
    
    risk["delay_risk_score"] = (
        100 * (
            0.35 * risk["n_duration_days"] +
            0.35 * risk["n_material_count"] +
            0.30 * risk["n_max_material_lt"]
        )
    ).round(2)
    
    bins = [-1, 33.3, 66.6, 1000]
    labels = ["Low", "Medium", "High"]
    risk["delay_risk_level"] = pd.cut(risk["delay_risk_score"], bins=bins, labels=labels)
    
    out_cols = [
        "task_code", "task_name", "wbs_id", "start_date", "end_date",
        "duration_days", "material_count", "max_material_lt",
        "delay_risk_score", "delay_risk_level"
    ]
    out = risk[out_cols].sort_values("delay_risk_score", ascending=False)
    out.to_csv(OUTPUT_DIR / "activity_delay_risk_insights.csv", index=False)
    
    return out


def make_visuals(demand: pd.DataFrame, procurement: pd.DataFrame, triggers: pd.DataFrame):
    """Generate visualization charts."""
    plt.style.use("ggplot")
    
    # 1. Procurement triggers by material
    if not triggers.empty:
        trigger_1 = triggers[triggers["priority"] == 1].copy()
        if not trigger_1.empty:
            top_codes = trigger_1["material_code"].value_counts().head(6).index.tolist()
            trig = trigger_1[trigger_1["material_code"].isin(top_codes)].copy()
            
            fig, ax = plt.subplots(figsize=(12, 6))
            for code in top_codes:
                code_data = trig[trig["material_code"] == code].sort_values("trigger_date")
                ax.scatter(code_data["trigger_date"], [code] * len(code_data), label=code, s=100)
            ax.set_xlabel("Trigger Date")
            ax.set_ylabel("Material Code")
            ax.set_title("Procurement Trigger Dates (Top 6 Materials)")
            plt.tight_layout()
            plt.savefig(OUTPUT_DIR / "graph_01_procurement_triggers.png", dpi=180)
            plt.close()
    
    # 2. Material count by activity
    if not triggers.empty:
        activity_mat_count = triggers[triggers["priority"] == 1].groupby("activity_id").size()
        plt.figure(figsize=(12, 6))
        activity_mat_count.head(20).plot(kind="bar")
        plt.title("Materials Required per Activity (Top 20 Activities)")
        plt.xlabel("Activity ID")
        plt.ylabel("Material Count")
        plt.tight_layout()
        plt.savefig(OUTPUT_DIR / "graph_02_materials_per_activity.png", dpi=180)
        plt.close()
    
    # 3. Lead time distribution
    if not triggers.empty:
        plt.figure(figsize=(10, 6))
        plt.hist(triggers["lead_time_days"], bins=15)
        plt.title("Distribution of Lead Times")
        plt.xlabel("Lead Time (Days)")
        plt.ylabel("Count")
        plt.tight_layout()
        plt.savefig(OUTPUT_DIR / "graph_03_lead_time_distribution.png", dpi=180)
        plt.close()


def create_report(triggers: pd.DataFrame, demand: pd.DataFrame, risk: pd.DataFrame):
    """Create summary report and KPIs."""
    
    lines = []
    lines.append("# Procurement & Delay Risk Analysis Report\n")
    lines.append("## New Processing Pipeline\n")
    lines.append("- Material-only activity-resource assignments")
    lines.append("- Grouping-based material matching")
    lines.append("- Median lead time calculation")
    lines.append("- Holiday-aware trigger date calculation")
    lines.append("")
    
    lines.append("## Data Summary")
    trigger_1 = triggers[triggers["priority"] == 1].copy() if not triggers.empty else pd.DataFrame()
    lines.append(f"- Procurement triggers identified: {len(trigger_1)}")
    lines.append(f"- Unique activities with materials: {len(trigger_1['activity_id'].unique()) if not trigger_1.empty else 0}")
    lines.append(f"- Unique materials assigned: {len(trigger_1['material_code'].unique()) if not trigger_1.empty else 0}")
    lines.append(f"- Time-phased demand records: {len(demand)}")
    lines.append(f"- High-risk activities: {len(risk[risk['delay_risk_level'] == 'High']) if not risk.empty else 0}")
    lines.append("")
    
    lines.append("## Output Files")
    lines.append("- procurement_triggers.csv (all material assignments with trigger dates)")
    lines.append("- time_phased_demand.csv (daily material demand)")
    lines.append("- optimized_procurement_orders.csv (scenario-based orders)")
    lines.append("- activity_delay_risk_insights.csv (risk scores)")
    lines.append("- graph_01_procurement_triggers.png")
    lines.append("- graph_02_materials_per_activity.png")
    lines.append("- graph_03_lead_time_distribution.png")
    
    (OUTPUT_DIR / "INSIGHTS_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    
    # KPIs
    kpis = []
    kpis.append(("total_procurement_triggers", len(trigger_1)))
    kpis.append(("unique_activities", len(trigger_1["activity_id"].unique()) if not trigger_1.empty else 0))
    kpis.append(("unique_materials", len(trigger_1["material_code"].unique()) if not trigger_1.empty else 0))
    kpis.append(("average_lead_time_days", round(float(trigger_1["lead_time_days"].mean()), 2) if not trigger_1.empty else 0))
    kpis.append(("high_risk_activity_count", len(risk[risk["delay_risk_level"] == "High"]) if not risk.empty else 0))
    
    pd.DataFrame(kpis, columns=["metric", "value"]).to_csv(OUTPUT_DIR / "presentation_kpis.csv", index=False)


def main():
    print("Starting AI Procurement Engine with new pipeline...")
    
    assumptions = Assumptions()
    
    # Load holidays first
    holiday_dates = load_holiday_dates(ROOT)
    print(f"✓ Loaded {len(holiday_dates)} holiday dates")
    
    # Load all data
    data = load_data(ROOT)
    print(f"✓ Loaded task data: {len(data['task'])} activities")
    print(f"✓ Loaded material assignments: {len(data['taskrsrc'])} records")
    print(f"✓ Loaded materials list: {len(data['materials_list'])} entries")
    print(f"✓ Loaded material codes: {len(data['material_codes'])} codes")

    export_preprocessing_inputs(data)
    print(f"✓ Saved workable files: {WORKABLE_DIR}")
    
    # Build procurement triggers
    triggers = build_procurement_triggers(
        data["task"],
        data["taskrsrc"],
        data["materials_list"],
        data["material_codes"],
        holiday_dates
    )
    print(f"✓ Generated procurement triggers: {len(triggers)} records")
    
    # Build demand
    demand = build_daily_demand(triggers, assumptions)
    print(f"✓ Generated time-phased demand: {len(demand)} records")
    
    # Procurement schedule
    procurement = generate_procurement_schedule(demand, data["material_codes"], assumptions)
    print(f"✓ Generated procurement schedule: {len(procurement)} records")
    
    # Risk insights
    risk = build_delay_risk_insights(data["task"], triggers)
    print(f"✓ Calculated delay risk: {len(risk)} activities")
    
    # Visuals
    make_visuals(demand, procurement, triggers)
    print(f"✓ Generated visualizations")
    
    # Report
    create_report(triggers, demand, risk)
    print(f"✓ Created summary report and KPIs")
    
    print(f"\n✓ Pipeline complete. Outputs in: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
