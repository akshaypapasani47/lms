CREATE DATABASE IF NOT EXISTS lms_ui_test;

DROP TABLE IF EXISTS lms_ui_test.sales_test;

CREATE TABLE lms_ui_test.sales_test (
    product STRING,
    region STRING,
    quantity INT,
    unit_price DOUBLE
)
STORED AS ORC;

INSERT INTO lms_ui_test.sales_test VALUES
('Laptop', 'South', 2, 55000.0),
('Mouse', 'West', 5, 500.0),
('Keyboard', 'South', 3, 1500.0),
('Monitor', 'West', 2, 12000.0);

SELECT
    region,
    SUM(quantity) AS total_quantity,
    SUM(quantity * unit_price) AS total_revenue
FROM lms_ui_test.sales_test
GROUP BY region
ORDER BY region;