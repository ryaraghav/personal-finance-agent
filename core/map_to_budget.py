"""
Budget Line Aggregator

Maps GL account-level variance to budget line items for executive reporting.
Groups multiple GL accounts into summary budget categories.
"""

import pandas as pd
from pathlib import Path
from typing import Optional


class BudgetLineMapper:
    """Aggregate GL variance to budget line items."""

    def __init__(self, data_dir: Optional[Path] = None):
        """
        Initialize budget line mapper.

        Args:
            data_dir: Directory containing budget data files.
                     Defaults to mock_corp_fin_data/budget_samples/
        """
        if data_dir is None:
            self.data_dir = Path(__file__).parent.parent / "mock_corp_fin_data" / "budget_samples"
        else:
            self.data_dir = Path(data_dir)

    def load_variance_results(self) -> pd.DataFrame:
        """Load GL-level variance results."""
        variance_path = self.data_dir / "variance_results.csv"
        if not variance_path.exists():
            raise FileNotFoundError(f"Variance results not found: {variance_path}")

        df = pd.read_csv(variance_path)
        required_cols = [
            "account_code", "account_name", "actual_amount",
            "plan_amount", "variance_amount", "variance_pct",
            "period", "entity"
        ]

        if not all(col in df.columns for col in required_cols):
            raise ValueError(f"Variance results missing required columns. Expected: {required_cols}")

        return df

    def load_gl_mapping(self) -> pd.DataFrame:
        """Load GL account to budget line mapping."""
        mapping_path = self.data_dir / "gl_mapping.csv"
        if not mapping_path.exists():
            raise FileNotFoundError(f"GL mapping file not found: {mapping_path}")

        df = pd.read_csv(mapping_path)
        required_cols = ["gl_account_code", "budget_line_item"]

        if not all(col in df.columns for col in required_cols):
            raise ValueError(f"GL mapping missing required columns. Expected: {required_cols}")

        return df

    def aggregate_to_budget_lines(self) -> pd.DataFrame:
        """
        Aggregate GL variance to budget line items.

        Returns:
            DataFrame with budget line-level variance:
            - budget_line_item
            - actual_amount (sum of GL actuals)
            - plan_amount (sum of GL plans)
            - variance_amount (sum of GL variances)
            - variance_pct ((actual - plan) / plan * 100, recalculated)
            - period
            - entity
            - gl_account_count (number of GL accounts in this budget line)
        """
        variance = self.load_variance_results()
        mapping = self.load_gl_mapping()

        # Join variance with mapping
        merged = pd.merge(
            variance,
            mapping,
            left_on="account_code",
            right_on="gl_account_code",
            how="left"
        )

        # Flag unmapped accounts
        unmapped = merged[merged["budget_line_item"].isna()]
        if len(unmapped) > 0:
            print(f"⚠️  Warning: {len(unmapped)} GL accounts have no budget line mapping:")
            for _, row in unmapped.iterrows():
                print(f"   - {row['account_code']}: {row['account_name']}")
            print()

        # Drop unmapped accounts for aggregation
        mapped = merged[merged["budget_line_item"].notna()].copy()

        # Group by budget line item, period, entity
        agg = mapped.groupby(["budget_line_item", "period", "entity"]).agg({
            "actual_amount": "sum",
            "plan_amount": "sum",
            "variance_amount": "sum",
            "account_code": "count"  # Count of GL accounts
        }).reset_index()

        # Rename count column
        agg = agg.rename(columns={"account_code": "gl_account_count"})

        # Recalculate variance percentage at budget line level
        # (can't just average the GL-level percentages)
        agg["variance_pct"] = (
            (agg["variance_amount"] / agg["plan_amount"]) * 100
        ).round(1)

        # Replace inf/-inf with None
        agg["variance_pct"] = agg["variance_pct"].replace([float('inf'), float('-inf')], None)

        # Reorder columns
        result = agg[[
            "budget_line_item",
            "actual_amount",
            "plan_amount",
            "variance_amount",
            "variance_pct",
            "gl_account_count",
            "period",
            "entity"
        ]]

        return result

    def save_budget_variance(self, budget_variance: pd.DataFrame) -> Path:
        """
        Save budget line variance to CSV.

        Args:
            budget_variance: Budget line variance DataFrame

        Returns:
            Path to saved file
        """
        output_path = self.data_dir / "variance_by_budget_line.csv"
        budget_variance.to_csv(output_path, index=False)
        return output_path

    def run(self) -> pd.DataFrame:
        """
        Run full budget line aggregation pipeline.

        Returns:
            Budget line variance DataFrame
        """
        print(f"Loading data from: {self.data_dir}")

        budget_variance = self.aggregate_to_budget_lines()
        output_path = self.save_budget_variance(budget_variance)

        print(f"✅ Budget line aggregation complete")
        print(f"   Results saved to: {output_path}")
        print(f"   Total budget lines: {len(budget_variance)}")

        # Summary stats
        total_actual = budget_variance["actual_amount"].sum()
        total_plan = budget_variance["plan_amount"].sum()
        total_variance = budget_variance["variance_amount"].sum()

        print(f"\n📊 Summary:")
        print(f"   Total Actual:   ${total_actual:,.2f}")
        print(f"   Total Plan:     ${total_plan:,.2f}")
        print(f"   Total Variance: ${total_variance:,.2f}")

        return budget_variance


def main():
    """CLI entry point."""
    mapper = BudgetLineMapper()
    budget_variance = mapper.run()

    # Show all results
    print("\n📋 Budget line variance:")
    pd.set_option('display.max_rows', None)
    pd.set_option('display.width', None)
    print(budget_variance.to_string(index=False))


if __name__ == "__main__":
    main()
