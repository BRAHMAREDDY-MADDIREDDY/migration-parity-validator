# SQL fundamentals: WHERE versus HAVING

**AI-assisted guided practice.** This is study material for the synthetic migration validator, not completed learner work or production experience.

**Time:** 20 minutes. **Prerequisites:** SELECT, WHERE, COUNT and GROUP BY. Work through each step before asking for the solution.

## 1. Understand the two filters (3 minutes)

- `WHERE` filters individual input rows before aggregation.
- `GROUP BY` combines the remaining rows by a chosen key.
- `HAVING` filters the resulting groups, often using an aggregate such as `COUNT(*)`.

Think of a group as one supplier with several mapping records. Filtering groups by the number of missing fields is different from filtering individual mapping records.

## 2. Create a synthetic example (5 minutes)

Run the following in a fresh SQLite or PostgreSQL practice database. The example uses fictional supplier mappings, not data in the existing order migration fixture.

```sql
CREATE TABLE mappings (
  supplier TEXT NOT NULL,
  requirement TEXT NOT NULL,
  mapping_status TEXT NOT NULL
);

INSERT INTO mappings VALUES
  ('A', 'required', 'missing'),
  ('A', 'required', 'present'),
  ('A', 'optional', 'missing'),
  ('B', 'required', 'missing'),
  ('B', 'required', 'missing');
```

A mapping row represents one field check. A required missing field is a data-quality issue; an optional missing field is not an issue for this exercise. Multiple rows for one supplier are intentional.

## 3. Write the query yourself (8 minutes)

1. Select all rows and explain the three columns.
2. Keep only the rows where the requirement is required and the status is missing. Count the rows that remain.
3. Group those filtered rows by supplier. Return the supplier and the number of missing required mappings.
4. Add a group filter: return suppliers with **at least two missing required mappings**.
5. Predict what changes if you accidentally omit the required-field condition. Run your version to check the prediction.

Use `WHERE`, `GROUP BY` and `HAVING`. Do not use a subquery to avoid practicing HAVING. Write your own solution before consulting any answer.

## 4. Connect it to the real project (2 minutes)

The `data/target_faulty.csv` fixture has repeated order IDs. The validator uses grouped key counts and restricts comparable keys with `HAVING COUNT(*) = 1`. The [existing practice lab](sql-practice-lab.md) has a duplicate-key query.

For a new practice task, consider only French orders in the faulty target. Then return only order IDs occurring more than once among those French rows. Explain which part of the task needs the row filter and which needs the group filter. This is a quick exercise, not the complete migration control.

## 5. Interview self-check (2 minutes)

Explain in your own words, in 30 seconds:

- Why is WHERE used for a field requirement and status?
- Why does a count threshold belong in HAVING?
- What can go wrong if an optional field is included in the count?

Try the same explanation in simple French. Start with: « WHERE filtre les lignes. HAVING filtre les groupes après l'agrégation. »

The two fixtures and expected checks have been validated in SQLite. The solution is deliberately not included in this worksheet; show your query and reasoning first. Keep generated answers and practice data local rather than publishing them as independent work.
