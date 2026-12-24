-- Tables for the Olist batch pipeline.
-- Create them with:  .venv/bin/python create_tables.py
--
-- stg_ tables hold the raw copy of one day. Everything is text and nothing
-- is required, so a bad value can get in and be checked afterwards.
-- The clean tables have real types, keys and rules.

-- ---------------------------------------------------------------
-- Reference data, loaded once
-- ---------------------------------------------------------------
CREATE TABLE customers (
    customer_id              CHAR(32)     NOT NULL,
    customer_unique_id       CHAR(32)     NOT NULL,
    customer_zip_code_prefix CHAR(5)      NOT NULL,  -- text, to keep leading zeros
    customer_city            VARCHAR(100) NOT NULL,
    customer_state           CHAR(2)      NOT NULL,
    PRIMARY KEY (customer_id)
);

CREATE TABLE products (
    product_id            CHAR(32)     NOT NULL,
    product_category_name VARCHAR(100) NULL,  -- 610 products have no category
    PRIMARY KEY (product_id)
);

-- ---------------------------------------------------------------
-- Staging: raw copy of one day
-- The checks fill reject_reason. Empty means the row is good.
-- ---------------------------------------------------------------
CREATE TABLE stg_orders (
    order_id                      VARCHAR(255),
    customer_id                   VARCHAR(255),
    order_status                  VARCHAR(255),
    order_purchase_timestamp      VARCHAR(255),
    order_approved_at             VARCHAR(255),
    order_delivered_carrier_date  VARCHAR(255),
    order_delivered_customer_date VARCHAR(255),
    order_estimated_delivery_date VARCHAR(255),
    stg_id        INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    reject_reason VARCHAR(100) NULL
);

CREATE TABLE stg_order_items (
    order_id            VARCHAR(255),
    order_item_id       VARCHAR(255),
    product_id          VARCHAR(255),
    seller_id           VARCHAR(255),
    shipping_limit_date VARCHAR(255),
    price               VARCHAR(255),
    freight_value       VARCHAR(255),
    stg_id        INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    reject_reason VARCHAR(100) NULL
);

CREATE TABLE stg_order_payments (
    order_id             VARCHAR(255),
    payment_sequential   VARCHAR(255),
    payment_type         VARCHAR(255),
    payment_installments VARCHAR(255),
    payment_value        VARCHAR(255),
    stg_id        INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    reject_reason VARCHAR(100) NULL
);

-- ---------------------------------------------------------------
-- Clean tables
-- ---------------------------------------------------------------
CREATE TABLE orders (
    order_id                      CHAR(32)    NOT NULL,
    customer_id                   CHAR(32)    NOT NULL,
    order_status                  VARCHAR(20) NOT NULL,
    order_purchase_timestamp      DATETIME    NOT NULL,
    order_approved_at             DATETIME    NULL,  -- empty for some orders
    order_delivered_carrier_date  DATETIME    NULL,
    order_delivered_customer_date DATETIME    NULL,
    order_estimated_delivery_date DATETIME    NOT NULL,
    PRIMARY KEY (order_id),
    INDEX idx_orders_purchase (order_purchase_timestamp),  -- find one day fast
    FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
);

-- One order can have several items, so the key needs both columns.
-- DECIMAL stores money exactly. FLOAT would add small rounding errors.
CREATE TABLE order_items (
    order_id            CHAR(32)      NOT NULL,
    order_item_id       INT           NOT NULL,
    product_id          CHAR(32)      NOT NULL,
    seller_id           CHAR(32)      NOT NULL,
    shipping_limit_date DATETIME      NOT NULL,
    price               DECIMAL(10,2) NOT NULL,
    freight_value       DECIMAL(10,2) NOT NULL,
    PRIMARY KEY (order_id, order_item_id),
    FOREIGN KEY (order_id) REFERENCES orders (order_id),
    FOREIGN KEY (product_id) REFERENCES products (product_id)
);

-- One order can be paid in several parts, for example voucher plus card.
CREATE TABLE order_payments (
    order_id             CHAR(32)      NOT NULL,
    payment_sequential   INT           NOT NULL,
    payment_type         VARCHAR(20)   NOT NULL,
    payment_installments INT           NOT NULL,
    payment_value        DECIMAL(10,2) NOT NULL,
    PRIMARY KEY (order_id, payment_sequential),
    FOREIGN KEY (order_id) REFERENCES orders (order_id)
);

-- ---------------------------------------------------------------
-- Pipeline records
-- ---------------------------------------------------------------
-- One row per run of one day. A run starts as 'running', so ended_at and
-- the counts are still empty at that point.
CREATE TABLE etl_runs (
    run_id        INT         NOT NULL AUTO_INCREMENT,
    batch_date    DATE        NULL,  -- empty for the final batch of rows without a day
    status        ENUM('running', 'success', 'failed') NOT NULL DEFAULT 'running',
    attempts      INT         NOT NULL DEFAULT 1,
    rows_read     INT         NULL,
    rows_loaded   INT         NULL,
    rows_rejected INT         NULL,
    started_at    DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    ended_at      DATETIME(3) NULL,
    error_message TEXT        NULL,
    PRIMARY KEY (run_id),
    INDEX idx_runs_date (batch_date)
);

-- One row per bad record. The original row is kept so it can be checked
-- and repaired later.
CREATE TABLE rejected_rows (
    rejected_id  INT          NOT NULL AUTO_INCREMENT,
    run_id       INT          NOT NULL,
    table_name   VARCHAR(64)  NOT NULL,
    row_key      VARCHAR(255) NULL,  -- empty when the key itself is missing
    reason       VARCHAR(100) NOT NULL,
    original_row JSON         NOT NULL,
    PRIMARY KEY (rejected_id),
    FOREIGN KEY (run_id) REFERENCES etl_runs (run_id)
);

-- ---------------------------------------------------------------
-- Warning, not a rejection: orders where the items plus freight do not
-- add up to the payments. We cannot tell which side is wrong, so the rows
-- stay loaded and a person should look at them.
-- ---------------------------------------------------------------
CREATE OR REPLACE VIEW suspicious_orders AS
SELECT i.order_id, i.items_total, p.payments_total
FROM (SELECT order_id, SUM(price + freight_value) AS items_total
      FROM order_items GROUP BY order_id) AS i
JOIN (SELECT order_id, SUM(payment_value) AS payments_total
      FROM order_payments GROUP BY order_id) AS p ON p.order_id = i.order_id
WHERE ABS(i.items_total - p.payments_total) > 0.05;
