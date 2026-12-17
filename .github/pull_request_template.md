## Summary

<!-- What changes and why. No credentials, personal data, or links to sensitive artifacts. -->

## Checklist

- [ ] Rules from `docs/test-automation-strategy-prestashop.md` and `AGENTS.md` are followed (markers, layers, R-STATE, R-RETRY).
- [ ] New or changed scenarios have recorded prerequisites and baseline values (R-PRE).
- [ ] Test change has a maintenance record (R-EVID-02): a test fixed, moved, removed, or kept after analysis has a line in `data/maintenance-records.jsonl` added with `python -m scripts.record_maintenance`. Not applicable when no existing test is maintained.
- [ ] `pr_smoke` passed on this PR.
