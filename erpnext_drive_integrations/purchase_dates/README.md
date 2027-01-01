# The four dates of a purchase (`purchase-dates`, P418)

Goods are entered at the gate on the day they arrive and accepted after the check. The vendor's bill is due counted from the arrival.

## Purpose

Four dates, each with one job: the document date (on the vendor's paper, for tax), the arrival (the official day), the acceptance and the entry (both only
measured). How it works, the rules and the set-up: [the guide](../../docs/guides/purchase-dates.md).

## Contents

- `rules.py`: settings, texts and sums, without Frappe; `service.py`: what the settings say, and what counts as goods.
- `receipt.py`: the two steps of the Purchase Receipt; `bill.py`: the due date of the Purchase Invoice.
- `setup.py`: our fields on ERPNext's forms; `hooks.py`; the page `Purchase Date Settings`; the report `Purchase Dates`.

## Requirements

Frappe and ERPNext. Nothing else of ours except the shell of the app.

## Reuse

Copy the folder, name it in the list of features and run a migrate. India Compliance is not needed.

## Configuration

| Setting (Purchase Date Settings) | Default | Range | Who |
|---|---|---|---|
| `two_steps`: entered at the gate, accepted after the check | on | on, off | administrator |
| `gate_pass`: ask for the gate pass | on | on, off; off for one place: the tick "No gate pass here" on its warehouse | administrator |
| `weight`: ask for the weight, only for items bought or kept by weight | on | on, off; off for one place: "No weighbridge here" | administrator |
| `rights`: which roles may enter at the gate, accept, correct the gate entry, see the figures of each person | nobody named | roles | administrator |

Nobody named: for the first two ERPNext's own rights decide; the last two are closed. `cloud_features.purchase_dates: false` leaves the module out.

## Tests

`python -m unittest tests.test_purchase_dates`, and on a real site `tools/new_site/purchase_dates.py`.

## Licenses

AGPL-3.0-or-later. ERPNext is GPL-3.0; nothing of it is copied. Written with AI assistance (Claude Code).
