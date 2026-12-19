# ADR 0004: Incremental contribution and chronological capital reservation
Status: accepted in Phase 2 for the synthetic test harness.

Do not count the existing marketplace commission twice when comparing pre-buy to no pre-buy.
Subtract foregone commission on pre-bought sales and separate gross standalone contribution from
incremental impact. Use fixed, transparent settlement proxies because the synthetic checkpoint
quotes are not transaction ledger prices. Reserve acquisition plus financing across concurrent
positions and settle before same-day decisions; prevent daily budget resets. Keep hindsight
greedy reference separate from decision records. Report limitations explicitly and replace
proxies with real business contracts and ledger data before pilot. Stop loss remains unenforced
until risk/optimizer phases; measured baseline losses remain visible instead of being clipped.
