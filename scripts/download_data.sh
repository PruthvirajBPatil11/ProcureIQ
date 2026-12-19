#!/usr/bin/env bash
set -euo pipefail
cat <<'EOF'
No automatic external download: review source licenses first.
Hotel Booking Demand: https://doi.org/10.1016/j.dib.2018.11.126
EaseMyTrip Flight Price Prediction: https://www.kaggle.com/datasets/shubhambathwal/flight-price-prediction
Place approved local CSVs in data/raw (git-ignored).
Run: procure-iq calibrate --hotel data/raw/hotel_bookings.csv --flight data/raw/Clean_Dataset.csv --license-reviewed --out data/interim/calibration.json
EOF
