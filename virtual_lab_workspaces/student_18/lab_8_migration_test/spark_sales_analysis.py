from pyspark.sql import SparkSession
from pyspark.sql.functions import col, sum as spark_sum
from pyspark.sql.window import Window
from pyspark.sql.functions import row_number, dense_rank

spark = (
    SparkSession.builder
    .appName("SalesDataAnalysis")
    .master("local[2]")
    .config("spark.ui.enabled", "false")
    .getOrCreate()
)

# Load the CSV dataset
df = (
    spark.read
    .option("header", True)
    .option("inferSchema", True)
    .csv("/workspace/sales.csv")
)

print("\n1. Original sales data")
df.show()

# Calculate revenue for each order
sales_df = df.withColumn(
    "revenue",
    col("quantity") * col("unit_price")
)

print("\n2. Sales data with calculated revenue")
sales_df.show()

# Filter high-value orders
print("\n3. Orders with revenue above 10,000")
sales_df.filter(
    col("revenue") > 10000
).show()

# Aggregate revenue by category
print("\n4. Revenue by category")
sales_df.groupBy("category").agg(
    spark_sum("revenue").alias("total_revenue")
).orderBy(
    col("total_revenue").desc()
).show()

# Calculate total revenue
total = sales_df.agg(
    spark_sum("revenue").alias("total")
).first()["total"]

print("Total revenue:", total)
# 5. Write the processed data to Parquet
output_path = "/workspace/output/sales_parquet"

sales_df.write \
    .mode("overwrite") \
    .parquet(output_path)

print("\n5. Data successfully written to Parquet")
print("Output location:", output_path)

# 6. Read the Parquet data back
parquet_df = spark.read.parquet(output_path)

print("\n6. Data read back from Parquet")
parquet_df.show()

print("Records written and read:", parquet_df.count())

# 7. Register the DataFrame as a temporary SQL view
sales_df.createOrReplaceTempView("sales")

print("\n7. Spark SQL: Display all sales")
spark.sql("""
    SELECT *
    FROM sales
    ORDER BY order_id
""").show()

# 8. Find total revenue by region
print("\n8. Spark SQL: Revenue by region")
spark.sql("""
    SELECT
        region,
        SUM(revenue) AS total_revenue
    FROM sales
    GROUP BY region
    ORDER BY total_revenue DESC
""").show()

# 9. Find high-value orders
print("\n9. Spark SQL: Orders above 10000")
spark.sql("""
    SELECT order_id, product, region, revenue
    FROM sales
    WHERE revenue > 10000
    ORDER BY revenue DESC
""").show()

# 10. Find the highest-revenue product
print("\n10. Spark SQL: Revenue by product")
spark.sql("""
    SELECT
        product,
        SUM(revenue) AS total_revenue
    FROM sales
    GROUP BY product
    ORDER BY total_revenue DESC
""").show()

# 11. Create a product master DataFrame
product_data = [
    ("Laptop", "TechCorp", "Premium"),
    ("Mouse", "PeriTech", "Standard"),
    ("Keyboard", "PeriTech", "Standard"),
    ("Monitor", "ViewMax", "Premium")
]

product_columns = ["product", "supplier", "product_segment"]

product_df = spark.createDataFrame(
    product_data,
    product_columns
)

print("\n11. Product master data")
product_df.show()

# 12. Join sales data with product master
joined_df = sales_df.join(
    product_df,
    on="product",
    how="inner"
)

print("\n12. Sales data joined with product master")
joined_df.select(
    "order_id",
    "product",
    "supplier",
    "product_segment",
    "region",
    "revenue"
).show()

print("Joined record count:", joined_df.count())

# 13. Rank orders by revenue within each region
region_window = Window.partitionBy("region").orderBy(
    col("revenue").desc()
)

ranked_df = sales_df.withColumn(
    "region_rank",
    dense_rank().over(region_window)
)

print("\n13. Revenue ranking within each region")
ranked_df.select(
    "order_id",
    "product",
    "region",
    "revenue",
    "region_rank"
).orderBy(
    "region",
    "region_rank"
).show()

# 14. Assign a unique row number within each region
row_number_df = sales_df.withColumn(
    "row_number",
    row_number().over(region_window)
)

print("\n14. Row numbers within each region")
row_number_df.select(
    "order_id",
    "product",
    "region",
    "revenue",
    "row_number"
).orderBy(
    "region",
    "row_number"
).show()

# 15. Calculate cumulative revenue within each region
running_window = (
    Window.partitionBy("region")
    .orderBy(col("order_id"))
    .rowsBetween(
        Window.unboundedPreceding,
        Window.currentRow
    )
)

cumulative_df = sales_df.withColumn(
    "cumulative_revenue",
    spark_sum("revenue").over(running_window)
)

print("\n15. Cumulative revenue within each region")

cumulative_df.select(
    "order_id",
    "product",
    "region",
    "revenue",
    "cumulative_revenue"
).orderBy(
    "region",
    "order_id"
).show()

# 16. Create a regional revenue summary
region_summary = sales_df.groupBy("region").agg(
    spark_sum("revenue").alias("total_revenue")
).orderBy("region")

print("\n16. Regional revenue summary")
region_summary.show()

# 17. Export the summary to CSV
output_path = "/workspace/output/revenue_by_region_csv"

region_summary.write \
    .mode("overwrite") \
    .option("header", True) \
    .csv(output_path)

print("\n17. Regional summary saved to:", output_path)

# 18. Read the exported CSV back into Spark
saved_summary = (
    spark.read
    .option("header", True)
    .option("inferSchema", True)
    .csv(output_path)
)

print("\n18. Verify the exported CSV")
saved_summary.orderBy("region").show()

print("Exported summary record count:", saved_summary.count())

# 19. RDD Word Count - MapReduce-style processing

text_data = [
    "big data spark big data",
    "spark python big data",
    "python spark analytics"
]

# Create an RDD
text_rdd = spark.sparkContext.parallelize(text_data)

# Map phase: split lines into individual words
words_rdd = text_rdd.flatMap(
    lambda line: line.lower().split()
)

# Map phase: assign a count of 1 to each word
word_pairs_rdd = words_rdd.map(
    lambda word: (word, 1)
)

# Reduce phase: combine counts for each word
word_counts_rdd = word_pairs_rdd.reduceByKey(
    lambda a, b: a + b
)

print("\n19. RDD Word Count Results")

for word, count in sorted(word_counts_rdd.collect()):
    print(f"{word}: {count}")


# 20. MapReduce-style sales aggregation by category

category_revenue_rdd = (
    sales_df
    .select("category", "revenue")
    .rdd
    .map(lambda row: (row["category"], row["revenue"]))
    .reduceByKey(lambda a, b: a + b)
)

print("\n20. RDD Sales Aggregation by Category")

for category, revenue in sorted(category_revenue_rdd.collect()):
    print(f"{category}: {revenue}")
spark.stop()