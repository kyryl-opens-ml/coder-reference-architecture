## Summary
- Extended the balance spec with zero, negative, very large, `NaN`, and infinite inputs for every exported helper with numeric parameters. Tests document observed behavior, including invalid `Date` results, anchored-interval rejection, negative rolling intervals, and positive-infinity passthrough. No production bug was exposed, so `balance.ts` remains unchanged.
- Files touched: `packages/data-provider/src/balance.spec.ts`
- Proof coverage: new and existing cases in `balance.spec.ts` cover rolling and anchored refill paths, allotments, and refill eligibility. The Jest proof was not run locally because this session provides file tools only.
