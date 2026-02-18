"""
Budget Variance Calculator

Reads actual GL data and budget plan, calculates variance metrics.
"""

import pandas as pd
from pathlib import Path
from typing import Optional


class VarianceCalculator:
    """Calculate budget variance between actuals and plan."""

    def __init__(self, data_dir: Optional[Path] = None):
        """
        Initialize variance calculator.

        Args:
            data_dir: Directory containing budget data files.
                     Defaults to mock_data/budget_samples/
        """
        if data_dir is None:
            self.data_dir = Path(__file__).parent.parent / "mock_corp_fin_data" / "budget_samples"
        else:
            self.data_dir = Path(data_dir)

    def load_actuals(self) -> pd.DataFrame:
        """Load GL actuals from CSV."""
        actuals_path = self.data_dir / "gl_actuals.csv"
        if not actuals_path.exists():
            raise FileNotFoundError(f"GL actuals file not found: {actuals_path}")

        df = pd.read_csv(actuals_path)
        required_cols = ["account_code", "account_name", "amount", "period", "entity"]

        if not all(col in df.columns for col in required_cols):
            raise ValueError(f"GL actuals missing required columns. Expected: {required_cols}")

        return df

    def load_budget(self) -> pd.DataFrame:
        """Load budget plan from CSV."""
        budget_path = self.data_dir / "budget_plan.csv"
        if not budget_path.exists():
            raise FileNotFoundError(f"Budget plan file not found: {budget_path}")

        df = pd.read_csv(budget_path)
        required_cols = ["account_code", "account_name", "amount", "period", "entity"]

        if not all(col in df.columns for col in required_cols):
            raise ValueError(f"Budget plan missing required columns. Expected: {required_cols}")

        return df

    def calculate_variance(self) -> pd.DataFrame:
        """
        Calculate variance between actuals and budget.

        Returns:
            DataFrame with variance metrics:
            - account_code
            - account_name
            - actual_amount
            - plan_amount
            - variance_amount (actual - plan)
            - variance_pct ((actual - plan) / plan * 100)
            - period
            - entity
        """
        actuals = self.load_actuals()
        budget = self.load_budget()

        # Join on account_code, period, and entity
        variance = pd.merge(
            actuals,
            budget,
            on=["account_code", "period", "entity"],
            how="outer",
            suffixes=("_actual", "_plan")
        )

        # Use account_name from actuals, fallback to plan if missing
        variance["account_name"] = variance["account_name_actual"].fillna(
            variance["account_name_plan"]
        )

        # Fill missing amounts with 0
        variance["amount_actual"] = variance["amount_actual"].fillna(0)
        variance["amount_plan"] = variance["amount_plan"].fillna(0)

        # Calculate variance metrics
        variance["variance_amount"] = variance["amount_actual"] - variance["amount_plan"]

        # Calculate variance percentage (handle division by zero)
        variance["variance_pct"] = (
            (variance["variance_amount"] / variance["amount_plan"]) * 100
        ).round(1)

        # Replace inf/-inf (from division by zero) with None
        variance["variance_pct"] = variance["variance_pct"].replace([float('inf'), float('-inf')], None)

        # Select and rename final columns
        result = variance[[
            "account_code",
            "account_name",
            "amount_actual",
            "amount_plan",
            "variance_amount",
            "variance_pct",
            "period",
            "entity"
        ]].rename(columns={
            "amount_actual": "actual_amount",
            "amount_plan": "plan_amount"
        })

        return result

    def save_variance(self, variance_df: pd.DataFrame) -> Path:
        """
        Save variance results to CSV.

        Args:
            variance_df: Variance DataFrame to save

        Returns:
            Path to saved file
        """
        output_path = self.data_dir / "variance_results.csv"
        variance_df.to_csv(output_path, index=False)
        return output_path

    def run(self) -> pd.DataFrame:
        """
        Run full variance calculation pipeline.

        Returns:
            Variance DataFrame
        """
        print(f"Loading data from: {self.data_dir}")

        variance = self.calculate_variance()
        output_path = self.save_variance(variance)

        print(f"✅ Variance calculation complete")
        print(f"   Results saved to: {output_path}")
        print(f"   Total accounts: {len(variance)}")

        # Summary stats
        total_actual = variance["actual_amount"].sum()
        total_plan = variance["plan_amount"].sum()
        total_variance = variance["variance_amount"].sum()

        print(f"\n📊 Summary:")
        print(f"   Total Actual:   ${total_actual:,.2f}")
        print(f"   Total Plan:     ${total_plan:,.2f}")
        print(f"   Total Variance: ${total_variance:,.2f}")

        return variance


def main():
    """CLI entry point."""
    calculator = VarianceCalculator()
    variance = calculator.run()

    # Show sample results
    print("\n📋 Sample results (first 10 rows):")
    print(variance.head(10).to_string(index=False))


if __name__ == "__main__":
    main()
