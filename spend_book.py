#!/usr/bin/env python3
"""spend-book: offline monthly money-out tracker for one person.

Import a personal bank/UPI statement as a simple CSV, teach the book your
own keyword rules (swiggy -> Food, uber -> Travel), and get a monthly answer
to "where did my money go": totals per category, top payees, and the lines
still waiting for a label.

Zero dependencies. Python 3.9+. Single file. Data lives in one JSON store
written with atomic replace (temp file + os.replace).
"""

import argparse
import csv
import json
import os
import re
import sys
import tempfile

STORE_VERSION = 1

RE_MONTH = re.compile(r"^\d{4}-\d{2}$")
RE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class StoreError(Exception):
    pass


def parse_amount_paise(text):
    """Parse a rupee amount string into integer paise. Accepts '499',
    '499.5', '499.55', '1,234.56'. Raises ValueError otherwise."""
    t = text.strip().replace(",", "")
    if not RE_AMOUNT.match(t):
        raise ValueError("bad amount: %r" % text)
    if "." in t:
        rupees, paise = t.split(".", 1)
        paise = (paise + "00")[:2]
    else:
        rupees, paise = t, "00"
    return int(rupees) * 100 + int(paise)


RE_AMOUNT = re.compile(r"^\d+(\.\d{1,2})?$")


