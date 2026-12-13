# EnerSyntra

**The Intelligent Operating System for Renewable Energy**
ERP · EPC · AI · IoT · Predictive Maintenance
*An Iniksa Technologies Product*

## Status: Phase 0 proof of concept: posting engine

This repository starts with the core of EnerSyntra: the **automatic accounting
(posting) engine**. Every finance-affecting business event (goods receipt,
vendor bill, material issue, invoice, receipt) becomes a balanced, immutable
journal through versioned, approved rules. The same journals will later be
pushed to Tally or posted to EnerSyntra's own ledger.

### What the engine guarantees

| Control | How |
| --- | --- |
| Balanced journals only | Debits must equal credits; otherwise the event is refused |
| No silent suspense postings | Rule gaps, ambiguous rules, closed periods, missing amounts/dimensions and inactive accounts go to an exception queue with a reason code |
| Exactly-once posting | Each event carries an idempotency key; retries return the original journal; a reused key with different content is refused |
| Immutable history | Posted journals are never edited; corrections are reversals that mirror the original's accounts and amounts, even if rules changed since |
| Rule governance | Rules are versioned and effective-dated; the author cannot approve their own rule (maker-checker); drafts never affect live postings |
| Most-specific rule wins | Highest priority, then most selectors; a tie is an error, never a guess |
| Fixed-precision money | `Decimal` only, rounded half-up to paise; floats are refused |
| Traceability | Every journal records event key, source document, rule id and version, user and time |
| Dry runs | The simulator shows what an event or a draft rule would post, without writing anything |

## Quick start

Requires Python 3.12+.

```bash
pip install -e ".[dev]"
pytest                                                  # 39 tests incl. property-based ledger invariants
python -m enersyntra.posting.cli golden                 # blueprint scenario, checks control totals
python -m enersyntra.posting.cli simulate examples/sample_events.json
python -m enersyntra.posting.cli rules                  # the illustrative India EPC rule set
mypy src                                                # strict type check
```

The `golden` command replays the blueprint's section 12 scenario (customer
advance → PO → receipt → bill → payment → issue → accrual → cost recognition →
invoice → advance applied → receipt) and confirms: inventory ₹50,000 remaining;
GRNI, AR, AP and WIP zero; gross profit ₹1,00,000; net GST ₹18,000.

## Layout

```
src/enersyntra/posting/
  money.py        Decimal money, Indian number formatting
  models.py       events, rules, journals (immutable)
  chart.py        chart of accounts, fiscal period locks
  rules.py        RuleBook: versions, maker-checker, effective dating, resolution
  engine.py       PostingEngine: build, validate, post, reverse, exception queue
  ledger.py       append-only journal store, trial balance, dimension balances
  simulator.py    dry runs for events and draft rules
  cli.py          command line
  templates/india_epc.py   illustrative chart, rules and golden scenario
tests/            golden ledger, negative cases, Hypothesis invariants
docs/adr/         architecture decision records
examples/         sample events for the simulator
```

## Not in this proof of concept (next, per the build plan)

- PostgreSQL persistence (journal + event marker in one transaction, unique index on event key)
- FastAPI service and tenant model
- CGST/SGST/IGST split, place of supply, reverse charge (tax module)
- Tally voucher export and the on-premise Tally agent
- Inventory sub-ledger (cost layers, serials) that produces GRN/issue events

Account codes, rules and tax treatment are illustrative and must be confirmed by
a CA before customer use.
