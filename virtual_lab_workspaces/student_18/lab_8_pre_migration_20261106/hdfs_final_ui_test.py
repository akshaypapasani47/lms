from pyspark.sql import SparkSession

spark = (
    SparkSession.builder
    .appName("HDFSFinalUITest")
    .master("local[2]")
    .config("spark.ui.enabled", "false")
    .getOrCreate()
)

try:
    # Read the existing file from HDFS
    input_path = "hdfs://localhost:9000/user/test/hdfs_ui_test.txt"
    df = spark.read.text(input_path)

    print("1. Data read from HDFS:")
    df.show(truncate=False)

    line_count = df.count()
    print("Line count:", line_count)

    # Write processed data back to HDFS
    output_path = "hdfs://localhost:9000/user/test/final_spark_output"

    df.write.mode("overwrite").text(output_path)

    print("2. Spark output written to HDFS:", output_path)

    # Create a simple CSV file that the LMS file manager can open
    with open(
        "/workspace/hdfs_final_summary.csv",
        "w",
        encoding="utf-8",
        newline=""
    ) as output_file:
        output_file.write("line_count\n")
        output_file.write(f"{line_count}\n")

    print("3. Local CSV created: /workspace/hdfs_final_summary.csv")
    print("HDFS final UI test completed successfully.")

finally:
    spark.stop()