# Phase 3 remediation evaluation freeze — before final run

This document freezes the implementation and acceptance definitions before
the `final` split is generated or scored. The earlier Phase 3 result on seeds
2203/2309/2411 is preserved as `evaluation_result_pre_remediation.json` and
is development diagnostic evidence. The 38-case trace derived from it is
`drift_diagnostics.json`. Neither is a fresh final test set.

## Split and workload

- Development seeds: 3101, 3203, 3307.
- Parameter tuning seeds: 4103, 4201, 4307.
- Untouched final seeds: 5101, 5209, 5303.
- Each split has three station assignments, three onset positions (2, 6, 10),
  three magnitudes (0.12, 0.25, 0.45), three reference cadences (every 1, 2 or
  4 sessions), and nine causes, giving 2,187 cases per method.
- Expired certificates and randomly missing reference sessions remain in all
  score denominators. No-reference runs use the same underlying cases with
  reference evidence withheld.

## Fixed method parameters

- Independent reference gate: at least 30 baseline and 8 current reference
  sessions with a valid certificate. Baseline center is median; scale is
  `max(1.4826*MAD, 0.04)`.
- Decision shift is `max(0.1, 2*sqrt(certificate_uncertainty² +
  baseline_scale²/current_n))`. A trend must span at least that amount and
  have slope/standard-error above 2.5, or be jointly supported by matched-peer
  trend and a reference EWMA/CUSUM alarm.
- Reference EWMA: lambda 0.2, L 3.0, finite-sample limits. Reference CUSUM:
  standardized target shift 1 sigma, allowance k 0.5, decision interval h 5.
- Matched-peer baseline requires 20 pairs and current comparison 8 pairs.
  Its trend and frozen-baseline shift can support instrument attribution, but
  peer evidence alone remains `insufficient_evidence`.
- Noise increase is screened after removing the fitted linear trend, at 2.5
  times frozen reference scale. This fixes the prior trend/variance confound.
- Product, operator and environmental outcomes remain deterministic screening
  hypotheses, subject to the reference gate and independent evidence rules.

## Acceptance definitions

The provisional project gates are retained:

1. No instrument attribution without valid independent reference evidence.
2. No product attribution from one unverified instrument alone.
3. Attributed false alerts among all clean cases <=5%; abstentions are shown
   separately, never removed from the denominator.
4. Instrument-drift recall >=80% among persistent, observable shifts. Before
   scoring, that subset is defined as magnitude >=0.25 (at least twice the
   configured combined uncertainty), onset <=6, reference cadence <=2,
   valid certificate, and at least eight current reference sessions. Report
   overall drift recall, including sparse and expired cases, separately.
5. Deterministic rerun has identical summary output for the same split and
   source hashes. Report censored detection delays, class metrics, and results
   by magnitude and reference cadence regardless of gate outcome.

These gates apply to the declared simplified synthetic case generator, not to
real manufacturing validation. A failed gate is reported without tuning on
the final seeds. Passing them does not by itself establish production
readiness or complete the architecture's end-to-end evaluation protocol.

## Frozen source hashes (SHA-256)

| Source | Hash |
| --- | --- |
| `services/analysis/improved.py` | `f5d370fc1224bc715b3c918b36d123e2a8e5f13bcd1a54b20fd734be1fccaf63` |
| `services/analysis/evaluate_remediation.py` | `9c8fda1f7712ec25f7a02abf708c2f01db27213b9b55ff7fd2f456c47092099d` |
| `services/analysis/baseline.py` | `424f22371358616704fb114c4aed3b5eb26b3c9ace8ab5030052ea2d6312fd31` |
| `services/simulator/simulator.py` | `1942723ce8191a8b7876fe8f6e49385712c3ec6d53c748dfa2e79f16caee2295` |

