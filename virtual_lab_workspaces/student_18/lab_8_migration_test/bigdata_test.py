from pyspark.sql import SparkSession

spark = (
    SparkSession.builder
    .master("local[2]")
    .appName("LMSBigDataTest")
    .getOrCreate()
)

data = [
    (1, "Alice", 50000),
    (2, "Bob", 60000),
    (3, "Charlie", 70000),
]

df = spark.createDataFrame(
    data,
    ["id", "name", "salary"]
)

df.show()
print("Employee count:", df.count())
print(
    "Average salary:",
    df.agg({"salary": "avg"}).first()[0]
)

spark.stop()