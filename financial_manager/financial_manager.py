"""
Financial Manager - a command-line tool to view, analyze and update
bank transactions stored in transactions.csv.

Run it from the folder that contains transactions.csv:
    python financial_manager.py
"""

import csv
import os
from datetime import datetime

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_FILE = os.path.join(BASE_DIR, "transactions.csv")
SUMMARY_FILE = os.path.join(BASE_DIR, "financial_summary.txt")
FIELDNAMES = ["date", "description", "category", "type", "amount"]
CURRENCY = "EUR"

# Optional extension (budgets). Set to False to hide menu option 7.
ENABLE_BUDGETS = True
budgets = {}  # {"food": 200.0}  -> keys are lowercase category names


# --------------------------------------------------------------------------
# File handling
# --------------------------------------------------------------------------
def load_transactions():
    """Read the CSV and return a list of dictionaries (amount as float)."""
    transactions = []
    try:
        with open(CSV_FILE, newline="", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            for row in reader:
                try:
                    transactions.append({
                        "date": row["date"].strip(),
                        "description": row["description"].strip(),
                        "category": row["category"].strip(),
                        "type": row["type"].strip().lower(),
                        "amount": float(row["amount"]),
                    })
                except (ValueError, KeyError, AttributeError):
                    print(f"Skipping invalid row: {row}")
    except FileNotFoundError:
        print(f"File not found: {CSV_FILE}")
    return transactions


def save_transaction(transaction):
    """Append ONE transaction to the CSV without touching existing rows."""
    file_exists = os.path.exists(CSV_FILE) and os.path.getsize(CSV_FILE) > 0

    # Make sure the file ends with a newline before appending
    if file_exists:
        with open(CSV_FILE, "rb") as file:
            file.seek(-1, os.SEEK_END)
            needs_newline = file.read(1) not in (b"\n", b"\r")
        if needs_newline:
            with open(CSV_FILE, "a", encoding="utf-8") as file:
                file.write("\n")

    with open(CSV_FILE, "a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDNAMES)
        if not file_exists:
            writer.writeheader()
        writer.writerow({**transaction, "amount": f"{transaction['amount']:.2f}"})


# --------------------------------------------------------------------------
# Calculations (shared by several menu options)
# --------------------------------------------------------------------------
def total_by_type(transactions, tx_type):
    return sum(t["amount"] for t in transactions if t["type"] == tx_type)


def expenses_by_category(transactions):
    """Return {category: total_spent} for expenses only."""
    totals = {}
    for t in transactions:
        if t["type"] == "expense":
            totals[t["category"]] = totals.get(t["category"], 0) + t["amount"]
    return totals


# --------------------------------------------------------------------------
# Menu operations
# --------------------------------------------------------------------------
def display_transactions(transactions):
    print_table(transactions)


def print_table(transactions):
    if not transactions:
        print("No transactions to show.")
        return
    print(f"\n{'Date':<12}{'Description':<20}{'Category':<16}{'Type':<10}{'Amount':>10}")
    print("-" * 68)
    for t in transactions:
        print(f"{t['date']:<12}{t['description']:<20}{t['category']:<16}"
              f"{t['type']:<10}{t['amount']:>10.2f}")


def check_balance(transactions):
    income = total_by_type(transactions, "income")
    expenses = total_by_type(transactions, "expense")
    print(f"\nCurrent balance: {income - expenses:.2f} {CURRENCY}")


def show_expenses_by_category(transactions):
    totals = expenses_by_category(transactions)
    if not totals:
        print("No expenses found.")
        return
    print("\nExpenses by category:")
    for category, total in totals.items():
        print(f"  {category}: {total:.2f} {CURRENCY}")


def search_by_category(transactions):
    category = input("Enter a category: ").strip().lower()
    matches = [t for t in transactions if t["category"].lower() == category]
    if matches:
        print_table(matches)
    else:
        print(f"No transactions found for category '{category}'.")


def ask_date():
    while True:
        text = input("Date (YYYY-MM-DD): ").strip()
        try:
            datetime.strptime(text, "%Y-%m-%d")
            return text
        except ValueError:
            print("Invalid date. Use the format YYYY-MM-DD (e.g. 2026-10-20).")


def ask_text(prompt):
    while True:
        text = input(prompt).strip()
        if text and "," not in text:
            return text
        print("Please enter a non-empty value without commas.")


def ask_type():
    while True:
        text = input("Type (income/expense): ").strip().lower()
        if text in ("income", "expense"):
            return text
        print("Type must be 'income' or 'expense'.")


def ask_amount(prompt="Amount: "):
    while True:
        text = input(prompt).strip().replace(",", ".")
        try:
            amount = float(text)
            if amount > 0:
                return amount
            print("The amount must be greater than zero.")
        except ValueError:
            print("Invalid amount. Please enter a number (e.g. 45.50).")


def add_transaction(transactions):
    print("\n--- Add a new transaction ---")
    transaction = {
        "date": ask_date(),
        "description": ask_text("Description: "),
        "category": ask_text("Category: "),
        "type": ask_type(),
        "amount": ask_amount(),
    }
    save_transaction(transaction)
    transactions.append(transaction)
    print("Transaction saved.")

    if ENABLE_BUDGETS and transaction["type"] == "expense":
        check_budget_warning(transactions, transaction["category"])


def export_summary(transactions):
    income = total_by_type(transactions, "income")
    expenses = total_by_type(transactions, "expense")
    lines = [
        "FINANCIAL SUMMARY",
        f"Total Income: {income:.2f} {CURRENCY}",
        f"Total Expenses: {expenses:.2f} {CURRENCY}",
        f"Current Balance: {income - expenses:.2f} {CURRENCY}",
        "Expenses by Category:",
    ]
    for category, total in expenses_by_category(transactions).items():
        lines.append(f"  {category}: {total:.2f} {CURRENCY}")

    with open(SUMMARY_FILE, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")
    print(f"Summary exported to {SUMMARY_FILE}")


# --------------------------------------------------------------------------
# Optional extension: budgets
# --------------------------------------------------------------------------
def set_budget(transactions):
    category = ask_text("Category to set a budget for: ")
    budgets[category.lower()] = ask_amount("Maximum budget: ")
    print(f"Budget for '{category}' set to {budgets[category.lower()]:.2f} {CURRENCY}.")
    check_budget_warning(transactions, category)


def check_budget_warning(transactions, category):
    limit = budgets.get(category.lower())
    if limit is None:
        return
    spent = sum(t["amount"] for t in transactions
                if t["type"] == "expense" and t["category"].lower() == category.lower())
    if spent > limit:
        print(f"WARNING: '{category}' expenses ({spent:.2f} {CURRENCY}) "
              f"exceed the budget of {limit:.2f} {CURRENCY}!")


# --------------------------------------------------------------------------
# Main program
# --------------------------------------------------------------------------
def show_menu():
    print("\n=== FINANCIAL MANAGER ===")
    print("1. Display all transactions")
    print("2. Check current balance")
    print("3. Show expenses by category")
    print("4. Search transactions by category")
    print("5. Add a new transaction")
    print("6. Export financial summary")
    if ENABLE_BUDGETS:
        print("7. Set a category budget (optional)")
    print("0. Exit")


def main():
    transactions = load_transactions()
    actions = {
        "1": display_transactions,
        "2": check_balance,
        "3": show_expenses_by_category,
        "4": search_by_category,
        "5": add_transaction,
        "6": export_summary,
    }
    if ENABLE_BUDGETS:
        actions["7"] = set_budget

    while True:
        show_menu()
        choice = input("Select an option: ").strip()
        if choice == "0":
            print("Goodbye!")
            break
        elif choice in actions:
            actions[choice](transactions)
        else:
            print("Invalid option. Please choose a number from the menu.")


if __name__ == "__main__":
    main()
