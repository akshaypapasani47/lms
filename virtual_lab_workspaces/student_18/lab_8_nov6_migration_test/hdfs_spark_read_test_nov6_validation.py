from pyspark.sql import SparkSession

spark = (
    SparkSession.builder
    .appName("LMSStudent18MigrationValidation")
    .master("local[2]")
    .config("spark.ui.enabled", "false")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")

try:
    input_path = "hdfs://localhost:9000/user/test/hdfs_ui_test.txt"

    df = spark.read.text(input_path)

    print("\n1. Existing HDFS data:")
    df.show(truncate=False)

    line_count = df.count()
    print("Total lines read:", line_count)

    hdfs_output = "hdfs://localhost:9000/user/test/spark_processed_nov6_validation"

    df.coalesce(1).write.mode("errorifexists").text(hdfs_output)

    print("\n2. Processed data written to HDFS:", hdfs_output)

    summary = spark.createDataFrame([(line_count,)], ["line_count"])

    local_output = "file:///workspace/hdfs_spark_output_nov6_validation"

    summary.write \
        .mode("errorifexists") \
        .option("header", True) \
        .csv(local_output)

    print("\n3. Local summary saved:", local_output)

    print("\nSPARK MIGRATION VALIDATION PASSED")

finally:
    spark.stop()
