from pathlib import Path
import pandas as pd

folder = Path("/workspace/bigdata_ui_test")

# Read the CSV exported from Hive
input_file = folder / "hive_sales_summary.csv"
df = pd.read_csv(input_file)

print("========== INPUT DATA ==========")
print(df)

# Process the data
df["average_revenue_per_unit"] = (
    df["total_revenue"] / df["total_quantity"]
).round(2)

print("\n========== PROCESSED DATA ==========")
print(df)

# Generate a report
output_file = folder / "code_editor_output.csv"
df.to_csv(output_file, index=False)

print("\nTotal records:", len(df))
print("Total revenue:", df["total_revenue"].sum())
print("Output saved:", output_file)

print("\nCode Editor execution successful!")