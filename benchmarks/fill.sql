-- A million orders and products, three million order lines, 200,000 customers.
INSERT INTO shop_category (name, slug, description)
SELECT 'Category ' || n, 'category-' || n, '' FROM generate_series(1, 40) n;
INSERT INTO shop_supplier (name, country, email, website)
SELECT 'Supplier ' || n, (ARRAY['Spain', 'Italy', 'Greece', 'Norway'])[1 + n % 4], '', ''
FROM generate_series(1, 5000) n;
INSERT INTO shop_shipper (name, phone)
SELECT 'Shipper ' || n, '' FROM generate_series(1, 5) n;
INSERT INTO shop_customer (company, contact, city, country)
SELECT initcap(substr(md5(n::text), 1, 7)) || ' Trading ' || n, 'Contact ' || n,
       'City ' || n % 900, 'Greece'
FROM generate_series(1, 200000) n;
INSERT INTO shop_product (name, category_id, supplier_id, image, description, unit_price,
                          units_in_stock, status, discontinued, available_from, created)
SELECT initcap(substr(md5(n::text), 1, 7)) || ' olives ' || n,
       (SELECT min(id) FROM shop_category) + n % 40,
       (SELECT min(id) FROM shop_supplier) + n % 5000, '', '', 1 + n % 5000 / 100.0,
       n % 300, CASE WHEN n % 5 = 0 THEN 'draft' ELSE 'published' END, n % 50 = 0,
       date '2020-01-01' + n % 2000, now()
FROM generate_series(1, 1000000) n;
INSERT INTO shop_order (status, reason, customer_id, shipper_id, ordered, required, shipped)
SELECT CASE WHEN n % 20 = 0 THEN 'open' ELSE 'shipped' END, '',
       (SELECT min(id) FROM shop_customer) + n % 200000,
       (SELECT min(id) FROM shop_shipper) + n % 5, date '2019-01-01' + n / 400, NULL, NULL
FROM generate_series(1, 1000000) n;
INSERT INTO shop_orderline (order_id, product_id, unit_price, quantity, position)
SELECT (SELECT min(id) FROM shop_order) + n % 1000000,
       (SELECT min(id) FROM shop_product) + (n::bigint * 7919 + n / 1000000 * 13) % 1000000, 5, 1 + n % 9,
       n / 1000000
FROM generate_series(0, 2999999) n;
ANALYZE;
