# The four dates of a purchase (P418)

For the gate, the stores, quality, accounts and the administrator. Built, not released.

| Date | Where | What it is for |
|:--|:--|:--|
| Document date | Purchase Receipt "Document Date"; Purchase Invoice "Supplier Invoice Date" (`bill_date`) | quoted beside the vendor's number; GST and tax; vendor statements |
| **Arrival date** | Purchase Receipt "Arrival Date" (`posting_date`) | **the official day**: stock and books, and the due date counts from it |
| Acceptance | "Accepted On", "Accepted By" | measured |
| Entry | when the receipt was first saved, and by whom | measured |

ERPNext calls the day that counts in the books "Posting Date". On a Purchase Receipt our form calls it Arrival Date. The day somebody typed it is the entry.

## Setting it up

1. Purchase Date Settings: leave the three ticks on. Name roles under "Who may" when that is decided.
2. Warehouse: tick "No gate pass here" or "No weighbridge here" where there is none. It counts for everything below that warehouse too.
3. Item: tick ERPNext's "Inspection Required before Purchase" for what quality has to check.
4. Warehouse: make one with "Is Rejected Warehouse" for material that goes back.
5. Stock Settings: "Allow Negative Stock" off, or ERPNext lets material be issued that isn't there, waiting or not; keep both quality inspection actions on "Stop", "Allow to make quality inspection after purchase" off, and "Freeze stocks older than (days)" empty:
   a receipt is accepted on a later day than it arrived.
6. Payment Terms Template: "For purchases, count from" is the arrival date. Choose the document date only for terms agreed that way.
7. Buying Settings: "Bill for rejected quantity in Purchase Invoice" is on as ERPNext comes: a bill made from the receipt then proposes everything that arrived, and the rejected
   part comes off with the return. Switched off, it proposes the accepted part only.
8. Try one: save a receipt, look that the stock is unchanged, make the inspection, submit, make the bill, look at its due date.

## The workflow

1. **At the gate, the same day.** Make a Purchase Receipt from the order: arrival date, the vendor's paper (number and date), gate pass, full and empty weight.
   Several items and part loads go into one receipt; each later load gets its own. Save. Stage: **Waiting for inspection**. It is a draft, so it is no stock and
   nothing can be issued from it.
2. **After the check.** Quality makes the Quality Inspection on the receipt. Enter the accepted and the rejected quantity and the rejected warehouse, and submit.
   The accepted part is stock from now on, dated on the arrival. Stage: **Accepted**, **Partly accepted** or **Rejected**. Rejected material goes back with ERPNext's
   "Purchase Return".
3. **The bill.** Make the Purchase Invoice from the receipt. Supplier Invoice Date: what the vendor's bill says. The due date follows from the arrival.
   Agreed differently for this bill: tick **Due date agreed otherwise** and enter the date.
4. **Looking at it.** Report Purchase Dates: days from the arrival to the entry and to the acceptance.

| Situation | Shown |
|---|---|
| The receipt is submitted without having been saved first | Save it at the gate first. |
| No gate pass | Enter the gate pass. |
| Items by weight, no weight | Enter the weight. |
| Empty weight above full weight | The empty weight is more than the full weight. |
| Arrival after today | The arrival can't be in the future. |
| Arrival, gate pass, slip or weight changed after the first save | What was entered at the gate can't be changed. |
| A role corrects it without a reason | Enter the reason for the correction. |
| First save, and the arrival is longer ago than the days for a late paper allow (day closing, P417) | Arrival Date is more than 5 days ago. Ask the person who may correct it. |
| A role is named for it and the person lacks it | You can't enter arrivals. / You can't accept material. / You can't see the figures of each person. |
| A Purchase Invoice with "Update Stock" for goods | Enter the material at the gate first. |

What was left empty at the gate may be filled in later. A wrong entry is corrected by a role named for it, with a reason, also when the days for a late paper are
over. An arrival that is too old at the first save takes two saves: first with today's date, then with the true arrival and the reason.
Until a role is named for corrections, nobody can do that.
Who, when, the old and the new value and the reason stay on the receipt under "Corrections". A draft deleted and entered again is a new paper, and its
days count again.

## The rules

| Rule | Decided |
|---|---|
| The arrival is the official day; the due date counts from it unless agreed otherwise | owner, 30 December 2026 |
| Acceptance and entry count for nothing with the vendor; they are measured per receipt and per person | owner, 30 December 2026 |
| Two steps: entered at the gate, usable after the check, rejected kept apart | owner, 30 December 2026 |
| The days for a late paper count from the arrival to the **first** save. A slow check never makes a receipt too late | owner, 30 December 2026 |
| A bill made from the order names no receipt. It counts from the loads it covers: the oldest ones that no other bill has taken yet, by quantity. Nobody can tell from such a bill which load was meant; oldest first is how ERPNext itself counts them as billed. A load that was sent back still counts as one of them. So make the bill from the receipt, above all after a return | built this way |
| Several due dates typed by hand, without payment terms, stay as typed: each was agreed | built this way |
| One bill for several deliveries: the last arrival counts | **open**, built this way (`rules.counted_arrival`) |
| A bill without a receipt (a service, or before the goods): from the vendor's date, as before | **open** (`rules.without_receipt`) |
| Who may enter, accept, correct and see the figures of each person | **open**: a setting |

**A paper ends under the rule it was begun under.** On the day of the update:

- a draft receipt has no stage, asks for nothing new and is submitted as before; so is the corrected copy of an older one;
- a draft bill keeps its due date, and may still book goods into stock; so does the corrected copy of an older bill;
- submitted papers are not touched. A new bill for an older receipt counts from that receipt's date.

**Whether there are goods is asked at every save and at the submit:** a receipt begun with a service only comes under the rule when goods are added. The days for a late paper then count
to that save, not to the first one.

**Works as before:** returns, goods the vendor sends straight to the customer, services, receipts between our own companies, opening invoices and opening stock.
A fixed asset on a receipt comes through the gate like
other goods; a bill may still book one directly.

**Ways in that don't pass the gate:** a Stock Entry of the type Material Receipt, a Stock Reconciliation, and the Subcontracting Receipt. They stay, because found
stock, opening stock and work done outside need them. Who has those rights in ERPNext can use them.

**Month end.** Material still waiting isn't in the stock value. Accepted later, it is booked on its arrival. If that period is closed by then, ERPNext refuses the
submit; so finish the waiting receipts before closing a period, or open the period for it.

## In the code

`erpnext_drive_integrations/purchase_dates/`: `receipt.py` (`first_entry`, `keep`, `accept`), `bill.py` (`count`, `CountsFromArrival`), `service.py`, `rules.py`, `setup.py`.
Settings with their defaults: [the module's README](../../erpnext_drive_integrations/purchase_dates/README.md). What we change in ERPNext: ERPNEXT-6 in
[the register](../upstream-customizations.md). ERPNext's ageing report still shows the vendor's date when "Supplier Invoice Date" is chosen there.

Tests: `tests/test_purchase_dates.py`; on a real site `tools/new_site/purchase_dates.py`. AI-assisted by Claude Code.
