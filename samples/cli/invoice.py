"""Invoices from a CSV of orders."""

import csv
import sys
from collections import defaultdict
from pathlib import Path

TAX = {"US": 0.07, "DE": 0.19, "GB": 0.20}
FREE_SHIPPING_FROM = 100.0
SHIPPING = 7.5


def load(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        row["qty"] = int(row["qty"])
        row["price"] = float(row["price"])
        if row["qty"] <= 0:
            raise ValueError(f"bad quantity for {row['item']}")
    return rows


def line_total(row):
    total = row["qty"] * row["price"]
    if row["qty"] >= 10:
        total *= 0.9
    elif row["qty"] >= 5:
        total *= 0.95
    return round(total, 2)


def invoice(rows, customer):
    mine = [r for r in rows if r["customer"] == customer]
    if not mine:
        raise KeyError(customer)
    subtotal = sum(line_total(r) for r in mine)
    shipping = 0.0 if subtotal >= FREE_SHIPPING_FROM else SHIPPING
    tax = subtotal * TAX.get(mine[0]["country"], 0.0)
    return {
        "customer": customer,
        "lines": len(mine),
        "subtotal": round(subtotal, 2),
        "shipping": shipping,
        "tax": round(tax, 2),
        "total": round(subtotal + shipping + tax, 2),
    }


def top(rows, count):
    spent = defaultdict(float)
    for row in rows:
        spent[row["customer"]] += line_total(row)
    ranked = sorted(spent.items(), key=lambda pair: (-pair[1], pair[0]))
    return ranked[:count]


def export(rows, path):
    customers = sorted({r["customer"] for r in rows})
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["customer", "total"])
        for name in customers:
            writer.writerow([name, f"{invoice(rows, name)['total']:.2f}"])


def main(argv):
    data = Path(__file__).with_name("orders.csv")
    command, *args = argv
    rows = load(data)
    if command == "invoice":
        try:
            result = invoice(rows, args[0])
        except KeyError:
            print(f"unknown customer: {args[0]}", file=sys.stderr)
            return 1
        for key, value in result.items():
            print(f"{key}: {value}")
    elif command == "top":
        count = int(args[0]) if args else 3
        for name, amount in top(rows, count):
            print(f"{name} {amount:.2f}")
    elif command == "export":
        export(rows, args[0])
    else:
        print(f"unknown command: {command}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
