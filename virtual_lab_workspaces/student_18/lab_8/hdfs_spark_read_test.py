from pyspark.sql import SparkSession

spark = (
    SparkSession.builder
    .appName("LMSHDFSIntegrationTest")
    .master("local[2]")
    .config("spark.ui.enabled", "false")
    .getOrCreate()
)

try:
    # 1. Read the file stored in HDFS
    input_path = (
        "hdfs://localhost:9000/user/test/hdfs_ui_test.txt"
    )

    df = spark.read.text(input_path)

    print("\n1. Data read from HDFS")
    df.show(truncate=False)

    line_count = df.count()
    print("Total lines read:", line_count)

    # 2. Write processed data back to HDFS
    hdfs_output = (
        "hdfs://localhost:9000/user/test/spark_processed"
    )

    df.coalesce(1).write.mode("overwrite").text(hdfs_output)

    print("\n2. Processed output written to HDFS")
    print("HDFS output:", hdfs_output)

    # 3. Write a local summary into the shared workspace
    summary = spark.createDataFrame(
        [(line_count,)],
        ["line_count"]
    )

    local_output = "file:///workspace/hdfs_spark_output"

    summary.write \
        .mode("overwrite") \
        .option("header", True) \
        .csv(local_output)

    print("\n3. Local summary saved")
    print("Workspace output:", "/workspace/hdfs_spark_output")

    print("\nHDFS and PySpark integration test completed.")

finally:
    spark.stop()