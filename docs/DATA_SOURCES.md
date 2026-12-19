# Data sources and provenance

## Source register
| Source | Motive | Verification and restrictions |
|---|---|---|
| António, de Almeida, Nunes (2019), Hotel booking demand datasets, DOI 10.1016/j.dib.2018.11.126 | Lead-time histogram and cancellation benchmark; inspect ADR separately | Primary research description verified. 40,060 resort plus 79,330 city bookings in Portugal, arrival dates 2015–2017. Article is open access; review dataset-specific terms and exact version before acquiring/reusing CSVs. Not Indian travel demand. |
| EaseMyTrip Flight Price Prediction, Kaggle, shubhambathwal/flight-price-prediction | Fare vs days-left shape; compare matched airline/route/departure economy quotes | Listing identified; raw file and redistribution terms were not verified. Source description refers to Indian fares collected in a brief 2022 window, roughly 300k quotes. Not booking counts, not seasonality, not TBO pricing. |
| Synthetic world | Controlled bookings, cancellations, search signals, capacity censoring, price shocks and repeatable stress tests | Generated locally from explicitly hypothetical YAML; not calibrated by actual datasets unless supplied separately. |
| Calendar/weather/FX/search-interest | Future source adapters to improve India-specific features | Not integrated. Verify coverage, terms, and publication timestamps first. |

Primary links:
- https://doi.org/10.1016/j.dib.2018.11.126
- https://pubmed.ncbi.nlm.nih.gov/30581903/
- https://www.kaggle.com/datasets/shubhambathwal/flight-price-prediction

**No public benchmark bytes were retrieved in Phase 1.** No real data is bundled. Open-source
adapter code accepts user-provided, license-reviewed CSVs; the sample unit tests use tiny authored
fixtures, not copies of observed source records.

## Mapping rules
Hotel CSV: LeadTime, ArrivalDateYear/Month/DayOfMonth, IsCanceled, ADR, DistributionChannel
(case/separator variations normalized). Cancellation label is an outcome; no cancellation
timestamp is fabricated. ADR stays in EUR, and negative/zero ADR is not silently clipped to a
valid price. ADR is not used as a simulator price level.

Flight CSV: airline, source_city, destination_city, class, departure_time, days_left, price.
Quotes remain INR; no booking quantity, exact departure timestamp or service date is invented.

The optional calibration stores file SHA-256, row counts, lead-bucket weights and overall hotel
cancellation rate (diagnostic), plus median near/far fare ratios for matched economy
airline/route/departure groups. The simulation uses hotel lead weights and an approximate bounded
flight lead-gain setting. That is **shape adaptation**, not an empirical forecasting model.
Absolute price levels, capacity, event and cancellation hazard assumptions stay explicitly synthetic.
Calibration requires user attestation of license review; attestation does not prove legality.
No source files or raw customer details are committed.
