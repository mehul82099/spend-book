# spend-book

Offline monthly money-out tracker for one person. Import a personal bank or
UPI statement as a simple CSV, teach the book your own keyword rules
(`swiggy` -> Food, `uber` -> Travel), and get a monthly answer to "where did
my money go": totals per category, top payees, and the lines still waiting
for a label. No app account, no SMS reading, no bank login.

Zero dependencies. Python 3.9+. Single file. Data lives in one JSON store
written with atomic replace.

## The itch

Razorpay's [Fix My Itch](https://razorpay.com/m/fix-my-itch/) initiative
lists (FinTech category, itch score 90.5, verified on the live page on
2026-12-04):

> Why do people struggle to track where their money goes each month?

That list is AI-curated from crowdsourced problems; inclusion is not proof
of market demand. This repo is one small take on one entry.

## What exists already

A dated look at the landscape (2026-12-04): personal expense tracking is a
heavily covered category in India. A web search that day surfaced
BudgetAnalyzer, SpendLens, Trove, Auritrack, Self Streak, SettleBook,
MoneyMinder, Spendkar, RupinX and BankBuddy, alongside long-standing apps
like Axio (formerly Walnut), Money Manager and ET Money, plus the
auto-categorisation built into most bank apps. This repo makes no uniqueness
claim. It differs only in scope: free, fully offline, one file, categories
come from rules you write yourself, and nothing reads your SMS, email or
bank account.

## Install

Python 3.9 or newer. No dependencies, nothing to install:

```
curl -O https://raw.githubusercontent.com/mehul82099/spend-book/main/spend_book.py
python3 spend_book.py --help
```

## What it expects

One CSV per import with exactly three columns: `date` (YYYY-MM-DD),
`description`, `amount` (money out, positive; `1,299.00` is fine). Export
your statement from your bank/UPI app and keep only money-out rows before
importing. Duplicates (same date, description and amount) are skipped on
re-import.

## A run

Given `november.csv`:

```
date,description,amount
2026-11-01,UPI-SWIGGY-ORDER-8821,499.00
2026-11-02,UBER RIDES TRIP,232.50
2026-11-03,SWIGGY INSTAMART,611.00
2026-11-05,AMAZON PAY PURCHASE,"1,299.00"
2026-11-06,UBER RIDES TRIP,248.00
2026-11-08,LOCAL KIRANA STORE,850.00
2026-11-12,NETFLIX SUBSCRIPTION,649.00
2026-11-15,ZOMATO ORDER 99120,380.00
```

```
$ python3 spend_book.py init
created spend-book store: spend-book.json
$ python3 spend_book.py rule add Food swiggy zomato
rule: 2 keyword(s) under Food (now 2)
$ python3 spend_book.py rule add Groceries "swiggy instamart" kirana
rule: 2 keyword(s) under Groceries (now 2)
$ python3 spend_book.py rule add Travel uber ola
rule: 2 keyword(s) under Travel (now 2)
$ python3 spend_book.py import november.csv
imported 8 transaction(s), skipped 0 (duplicates or bad rows)
$ python3 spend_book.py month 2026-11
spend-book: 2026-11
total out: Rs 4768.50 across 8 transaction(s)

category                 amount  share count
(uncategorized)         1948.00  40.9%     2
Groceries               1461.00  30.6%     2
Food                     879.00  18.4%     2
Travel                   480.50  10.1%     2
$ python3 spend_book.py top 2026-11
top payees in 2026-11:
amazon pay                  1299.00  (1 txn)
local kirana                 850.00  (1 txn)
netflix subscription         649.00  (1 txn)
swiggy instamart             611.00  (1 txn)
upi-swiggy-order-8821        499.00  (1 txn)
$ python3 spend_book.py uncategorized --month 2026-11
2 transaction(s) need a label:
#4    2026-11-05    1299.00  AMAZON PAY PURCHASE
#7    2026-11-12     649.00  NETFLIX SUBSCRIPTION
$ python3 spend_book.py label 4 Shopping
labeled #4 as Shopping
$ python3 spend_book.py label 7 Subscriptions
labeled #7 as Subscriptions
$ python3 spend_book.py month 2026-11
spend-book: 2026-11
total out: Rs 4768.50 across 8 transaction(s)

category                 amount  share count
Groceries               1461.00  30.6%     2
Shopping                1299.00  27.2%     1
Food                     879.00  18.4%     2
Subscriptions            649.00  13.6%     1
Travel                   480.50  10.1%     2
```

When two rules match one line, the longest keyword wins, so
`swiggy instamart` beats `swiggy`. Rules added later apply to lines still
uncategorized via `python3 spend_book.py categorize`. All months are given
explicitly (`2026-11`); the tool never guesses "this month".

## Commands

- `init` - create the store (refuses to overwrite an existing one)
- `import FILE.csv` - add statement rows, auto-categorising with current rules
- `rule add CATEGORY KEYWORD...` / `rules` - teach and list category rules
- `categorize` - re-apply rules to lines still uncategorized
- `label ID CATEGORY` - set one transaction's category by hand
- `month YYYY-MM` - totals per category with share of spend
- `top YYYY-MM [--n 5]` - biggest payees of the month
- `uncategorized [--month YYYY-MM]` - lines still needing a label
- `months` - which months the store holds

## Limits

- Personal money-out tracking only. It does not handle income, budgets,
  investments, or multi-account netting; it totals what went out.
- You adapt your bank's statement export to the three-column CSV yourself.
- Descriptions come from your statement verbatim; the payee grouping in
  `top` is a rough first-two-words key, not merchant identification.
- Durability is limited to the tested atomic-replace write of the JSON
  store; keep your own backups.
- Amounts are stored as integer paise; totals are exact, shares are rounded
  for display.

## Tests

```
python3 -m unittest -v
```

Runs on ubuntu-24.04 and windows-latest against Python 3.9 and 3.13 in CI.

## License

MIT, see [LICENSE](LICENSE).
