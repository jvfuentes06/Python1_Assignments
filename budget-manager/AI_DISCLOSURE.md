# AI Disclosure

**Tool used:** Claude (Anthropic).

**What it generated or modified:**
- Release 1: all files in `src/budget_manager/` (except `analysis.py`), `tests/test_budget_manager.py`, the Release 1 sample CSVs, and the first drafts of README.md and DESIGN.md.
- Release 2: `src/budget_manager/analysis.py`, the pandas commands added to `cli.py` (`analyze`, `filter`, `export`, `to-csv`), `tests/test_analysis.py`, `data/transactions_r2.csv`, `data/transactions_invalid_r2.csv`, the files in `reports/`, and the Release 2 parts of README.md, DESIGN.md and INTERPRETATION.md.

**Why I used it:** I wanted a complete, working version of the pandas part quickly, so I could spend my time running it, checking the numbers and understanding how it works, instead of fighting syntax. The brief allows AI use, so I am being open about it and made sure I could verify the results.

**What I personally did:**
- I read the Practice 2 brief and decided to build on my Release 1 project instead of starting again, so the validation rules stay the same in both releases.
- I set up the project on my own computer (installed pandas, fixed my working folder and file permissions) and ran the full test suite myself: 37 tests, all passing.
- I ran every command from the README in my terminal and compared the output with the CSV: `analyze` on the valid file, `analyze` on the invalid file, `analyze` on a file that does not exist, `filter` by month and category, and `export` with `--force`.
- I added up the September EUR numbers by hand to check the monthly summary (example 1 below).
- I changed the allowed categories in `models.py` by adding two new ones, `education` and `investment`. I then made a small test CSV (`data/my_test.csv`) with one row of each and checked that `analyze` accepts them and ranks them correctly (education 40.00 = 61.54%, investment 25.00 = 38.46% of 65.00). I also re-ran all the tests to check that unknown categories such as `pets` are still rejected, and updated the category list in the README rules table so it matches the code.
- I read through `analysis.py` to understand how validation, grouping and percentages work, and I can explain them (last section).

## Two examples of AI output I checked

**1. Monthly summary**
- Input: `python3 -m budget_manager analyze data/transactions_r2.csv`
- Expected (my own addition from the CSV): EUR September income is 2100 + 120 = 2220.00. September expenses are 850 + 18.50 + 2.40 + 42.30 + 65 + 30 + 27.80 + 15 + 20 = 1071.00. The balance is 1149.00.
- Actual: 2220.0 income, 1071.0 expenses, 1149.0 balance.
- Correction: none needed. The USD rows are separate and never added to EUR, which I also checked in the output.

**2. Filter test**
- Input: `filter data/transactions_r2.csv --month 2026-10 --category food`
- Expected: the first version of the test expected the IDs T014, T018, T020, T023 (sorted by ID).
- Actual: T014, T023, T018, T020. The output is sorted by date, and T023 is dated 2026-10-10, which falls between T014 and T018. I saw the same order in my terminal.
- Correction: the code was right and the expected value in the AI's test was wrong, so the test was corrected to say "ordered by date". This shows that AI-written tests can contain mistakes, which is why I ran everything myself.

## In my own words

**Monthly grouping.** Each valid transaction gets a `month` column taken from its date (for example 2026-09). Then pandas groups the rows by currency and month with a pivot table, adds up the amounts separately for income and expense, and I calculate balance as income minus expenses. If a month has no income, it shows 0 instead of an empty value.

**Category percentage.** I add up the expenses for each category within one currency. The percentage is that category total divided by the total expenses of the same currency, times 100. The denominator is printed in its own column. If a currency has no expenses, the program shows N/A instead of dividing by zero.

**Invalid rows.** The program checks every row and writes down all the problems it finds, with the row number from the CSV file. Invalid rows are left out of the analysis but never fixed or deleted, and the original file is never changed. If an ID appears more than once, I exclude all copies, because I can't know which one is correct, and I report which rows are involved.