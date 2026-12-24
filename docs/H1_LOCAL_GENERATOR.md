# H1 Local Generator Patch — complete dataset, smaller download

This is an alternative to the 23.8 MB H1 commercial-data patch. **The generator, validation, source assumptions, regression tests and planning documents are unchanged.** The large generated CSVs and individual-event sample are omitted from the ZIP, not reduced in size or scope.

Merge the ZIP contents into the existing ML-enabled clean project. Keep prior source datasets, environment, and Docker state. In PowerShell from the project folder:

```powershell
python -m pip install -e ".[dev]"
python -m pip install numpy==2.3.5
python scripts/commercial_history.py build
python scripts/commercial_history.py verify
python scripts/verify_h1_reference.py
```

The build uses the same seed, dates, source inputs, 79 products and seven checkpoints as the verified full H1 patch. Reference values are 572,355 checkpoints and 81,765 outcomes. The reference check compares all decompressed CSV contents, counts, totals and input hashes. Platform or library differences may cause a mismatch; investigate rather than silently accept as identical. If a partial extraction created datasets/commercial_history/v1, the build will refuse to replace it: back it up/rename that incomplete folder first, or if it is complete use verify directly.

Optional: generate the same one-service-date individual-event sample:
```powershell
python scripts/commercial_history.py events --start 2026-01-01 --end 2026-01-01 --out datasets/commercial_history/v1/events_sample.csv.gz
```

Full event export is also available; it is not needed for H2 training. All commercial activity is synthetic. No real supplier integration or purchase execution is enabled. No Docker rebuild needed for H1 alone.

The evidence files document the prior full-size verified run and 69-test suite, not a new run on your computer.
