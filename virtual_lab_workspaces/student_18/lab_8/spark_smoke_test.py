from pyspark.sql import SparkSession

spark = (
    SparkSession.builder
    .appName("LMSBigDataLabTest")
    .master("local[2]")
    .config("spark.ui.enabled", "false")
    .getOrCreate()
)

data = [
    (1, "Python", 100),
    (2, "Spark", 200),
    (3, "Hadoop", 300),
]

df = spark.createDataFrame(
    data,
    ["id", "technology", "sales"]
)

print("Spark version:", spark.version)

print("\nTechnology sales data:")
df.show()

print("\nTotal sales:")
df.agg({"sales": "sum"}).show()

spark.stop()