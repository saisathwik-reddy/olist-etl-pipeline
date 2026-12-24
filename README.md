# Olist Batch ETL Pipeline

A Python pipeline that loads e-commerce orders into MySQL one day at a time. It checks every row,
keeps rejected rows with a reason, retries when the database is unavailable, and records every run.

**Stack:** Python (pandas, SQLAlchemy), MySQL, pytest, Tableau

## Results

| | |
|---|---|
| Batches | 635 (634 days, plus one for rows that belong to no day) |
| Rows loaded | 315,977 of 315,977, matching the source counts and totals |
| Full load | 36 seconds on a laptop with a local database |
| Automatic tests | 39 |

## How it works

```mermaid
flowchart LR
    A[CSV files] --> B[One day of orders,<br/>items and payments]
    B --> C[(Staging tables<br/>all text)]
    C --> D{Checks}
    D -->|good| E[(Clean tables)]
    D -->|bad| F[(rejected_rows<br/>reason + original row)]
    E --> G[Rows read =<br/>loaded + rejected?]
    F --> G
    G --> H[(etl_runs)]
```

- **Safe to run twice.** A run replaces its day instead of adding to it.
- **All or nothing.** Each day is one transaction. If anything fails, that day is undone.
- **Nothing disappears.** If rows read does not equal rows loaded plus rejected, the batch fails.
- **Retries only where they help.** Lost connections are retried after 5, 10 and 20 seconds. Bad data is not.
- **Continues where it stopped.** `run_all.py --resume` loads only the missing days.

## Do the checks work?

The Olist data passes every check, so I planted errors in a copy of it: 1,000 per run, two runs with
different random rows. The numbers below are both runs together.

| Planted error | Planted | Rejected | Warned | Missed |
|---|---|---|---|---|
| Missing price | 200 | 200 | 0 | 0 |
| Negative payment | 200 | 200 | 0 | 0 |
| Decimal comma (`58,90`) | 200 | 200 | 0 | 0 |
| Delivered before purchased | 200 | 200 | 0 | 0 |
| Payment without an order | 200 | 200 | 0 | 0 |
| Same row twice | 200 | 200 | 0 | 0 |
| Price 100 times too high | 200 | 0 | 199 | 1 |
| Payment digits swapped | 200 | 0 | 197 | 3 |
| Delivery date one month late | 200 | 0 | 0 | 200 |
| Wrong product | 200 | 0 | 0 | 200 |

No good row was rejected by mistake. Another 454 items and payments were rejected because the order
they belong to was rejected.

The first six errors break a rule that the checks were written for, so catching all of them is
expected. The last four look like normal values. A single row cannot reveal them, so a view compares
the items and freight of each order with its payments and warns if they differ.

## Limitations

- Values that look plausible but are wrong, such as a late date or the wrong product, are not found.
- The payment comparison also flags 260 orders in the original data. It is a warning, because the
  data does not show which side is wrong.
- 166 original orders were handed to the carrier before they were purchased. They are loaded, because
  it is unclear which date is wrong.
- If an order's purchase date is corrected to an earlier day in the source, the first full reload
  rejects it as already loaded. A second full reload fixes it.
- It is a personal batch project on one computer. It has no scheduler and assumes one run at a time.

## Run it

[SETUP.md](SETUP.md) has every step, including MySQL and the data. After setup:

```bash
.venv/bin/python run_day.py 2017-11-24    # one day
.venv/bin/python run_all.py               # everything
.venv/bin/python error_experiment.py      # the error test
.venv/bin/python -m pytest                # automatic tests
```

| File | What it does |
|---|---|
| `sql/01_tables.sql` | Tables and the warning view |
| `etl/extract.py` | Reads the CSV files and picks one day |
| `etl/checks.py` | The quality checks |
| `etl/load.py` | Staging, clean tables, reconciliation |
| `etl/runs.py` | Run log and retries |

## Credits

Data: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce),
CC BY-NC-SA 4.0. The CSV files are not in this repository.

Built with the help of an AI coding assistant (Claude).
