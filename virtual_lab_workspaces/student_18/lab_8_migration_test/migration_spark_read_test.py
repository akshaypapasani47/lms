from pyspark.sql import SparkSession, functions as F

spark = (
    SparkSession.builder
    .appName("LMS-Existing-Data-Migration-Test")
    .getOrCreate()
)

print("SPARK VERSION:", spark.version)

input_path = "hdfs:///user/test/lms_wordcount_input/mapreduce_input.txt"

df = spark.read.text(input_path)

words = (
    df.select(
        F.explode(
            F.split(F.lower(F.col("value")), r"\s+")
        ).alias("word")
    )
    .filter(F.col("word") != "")
)

counts = words.groupBy("word").count().orderBy("word")

print("EXISTING HDFS INPUT:")
df.show(truncate=False)

print("SPARK WORD COUNT:")
counts.show(50, truncate=False)

print("INPUT RECORDS:", df.count())
print("TOTAL WORDS:", words.count())

print("SPARK MIGRATION TEST PASSED")

spark.stop()
