# SQL migration parity practice lab

**AI-assisted study material for this synthetic portfolio project.** No new production or employer experience is claimed. Work through each query yourself before looking at the checks below.

## Goal (45–60 minutes)

Use SQL to detect migration discrepancies. Start with `SELECT`, `WHERE` and `GROUP BY`; move to `HAVING`, anti-joins, and a row-level comparison. This complements the Python validator rather than replacing its input validation.

## Set up the practice tables

From the repository root, use the SQLite command-line tool if installed:

```text
sqlite3 :memory:
.mode csv
.import data/source.csv source_orders
.import data/target_faulty.csv target_orders
.headers on
.mode column
```

All fields imported by the SQLite shell may initially have text affinity. For this fixture, compare amounts as integer cents with `CAST(amount_cents AS INTEGER)`. A production pipeline should validate and type fields **before** using them, as this project's Python CLI does. Do not silently cast malformed input in a real migration.

## Exercises — attempt without the answers

1. Show all the French orders in the source snapshot. Return the ID, status and amount.
2. Count the rows in each snapshot. Then compute the total amount in cents in each snapshot.
3. Group the target by `billing_month` and `market`, showing the number of records and total amount. Sort by month and market.
4. Identify any order IDs appearing more than once in the target. Why would using `DISTINCT` be a bad fix before investigating the duplicates?
5. Find source order IDs missing from the target, then target order IDs missing from the source. Use `NOT EXISTS` or a left anti-join. Why might equal counts still hide a migration problem?
6. Compare the status and amount of matching order IDs, **excluding ambiguous duplicate keys on either side**. Return only changed records.
7. Explain how you would adapt these checks to a Spark or warehouse migration and where you would put the checks in the cutover plan. Do not claim to have executed them at scale.

<details>
<summary>Expected checks and example solutions (open after attempting)</summary>

### 1. Filter

```sql
SELECT order_id, status, amount_cents
FROM source_orders
WHERE market = 'FR'
ORDER BY order_id;
```

Expected IDs: ORD-1001, ORD-1002, ORD-1004.

### 2. Totals

```sql
SELECT 'source' AS snapshot, COUNT(*) AS row_count,
       SUM(CAST(amount_cents AS INTEGER)) AS total_cents
FROM source_orders
UNION ALL
SELECT 'target', COUNT(*), SUM(CAST(amount_cents AS INTEGER))
FROM target_orders;
```

| snapshot | row_count | total_cents |
|---|---:|---:|
| source | 6 | 27698 |
| target | 7 | 28997 |

### 3. Grouped totals

```sql
SELECT billing_month, market, COUNT(*) AS row_count,
       SUM(CAST(amount_cents AS INTEGER)) AS total_cents
FROM target_orders
GROUP BY billing_month, market
ORDER BY billing_month, market;
```

| billing_month | market | row_count | total_cents |
|---|---|---:|---:|
| 2027-01 | DE | 1 | 10500 |
| 2027-01 | FR | 3 | 5297 |
| 2027-02 | DE | 1 | 7600 |
| 2027-02 | FR | 1 | 0 |
| 2027-02 | NL | 1 | 5600 |

### 4. Duplicate keys

```sql
SELECT order_id, COUNT(*) AS row_count
FROM target_orders
GROUP BY order_id
HAVING COUNT(*) > 1;
```

Expected: ORD-1001, 2 rows. The migration contract requires one order per ID. Deduplicating without understanding lineage could hide a material error.

### 5. Missing and extra keys

```sql
SELECT DISTINCT s.order_id
FROM source_orders AS s
WHERE NOT EXISTS (
  SELECT 1 FROM target_orders AS t
  WHERE t.order_id = s.order_id
);
```

Expected missing: ORD-1006. Swap the table names and aliases consistently for the extra-key check; expected extra: ORD-9999.

### 6. Values for unambiguous matches

```sql
WITH source_unique AS (
  SELECT order_id FROM source_orders
  GROUP BY order_id HAVING COUNT(*) = 1
), target_unique AS (
  SELECT order_id FROM target_orders
  GROUP BY order_id HAVING COUNT(*) = 1
)
SELECT s.order_id, s.status AS source_status,
       t.status AS target_status,
       CAST(s.amount_cents AS INTEGER) AS source_cents,
       CAST(t.amount_cents AS INTEGER) AS target_cents
FROM source_orders AS s
JOIN source_unique AS su ON su.order_id = s.order_id
JOIN target_unique AS tu ON tu.order_id = s.order_id
JOIN target_orders AS t ON t.order_id = s.order_id
WHERE s.status <> t.status
   OR CAST(s.amount_cents AS INTEGER) <> CAST(t.amount_cents AS INTEGER)
ORDER BY s.order_id;
```

Expected differences: ORD-1002 (REFUNDED → BOOKED), ORD-1005 (7800 → 7600 cents). ORD-1001 is not inspected here because its duplicate failure is already reported. The actual validator also checks other attributes; this exercise focuses on two fields.

### 7. Explain the decision

Start with grain, typed inputs and a consistent snapshot; check duplicates, missing/extra keys, comparable attributes and grouped totals. In Spark use grouping and anti-join operations; measure partition skew and compare on representative authorized data. Treat differences as exceptions to investigate before sign-off. Even matching aggregate totals cannot justify a cutover by themselves.

</details>

## Verify against the existing validator

```bash
python3 validate_migration.py --source data/source.csv --target data/target_faulty.csv
python3 -m unittest discover -v
```

The deliberately faulty run returns exit code 1. The test suite should pass on the supplied fixtures. Compare the actual report with your SQL result; the SQL worksheet is not a full replacement for the validator.

## Interview self-check

- Explain the difference between `WHERE` and `HAVING`.
- Why do duplicate keys make a normal join unreliable?
- When is an anti-join safer than comparing totals?
- What is the difference between data quality and migration parity?
- State exactly what you personally practiced; describe the repository as an AI-assisted synthetic portfolio prototype.

**Stretch exercise:** create a new local synthetic target copy that preserves all global totals while moving one order to another market. Predict which checks fail before running the validator. Do not commit generated outputs or real customer data.
