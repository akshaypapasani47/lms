from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, round

spark = (
    SparkSession.builder
    .appName("LMS-CodeEditor-Spark-Test")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("ERROR")

try:
    # Read Hive-generated CSV
    input_file = "/workspace/bigdata_ui_test/hive_sales_summary.csv"

    df = (
        spark.read
        .option("header", True)
        .option("inferSchema", True)
        .csv(input_file)
    )

    print("\n========== SPARK INPUT DATA ==========")
    df.show()

    # Perform Spark transformations
    result = (
        df.withColumn(
            "average_revenue_per_unit",
            round(col("total_revenue") / col("total_quantity"), 2)
        )
        .orderBy("region")
    )

    print("\n========== SPARK PROCESSED DATA ==========")
    result.show()

    # Save the result as a CSV file
    output_file = Path(
        "/workspace/bigdata_ui_test/code_editor_spark_output.csv"
    )

    result.toPandas().to_csv(output_file, index=False)

    print("\nTotal records:", result.count())
    print("Output file:", output_file)
    print("PySpark Code Editor execution successful!")

finally:
    spark.stop()