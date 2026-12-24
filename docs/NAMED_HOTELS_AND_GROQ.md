# Named hotels and plain-language buying rationale

## Catalog
`datasets/hotel_catalog/v1/hotels.csv` contains 45 public property identities across the 15 selected destination markets, three per market. Each row records an ID, public name, locality, official listing or operator directory link, and source review date. Some city markets include metro-area localities (e.g. Pune/Hinjewadi and Chennai/Navalur); Goa is a state/destination market. The catalog is a curated demo shortlist, not a ranking or partnership directory. No room rates, occupancy, inventory, API access or contractual availability were obtained from the hotels. Source links allow the manager to independently verify identity.

The manifest validates the snapshot bytes. The API validates known markets, exactly 3 per market, unique names and IDs, and approved HTTPS source hosts. A missing or changed catalog fails closed. New plans store its hash; approval checks current evidence and recreates every offer. Old approved inventory and audit stay intact; unapproved pre-update drafts must be regenerated.

## Buying
- The engine evaluates all three property offers for each candidate city/date. Each is a **simulated** offer with stable deterministic costs and markups in INR.
- The property alternatives share the city passenger-based demand proxy. An exclusive choice group allows at most one hotel position per city/date in the new plan; an already-owned active city/date hotel prevents another. Flight route selection still works.
- For each covered month, the planner checks a representative date and up to one distinct published/fixed calendar event date per city. Local events are prioritized. Approximate or tentative dates do not generate exact service dates. A manager can select any focused event date in the review window. Fresh provider events are attached as context for near-date matches, not used to multiply demand.
- Prices and demand are generated from the existing simulated offer and scenario assumptions, adjusted by recorded simulated outcomes where applicable. MILP maximizes risk-adjusted contribution subject to integer lot size, capital, concentration, and portfolio CVaR limits. It may decline to buy when the objective is not positive, even on a festival date.
- The 2024–25 monthly domestic passenger traffic indices and tourism guidance are city/route proxies, not verified property occupancy, pricing or commercial demand. A high passenger index is not proof a specific named hotel will sell.

## Reasons
Every new proposed lot has four evidence sections: (1) travel month/season and passenger index versus its baseline; (2) calendar/fresh provider events, exact/estimated date status, overlapping/nearby/same-month relationship; (3) quantity, cost, mean simulated sold units, modeled net price range and expected net contribution; (4) stress-scenario loss, scope, feedback adjustment if present and independent commercial checks. Events do not assert a measured demand uplift. The interface provides source links.

The real named hotel catalog, calendar and prices are separate sources. No real TBO inventory or real flight/hotel availability has been integrated.

## Optional Groq
Put `GROQ_API_KEY` in a private local .env file (copy .env.example only if not present). Default model: llama-3.3-70b-versatile. The API uses Groq's HTTPS Chat Completions endpoint in JSON mode. Groq is a **constrained language editor**: it chooses simple sentence patterns and ordering of mandatory evidence sections. It does not generate prices, quantities, forecast facts, risk calculations, unsupported causal claims or executable purchases.
The prompt contains only anonymous row numbers, product types, season guidance categories and event relation categories. No budget, customer data, financial amounts, provider titles, or purchase history are sent. The API key is used only as the Groq authorization header; it is not stored in plan artifacts or sent to browsers or the event-worker. Invalid JSON, timeout, missing key, or rate limit all fall back to the verified local explanation. The initial plan already contains those explanations, so a provider outage does not stop buying. Groq results do not modify plan hashes, approval, inventory or the journal.

Documentation: https://console.groq.com/docs/text-chat and https://console.groq.com/docs/api-reference.

## Verification
`python -m unittest discover -s tests -q` with `PYTHONPATH=src` (PowerShell: `$env:PYTHONPATH="src"`), or `python -m pytest -q` after dev dependencies are installed. New unit tests check catalog integrity, same-city/date alternative constraint, sourced festival/season explanations, mock Groq success, rejection of malformed model output, fallback, and unchanged plan approval. Live Groq calls require your own key and have not been exercised with real credentials in this build.

Do not use real money based on this simulation. Real bookings, supplier contract quotations, historical hotel demand, and independent commercial validation are required.