def fmt_paise(p):
    sign = "-" if p < 0 else ""
    p = abs(p)
    return "%s%d.%02d" % (sign, p // 100, p % 100)


def empty_store():
    return {"version": STORE_VERSION, "rules": {}, "transactions": []}


def load_store(path):
    if not os.path.exists(path):
        raise StoreError(
            "no spend-book store at %s (run: spend_book.py init --store %s)"
            % (path, path))
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise StoreError("cannot read store %s: %s" % (path, exc))
    if data.get("version") != STORE_VERSION:
        raise StoreError("unsupported store version in %s" % path)
    return data


def save_store(path, data):
    directory = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(prefix=".spend-book-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def next_id(transactions):
    ids = [t["id"] for t in transactions]
    return (max(ids) + 1) if ids else 1


def normalize(text):
    return re.sub(r"\s+", " ", text.strip().lower())


def apply_rules(description, rules):
    """Return the category whose keyword appears in the description.

    Longest keyword wins so a specific rule (swiggy instamart) beats a
    general one (swiggy). Ties keep the category that sorts first, which
    keeps output deterministic."""
    hay = normalize(description)
    best = None
    for category in sorted(rules):
        for keyword in rules[category]:
            kw = normalize(keyword)
            if kw and kw in hay:
                if best is None or len(kw) > len(best[0]):
                    best = (kw, category)
    return best[1] if best else None


def month_rows(transactions, month):
    return [t for t in transactions if t["date"].startswith(month + "-")]


def payee_key(description):
    """Rough payee key: first two words of the normalized description."""
    words = normalize(description).split(" ")
    return " ".join(words[:2]) if words else ""


def cmd_init(args):
    if os.path.exists(args.store):
        print("store already exists: %s" % args.store)
        return 1
    save_store(args.store, empty_store())
    print("created spend-book store: %s" % args.store)
    return 0


def cmd_import(args):
    data = load_store(args.store)
    seen = {(t["date"], normalize(t["description"]), t["amount_paise"])
            for t in data["transactions"]}
    added = skipped = 0
    nid = next_id(data["transactions"])
    with open(args.csv, "r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        cols = [c.strip().lower() for c in (reader.fieldnames or [])]
        need = {"date", "description", "amount"}
        if not need.issubset(set(cols)):
            print("error: CSV must have columns: date, description, amount "
                  "(amount = money out, positive)", file=sys.stderr)
            return 2
        for row in reader:
            row = {k.strip().lower(): (v or "") for k, v in row.items()}
            date = row["date"].strip()
            desc = row["description"].strip()
            try:
                paise = parse_amount_paise(row["amount"])
            except ValueError:
                skipped += 1
                continue
            if not RE_DATE.match(date) or not desc or paise <= 0:
                skipped += 1
                continue
            key = (date, normalize(desc), paise)
            if key in seen:
                skipped += 1
                continue
            seen.add(key)
            cat = apply_rules(desc, data["rules"])
            data["transactions"].append({
                "id": nid,
                "date": date,
                "description": desc,
                "amount_paise": paise,
                "category": cat,
            })
            nid += 1
            added += 1
    save_store(args.store, data)
    print("imported %d transaction(s), skipped %d (duplicates or bad rows)"
          % (added, skipped))
    return 0


def cmd_rule_add(args):
    data = load_store(args.store)
    rules = data["rules"].setdefault(args.category, [])
    added = 0
    for kw in args.keyword:
        if normalize(kw) not in [normalize(k) for k in rules]:
            rules.append(kw)
            added += 1
    save_store(args.store, data)
    print("rule: %d keyword(s) under %s (now %d)"
          % (added, args.category, len(rules)))
    return 0


def cmd_rules(args):
    data = load_store(args.store)
    if not data["rules"]:
        print("no rules yet")
        return 0
    for category in sorted(data["rules"]):
        print("%s: %s" % (category, ", ".join(data["rules"][category])))
    return 0


def cmd_categorize(args):
    data = load_store(args.store)
    changed = 0
    for t in data["transactions"]:
        if t["category"] is None:
            cat = apply_rules(t["description"], data["rules"])
            if cat is not None:
                t["category"] = cat
                changed += 1
    save_store(args.store, data)
    print("categorized %d transaction(s)" % changed)
    return 0


def cmd_label(args):
    data = load_store(args.store)
    for t in data["transactions"]:
        if t["id"] == args.id:
            t["category"] = args.category
            save_store(args.store, data)
            print("labeled #%d as %s" % (args.id, args.category))
            return 0
    print("error: no transaction with id %d" % args.id, file=sys.stderr)
    return 2


def cmd_month(args):
    data = load_store(args.store)
    rows = month_rows(data["transactions"], args.month)
    if not rows:
        print("no transactions in %s" % args.month)
        return 0
    total = sum(t["amount_paise"] for t in rows)
    by_cat = {}
    for t in rows:
        key = t["category"] or "(uncategorized)"
        agg = by_cat.setdefault(key, [0, 0])
        agg[0] += t["amount_paise"]
        agg[1] += 1
    print("spend-book: %s" % args.month)
    print("total out: Rs %s across %d transaction(s)"
          % (fmt_paise(total), len(rows)))
    print("")
    print("%-18s %12s %6s %5s" % ("category", "amount", "share", "count"))
    for cat in sorted(by_cat, key=lambda c: -by_cat[c][0]):
        amt, count = by_cat[cat]
        share = (amt * 100.0 / total) if total else 0.0
        print("%-18s %12s %5.1f%% %5d"
              % (cat, fmt_paise(amt), share, count))
    return 0


def cmd_top(args):
    data = load_store(args.store)
    rows = month_rows(data["transactions"], args.month)
    if not rows:
        print("no transactions in %s" % args.month)
        return 0
    by_payee = {}
    for t in rows:
        key = payee_key(t["description"])
        agg = by_payee.setdefault(key, [0, 0])
        agg[0] += t["amount_paise"]
        agg[1] += 1
    ranked = sorted(by_payee.items(), key=lambda kv: (-kv[1][0], kv[0]))
    print("top payees in %s:" % args.month)
    for name, (amt, count) in ranked[:args.n]:
        print("%-24s %10s  (%d txn)" % (name, fmt_paise(amt), count))
    return 0


def cmd_uncategorized(args):
    data = load_store(args.store)
    rows = [t for t in data["transactions"] if t["category"] is None]
    if args.month:
        rows = [t for t in rows if t["date"].startswith(args.month + "-")]
    if not rows:
        print("nothing uncategorized")
        return 0
    print("%d transaction(s) need a label:" % len(rows))
    for t in sorted(rows, key=lambda t: (t["date"], t["id"])):
        print("#%-4d %s %10s  %s"
              % (t["id"], t["date"], fmt_paise(t["amount_paise"]),
                 t["description"]))
    return 0


def cmd_months(args):
    data = load_store(args.store)
    months = sorted({t["date"][:7] for t in data["transactions"]})
    if not months:
        print("no transactions yet")
        return 0
    for m in months:
        n = len(month_rows(data["transactions"], m))
        print("%s (%d transaction(s))" % (m, n))
    return 0


def valid_month(text):
    if not RE_MONTH.match(text):
        raise argparse.ArgumentTypeError(
            "month must be YYYY-MM (got %r)" % text)
    return text


def build_parser():
    p = argparse.ArgumentParser(
        prog="spend_book.py",
        description="Offline monthly money-out tracker: import a bank/UPI "
                    "statement CSV, apply your own category rules, see where "
                    "the month went.")
    p.add_argument("--store", default="spend-book.json",
                   help="path to the JSON store (default: spend-book.json)")
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("init", help="create a new empty store")
    sp.set_defaults(func=cmd_init)

    sp = sub.add_parser("import", help="import a statement CSV "
                        "(columns: date, description, amount)")
    sp.add_argument("csv", help="path to the CSV file")
    sp.set_defaults(func=cmd_import)

    sp = sub.add_parser("rule", help="manage category keyword rules")
    rsub = sp.add_subparsers(dest="rule_command", required=True)
    ra = rsub.add_parser("add", help="add keywords under a category")
    ra.add_argument("category")
    ra.add_argument("keyword", nargs="+")
    ra.set_defaults(func=cmd_rule_add)

    sp = sub.add_parser("rules", help="list all rules")
    sp.set_defaults(func=cmd_rules)

    sp = sub.add_parser("categorize",
                        help="apply rules to still-uncategorized lines")
    sp.set_defaults(func=cmd_categorize)

    sp = sub.add_parser("label", help="set the category of one transaction")
    sp.add_argument("id", type=int)
    sp.add_argument("category")
    sp.set_defaults(func=cmd_label)

    sp = sub.add_parser("month", help="monthly summary (YYYY-MM)")
    sp.add_argument("month", type=valid_month)
    sp.set_defaults(func=cmd_month)

    sp = sub.add_parser("top", help="top payees of a month (YYYY-MM)")
    sp.add_argument("month", type=valid_month)
    sp.add_argument("--n", type=int, default=5)
    sp.set_defaults(func=cmd_top)

    sp = sub.add_parser("uncategorized",
                        help="list transactions still needing a label")
    sp.add_argument("--month", type=valid_month, default=None)
    sp.set_defaults(func=cmd_uncategorized)

    sp = sub.add_parser("months", help="list months present in the store")
    sp.set_defaults(func=cmd_months)

    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except StoreError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
