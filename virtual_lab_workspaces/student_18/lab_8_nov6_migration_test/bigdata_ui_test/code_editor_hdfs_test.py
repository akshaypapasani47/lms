
from pyspark.sql import SparkSession
from pyspark.sql.functions import (
    col, lower, regexp_replace,
    split, explode, trim, length
)

spark = (
    SparkSession.builder
    .appName("LMS-CodeEditor-HDFS-Test")
    .config("spark.hadoop.dfs.replication", "1")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("ERROR")

try:
    # Read the input file directly from HDFS.
    input_path = (
        "hdfs://localhost:9000/"
        "user/test/lms_wordcount_input/mapreduce_input.txt"
    )

    output_path = (
        "hdfs://localhost:9000/"
        "user/test/code_editor_hdfs_wordcount"
    )

    df = spark.read.text(input_path)

    print("========== HDFS INPUT ==========")
    df.show(truncate=False)

    # Convert input lines into individual words.
    words = (
        df.select(
            explode(
                split(
                    regexp_replace(
                        lower(col("value")),
                        r"[^a-z0-9\s]",
                        " "
                    ),
                    r"\s+"
                )
            ).alias("word")
        )
        .filter(length(trim(col("word"))) > 0)
    )

    counts = (
        words.groupBy("word")
        .count()
        .orderBy("word")
    )

    print("========== SPARK WORD COUNT ==========")
    counts.show(truncate=False)

    # Validate against the known input dataset.
    expected = {
        "big": 3,
        "data": 3,
        "hadoop": 2,
        "hive": 1,
        "lab": 1,
        "lms": 1,
        "mapreduce": 1,
        "processes": 1,
        "spark": 1
    }

    actual = {
        row["word"]: row["count"]
        for row in counts.collect()
    }

    assert actual == expected, (
        f"Unexpected results: {actual}"
    )

    # Write the processed result directly to HDFS.
    (
        counts.coalesce(1)
        .write
        .mode("overwrite")
        .option("header", True)
        .csv(output_path)
    )

    # Also save a local CSV for File Manager.
    local_output = (
        "/workspace/bigdata_ui_test/"
        "code_editor_hdfs_wordcount.csv"
    )

    counts.toPandas().to_csv(
        local_output,
        index=False
    )

    print("Total unique words:", len(actual))
    print("Total word occurrences:", sum(actual.values()))
    print("HDFS output:", output_path)
    print("Local output:", local_output)
    print("Direct HDFS Code Editor test successful!")

finally:
    spark.stop()
