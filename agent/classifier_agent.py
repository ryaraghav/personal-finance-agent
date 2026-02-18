"""
Data-Grounded Variance Analyzer

Generates variance commentary grounded entirely in GL-level data.
No AI speculation - every statement is derived from actuals vs plan numbers.

Pipeline position: calculate_variance → map_to_budget → classifier_agent (this file)
"""

import pandas as pd
from pathlib import Path
from typing import Optional


class VarianceAnalyzer:
    """Generate data-grounded variance analysis with hierarchy rollup."""

    DOLLAR_THRESHOLD = 10000  # $10K absolute variance
    PCT_THRESHOLD = 15.0      # 15% variance percentage

    def __init__(self, data_dir: Optional[Path] = None):
        if data_dir is None:
            self.data_dir = Path(__file__).parent.parent / "mock_corp_fin_data" / "budget_samples"
        else:
            self.data_dir = Path(data_dir)

    # ─────────────────────────────────────────────
    # Data loading
    # ─────────────────────────────────────────────

    def load_data(self) -> tuple:
        """Load GL variance, budget line variance, and mapping."""
        gl_variance = pd.read_csv(self.data_dir / "variance_results.csv")
        budget_lines = pd.read_csv(self.data_dir / "variance_by_budget_line.csv")
        mapping = pd.read_csv(self.data_dir / "gl_mapping.csv")
        return gl_variance, budget_lines, mapping

    def enrich_with_hierarchy(
        self,
        gl_variance: pd.DataFrame,
        budget_lines: pd.DataFrame,
        mapping: pd.DataFrame,
    ) -> tuple:
        """Join hierarchy columns from gl_mapping onto both DataFrames."""
        hierarchy_cols = [
            "gl_account_code", "pl_section", "pl_view",
            "category", "subcategory", "budget_line_item"
        ]

        # Enrich GL variance with hierarchy
        gl_enriched = pd.merge(
            gl_variance,
            mapping[hierarchy_cols],
            left_on="account_code",
            right_on="gl_account_code",
            how="left"
        )

        # Enrich budget lines with hierarchy (one row per budget_line_item)
        line_hierarchy = (
            mapping[["budget_line_item", "pl_section", "pl_view", "category", "subcategory"]]
            .drop_duplicates("budget_line_item")
        )
        budget_enriched = pd.merge(budget_lines, line_hierarchy, on="budget_line_item", how="left")

        return gl_enriched, budget_enriched

    # ─────────────────────────────────────────────
    # Commentary generation
    # ─────────────────────────────────────────────

    def _fmt_amt(self, amount: float) -> str:
        """Format amount as $X.XK or $X.XM."""
        abs_amt = abs(amount)
        if abs_amt >= 1_000_000:
            return f"${abs_amt / 1_000_000:.1f}M"
        elif abs_amt >= 1_000:
            return f"${abs_amt / 1_000:.1f}K"
        return f"${abs_amt:,.0f}"

    def generate_gl_reasoning(
        self, budget_line: str, gl_detail: pd.DataFrame, pl_section: str
    ) -> str:
        """
        Generate data-grounded reasoning for one budget line.

        Every sentence is derived from actual numbers - no guessing.
        """
        if gl_detail.empty:
            return "No GL detail available."

        total_variance = gl_detail["variance_amount"].sum()
        n_accounts = len(gl_detail)

        gl_detail = gl_detail.copy()
        gl_detail["abs_variance"] = gl_detail["variance_amount"].abs()
        gl_detail = gl_detail.sort_values("abs_variance", ascending=False)

        # For revenue: positive variance = favorable (beat plan)
        # For COGS/OpEx: negative variance = unfavorable (overspent)
        if pl_section == "Revenue":
            unfavorable = gl_detail[gl_detail["variance_amount"] < 0]
            favorable = gl_detail[gl_detail["variance_amount"] > 0]
            unfavorable_label, favorable_label = "missed plan", "beat plan"
        else:
            unfavorable = gl_detail[gl_detail["variance_amount"] < 0]  # overspent
            favorable = gl_detail[gl_detail["variance_amount"] > 0]    # saved
            unfavorable_label, favorable_label = "over plan", "under plan"

        parts = []

        # Top drivers (up to 2 by absolute variance)
        top_drivers = gl_detail.head(2)
        driver_strs = []
        for _, row in top_drivers.iterrows():
            pct_of_line = (
                row["variance_amount"] / total_variance * 100
                if total_variance != 0 else 0
            )
            driver_strs.append(
                f"{row['account_name']} ({self._fmt_amt(row['variance_amount'])} variance, "
                f"{abs(pct_of_line):.0f}% of line total)"
            )
        if driver_strs:
            parts.append("Primary drivers: " + "; ".join(driver_strs) + ".")

        # Offsetting accounts (opposite direction from the total variance)
        if pl_section == "Revenue":
            offsetting = unfavorable if total_variance > 0 else favorable
            offset_label = "partially offset by misses" if total_variance > 0 else "partially offset by beats"
        else:
            offsetting = favorable if total_variance < 0 else unfavorable
            offset_label = "partially offset by savings" if total_variance < 0 else "partially offset by overruns"

        if not offsetting.empty and n_accounts > 1:
            offset_names = ", ".join(offsetting["account_name"].tolist())
            parts.append(f"Offset: {offset_names} ({offset_label}).")

        # Account count summary
        n_unfavorable = len(unfavorable)
        parts.append(f"{n_unfavorable} of {n_accounts} GL accounts {unfavorable_label}.")

        return " ".join(parts)

    # ─────────────────────────────────────────────
    # Main analysis
    # ─────────────────────────────────────────────

    def is_material(self, row: pd.Series) -> bool:
        abs_var = abs(row["variance_amount"])
        abs_pct = abs(row["variance_pct"]) if pd.notna(row["variance_pct"]) else 0
        return abs_var > self.DOLLAR_THRESHOLD or abs_pct > self.PCT_THRESHOLD

    def analyze_budget_lines(
        self, gl_enriched: pd.DataFrame, budget_enriched: pd.DataFrame
    ) -> pd.DataFrame:
        """
        For each budget line, compute GL drill-down columns and data-grounded reasoning.

        New columns added vs old AI classifier:
        - pl_section, pl_view, category, subcategory  (from hierarchy)
        - top_gl_driver, top_gl_driver_amount, top_gl_driver_pct_of_line
        - accounts_over_plan, accounts_under_plan
        - reasoning  (data-generated, not AI-guessed)
        - is_material, cfo_flag  (rule-based)
        """
        results = []

        for _, line_row in budget_enriched.iterrows():
            budget_line = line_row["budget_line_item"]
            pl_section = line_row.get("pl_section", "OpEx")
            total_variance = line_row["variance_amount"]

            # GL accounts for this budget line
            gl_detail = gl_enriched[gl_enriched["budget_line_item"] == budget_line].copy()

            if not gl_detail.empty:
                gl_detail["abs_variance"] = gl_detail["variance_amount"].abs()
                top = gl_detail.sort_values("abs_variance", ascending=False).iloc[0]
                top_gl_driver = top["account_name"]
                top_gl_driver_amount = top["variance_amount"]
                top_gl_driver_pct = (
                    round(top["variance_amount"] / total_variance * 100, 1)
                    if total_variance != 0 else None
                )

                # Over/under counts (sign-aware by pl_section)
                if pl_section == "Revenue":
                    accounts_over = int((gl_detail["variance_amount"] > 0).sum())
                    accounts_under = int((gl_detail["variance_amount"] < 0).sum())
                else:
                    accounts_over = int((gl_detail["variance_amount"] < 0).sum())  # overspent
                    accounts_under = int((gl_detail["variance_amount"] > 0).sum())  # saved
            else:
                top_gl_driver = None
                top_gl_driver_amount = None
                top_gl_driver_pct = None
                accounts_over = 0
                accounts_under = 0

            reasoning = self.generate_gl_reasoning(budget_line, gl_detail, pl_section)
            is_material = self.is_material(line_row)
            cfo_flag = is_material  # all material variances get flagged for CFO review

            result = line_row.to_dict()
            result.update({
                "top_gl_driver": top_gl_driver,
                "top_gl_driver_amount": top_gl_driver_amount,
                "top_gl_driver_pct_of_line": top_gl_driver_pct,
                "accounts_over_plan": accounts_over,
                "accounts_under_plan": accounts_under,
                "reasoning": reasoning,
                "is_material": is_material,
                "cfo_flag": cfo_flag,
            })
            results.append(result)

        return pd.DataFrame(results)

    def generate_hierarchy_summary(self, classified: pd.DataFrame) -> dict:
        """
        Roll up commentary at category and P&L section level from data.
        Returns dict keyed by 'pl_section:<name>' and 'category:<name>'.
        """
        summary = {}

        # P&L section rollup
        for section in classified["pl_section"].dropna().unique():
            section_df = classified[classified["pl_section"] == section]
            total_actual = section_df["actual_amount"].sum()
            total_plan = section_df["plan_amount"].sum()
            total_var = section_df["variance_amount"].sum()
            pct = round(total_var / total_plan * 100, 1) if total_plan != 0 else None

            # Top category drivers within this section
            cat_agg = (
                section_df.groupby("category")["variance_amount"]
                .sum()
                .sort_values(key=abs, ascending=False)
                .head(2)
            )
            driver_strs = [
                f"{cat} ({'+' if v > 0 else ''}{v:,.0f})"
                for cat, v in cat_agg.items()
            ]

            pct_str = f"{'+' if pct and pct > 0 else ''}{pct}%" if pct is not None else "n/a"
            summary[f"pl_section:{section}"] = (
                f"{section}: actual ${total_actual:,.0f} vs plan ${total_plan:,.0f} "
                f"(variance {'+' if total_var > 0 else ''}{total_var:,.0f}, {pct_str}). "
                f"Top drivers: {', '.join(driver_strs)}."
            )

        # Category rollup
        for cat in classified["category"].dropna().unique():
            cat_df = classified[classified["category"] == cat]
            total_var = cat_df["variance_amount"].sum()
            total_plan = cat_df["plan_amount"].sum()
            pct = round(total_var / total_plan * 100, 1) if total_plan != 0 else None

            sub_agg = (
                cat_df.groupby("subcategory")["variance_amount"]
                .sum()
                .sort_values(key=abs, ascending=False)
                .head(3)
            )
            sub_strs = [
                f"{sub} ({'+' if v > 0 else ''}{v:,.0f})"
                for sub, v in sub_agg.items()
            ]

            pct_str = f"{'+' if pct and pct > 0 else ''}{pct}%" if pct is not None else "n/a"
            summary[f"category:{cat}"] = (
                f"{cat}: variance {'+' if total_var > 0 else ''}{total_var:,.0f} ({pct_str}). "
                f"Subcategories: {', '.join(sub_strs)}."
            )

        return summary

    def save_results(self, classified: pd.DataFrame) -> Path:
        output_path = self.data_dir / "variance_classified.csv"
        classified.to_csv(output_path, index=False)
        return output_path

    def run(self) -> tuple:
        """Run full data-grounded variance analysis pipeline."""
        print(f"Loading data from: {self.data_dir}\n")

        gl_variance, budget_lines, mapping = self.load_data()
        gl_enriched, budget_enriched = self.enrich_with_hierarchy(
            gl_variance, budget_lines, mapping
        )

        classified = self.analyze_budget_lines(gl_enriched, budget_enriched)
        hierarchy_summary = self.generate_hierarchy_summary(classified)
        output_path = self.save_results(classified)

        print(f"✅ Data-grounded variance analysis complete")
        print(f"   Results saved to: {output_path}")
        print(f"   Budget lines analyzed: {len(classified)}")
        print(f"   Material variances: {classified['is_material'].sum()}")
        print(f"   CFO-flagged: {classified['cfo_flag'].sum()}")

        return classified, hierarchy_summary


def main():
    analyzer = VarianceAnalyzer()
    classified, hierarchy_summary = analyzer.run()

    # P&L section summary
    print("\n📊 P&L Section Summary:")
    for key, text in hierarchy_summary.items():
        if key.startswith("pl_section:"):
            print(f"  {text}")

    # Category summary
    print("\n📂 Category Summary:")
    for key, text in hierarchy_summary.items():
        if key.startswith("category:"):
            print(f"  {text}")

    # Material variances with data-grounded reasoning
    material = classified[classified["is_material"]].copy()
    if not material.empty:
        print("\n🔍 Material Variances:")
        for _, row in material.iterrows():
            flag = " 🚩" if row["cfo_flag"] else ""
            print(f"\n  [{row['pl_section']}] {row['budget_line_item']}{flag}")
            print(f"    Actual: ${row['actual_amount']:,.0f} | "
                  f"Plan: ${row['plan_amount']:,.0f} | "
                  f"Variance: ${row['variance_amount']:+,.0f} ({row['variance_pct']:+.1f}%)")
            print(f"    {row['reasoning']}")


if __name__ == "__main__":
    main()
