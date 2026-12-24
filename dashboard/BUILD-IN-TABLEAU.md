# Build the dashboard in Tableau Public (about 1 hour)

`runs.csv` has one row per batch. `rejected.csv` has the number of rejected rows per day, table and reason.
Both name their data set: "original data" or "with planted errors".

1. Connect to `runs.csv` (Text file). Add `rejected.csv` as a second, separate data source.
2. **Sheet 1, Rows loaded per day:** `batch_date` (exact date) on Columns, `SUM(rows_loaded)` on Rows, line.
   Filter `data_set` = original data. The peak is Black Friday, 24 November 2017.
3. **Sheet 2, Rejected rows by reason:** from `rejected.csv`, `reason` on Rows, `SUM(rejected_rows)` on
   Columns, bar, sorted. Colour: `table_name`.
4. **Sheet 3, Load time and batch size:** `SUM(rows_read)` on Columns, `SUM(seconds)` on Rows, `batch_date`
   (exact date) on Detail, circles. Filter `data_set` = original data.
5. **Sheet 4, Key numbers:** `data_set` on Rows, then the number of rows in `runs.csv`, `SUM(rows_read)`,
   `SUM(rows_loaded)` and `SUM(rows_rejected)` as a text table.
6. **Dashboard:** key numbers on top, rows per day below, the other two side by side.
   Title: "Olist ETL pipeline monitoring". Subtitle: "Rejected rows come from errors planted on purpose."
7. File > Save to Tableau Public, then add the link and a screenshot to the README.

In `runs.csv`, one row per data set has no date. It is the final batch, for rows that belong to no day.
