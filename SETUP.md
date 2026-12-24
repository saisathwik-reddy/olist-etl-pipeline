# Setup

Run the commands in this folder (`olist-etl-pipeline`).

## 1. Python packages

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## 2. MySQL

1. Open https://dev.mysql.com/downloads/mysql/ and choose the 8.4 LTS version, macOS, **ARM 64-bit DMG** (Apple Silicon).
2. Run the installer. Choose a root password and keep it somewhere safe.
3. Start the server (asks for your Mac password; repeat after a restart if needed):

```bash
sudo /usr/local/mysql/support-files/mysql.server start
```

## 3. Database and user

If the installer gave you a temporary root password, change it first:

```bash
/usr/local/mysql/bin/mysqladmin -u root -p password
```

Then create the database:

```bash
.venv/bin/python create_database.py
```

It asks for the MySQL root password, creates the database `olist_etl` and the user
`etl_user`, and saves that user's random password in `.env`, which Git ignores.
The pipeline uses `etl_user`, not root, so it can only touch its own database.

## 4. Data

Download the "Brazilian E-Commerce Public Dataset by Olist" from
https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce, unzip it, and put the CSV files in `data/`.

## 5. Check

```bash
.venv/bin/python check_setup.py
```

It should list five files and the MySQL version, then print "Step 1 done."

## 6. Create the tables and load a day

```bash
.venv/bin/python create_tables.py
.venv/bin/python load_reference.py
.venv/bin/python run_day.py 2017-11-24
.venv/bin/python -m pytest
```

## 7. Load everything

```bash
.venv/bin/python run_all.py
```

If the database stops for longer than the retries wait, start it again and continue:

```bash
.venv/bin/python run_all.py --resume
```

## 8. Error experiment

```bash
.venv/bin/python error_experiment.py
```

Plants 1,000 known errors in a copy of the data (about 2 minutes) and writes what was found to `results/`.
