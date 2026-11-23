INSERT OVERWRITE DIRECTORY '/user/test/lms_hive_export'
ROW FORMAT DELIMITED
FIELDS TERMINATED BY ','
SELECT
    region,
    SUM(quantity) AS total_quantity,
    SUM(quantity * unit_price) AS total_revenue
FROM lms_ui_test.sales_test
GROUP BY region
ORDER BY region;