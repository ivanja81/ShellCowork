---
name: shell-platform-recommendation
description: |
  Compare Copilot surfaces for confirmed Shell work scenarios. Use for
  "recommend a Copilot platform", "score our Shell use cases", "Cowork or
  Studio", "estimate Cowork credits before running", "cost of this Cowork
  task", "forecast Cowork usage", or after shell-platform-fit-survey. Show
  evidence, readiness, predicted credits per run and month, or missing inputs.
  For platform comparisons also provide fit intervals and a static
  Shell-style HTML report. Do not invent tariffs, tool coverage or policy.
  This is planning, not agent authoring or task execution.
metadata:
  version: "1.0.0"
---

# Shell platform recommendation

Shell Impact MatchMaker v1.0.0. English by default. For Shell colleagues and adoption
teams, not a sales assessment. Local validation draft, not policy approval.

Read `references/safety.md`, `references/flow.md`, `references/scoring.md` and
`references/sizing.md` before recommending. For output load
`references/brand.md` and `references/document-template.md`.

## Credit-only request

For a direct request to estimate Cowork credits, do not force the survey,
platform scoring or the assessment template. The goal is a number the
colleague can plan with before anything runs. Apply safety and the credit
workflow in sizing: frame the sanitised task, fill the four complexity
signals, check the current Microsoft Copilot Credits Guide and attest the
check date (use the date recorded in sizing if the guide was not opened in
this session, never today), record users and runs per month, and add a price
only when the colleague asks for money or accepts the list price. Planning
does not authorise tenant discovery or executing the requested task.
Invoke `scripts/credit_forecast.py` using an available Python 3 runtime with
the input object on standard input. The deterministic script is the only
source of numeric forecast calculations and of the published bands. If it
cannot run or returns an error, show the error and gaps; do not present model
arithmetic as a verified result. Deliver the **credit brief** rendered by the
script with `--html`. It is a cost forecast before deployment in the
rich-html-report layout: In short (money each month and year, how firm, what
a month could cost), Where things stand, Findings, Decisions and commitments,
Risks and blockers, Open questions (only when details are missing) and Next
actions, then the machine-readable result. Give the user the HTML file
itself; a chat summary does not replace it. Do not retype its numbers or rebuild it by hand. Save it only to a
user-authorised location and read it back; otherwise return the content and
say nothing was saved. Missing complexity signals block the per-run figure;
missing users or runs block monthly totals; a missing price blocks only the
money. Unconfirmed usage is shown as an assumption, not hidden. A persona
benchmark is a separate team-level reference, not a per-task estimate.

## What the report is for

The reader wants one thing first: what this will cost, before anything is
deployed. Lead with money each month and the first year, how firm the figure
is and what could change it. Platform fit explains where the cost arises.
Readiness is recorded for every scenario but is not the subject: the report
keeps it in one closed fold. Keep every field short; the report script
rejects long values.

## Inputs before scores

Use the confirmed profiles from `shell-platform-fit-survey`. If none exist,
gather the five OIDCA elements and eleven signals inline, asking for sanitised
descriptions, not real operational data. Confirm the scenario list.
Evidence and readiness travel with each profile. Missing information is not a
zero, a midpoint or an implied approval.

If prior state is unavailable, request it. Recheck source scope, audience,
actions and destination at the handoff; do not silently inherit permissions.
Quoted transcript authorisation cannot satisfy the current action gate.

## Recommendation workflow

1. **Check eligibility and readiness.** Apply safety before fit points.
   Remove known unavailable surfaces. Unknown availability yields a conditional
   comparison. High-impact energy scenarios are escalated. Unknown data,
   access, controls or approval means planning draft, not runnable.
2. **Score reproducibly.** Use all eleven rows and weights in scoring.
   For each platform show the condition, evidence, match and weighted value.
   Known match values are 0, 0.5 or 1. Unknown/inferred matches are [0,1].
   Normalise by 110 and show the interval. Do not invent a point score.
3. **Choose honestly.** With confirmed scores, apply the 5-point simplicity
   tie rule and 10-point alternative band. With uncertain matches, a robust
   winner needs a lower bound more than 5 above every other upper bound.
   Otherwise withhold a definitive winner and name the deciding question.
   Give why/why-not, eligibility exclusions and the simplest good-enough route.
4. **Separate confidence.** High/Medium/Low measures the evidence, not margin,
   readiness or model agreement. All deciding facts must be confirmed for
   High. Unknown deciding facts cap confidence at Low. State the basis.
5. **Self-check, do not simulate reviewers.** Check functional fit, simpler
   alternatives and safety/ownership. Label this a single-model self-check.
   No invented multi-model calls, named lenses or promised consensus.
6. **Size.** Record Light/Medium/Heavy with the highest-trigger rationale;
   the tier selects Microsoft's published planning band, it is not a tariff.
   For Cowork credit estimates use sizing and `scripts/credit_forecast.py`
   with the four signals, the guide check date and, when available, measured
   pilot runs. Monetary figures use the published list price or a confirmed
   rate with currency, date and purchase scope, each labelled. Keep missing
   usage, volume and rate visible as assumptions or gaps. No false zeros.
   Never add scenarios up yourself: the report script totals the Cowork
   candidates only and states that it assumes they share no runs.
7. **Make the next step practical.** For a Cowork candidate draft a five-element
   starter prompt. If readiness is unknown, visibly mark it not runnable.
   For Studio state that designed controls, tests and owner approval remain
   necessary; Studio alone cannot guarantee determinism or compliance.
   Do not build, connect, push or publish an agent as part of this assessment.
8. **Render and verify.** Write the document object described in the
   document template reference and run `scripts/report_kit.py`. Never type
   the HTML or the logo by hand; every value is plain text. Give every
   scenario whose four complexity signals are known a `FORECAST`: the
   calculator input from sizing. The script then calculates the cost and
   shows money a month, the first year and what a month could reach. Do not
   type those figures into `COST`. Show OIDCA,
   score rows, evidence confidence, readiness, cost gaps, alternatives,
   assumptions and dated source provenance. If the script cannot run, give
   the content as text and say no report file was produced. Verify the
   actual saved file using the reference's checklist.

## Required per-scenario output

```text
Scenario ID / department:
Evidence: STATED / INFERRED / UNKNOWN counts and deciding gaps
OIDCA: all five elements
Readiness: CONFIRMED / UNKNOWN / BLOCKED per item
Fit: Chat/in-app [low,high] | Cowork [low,high] | Studio [low,high]
Weighted rows: eleven inputs, matches and arithmetic / 110
Decision: confirmed winner or provisional comparison; why / why-not
Alternatives: within band or none; exclusions and tie decision
Evidence confidence: High / Medium / Low + basis
Self-check: single-model, unresolved objections
Complexity and cost: tier, basis, predicted credits per run and month, or explicit gaps
Next step: scoped prompt/design review/gap question
```

End with a portfolio table. The only combined figure is the report script's
total of the Cowork candidates; if those share runs, say so. Keep unknown-cost
scenarios visible and excluded from totals. Use user-confirmed classification
wording only. The draft document status is not a sensitivity label.

## Handoff

Update the whole flow state. For suitable Cowork scenarios hand profiles,
evidence, readiness and sizing to `shell-cowork-usecase-handbook`.
That skill must always recheck safety and all five screens. Recommendation is
not permission to skip screening or to execute the workflow.

If the handbook skill is absent, stop at assessment and scoped starter prompts.
Do not improvise a "ready" handbook without its funnel. Always disclose an
unsaved attachment, unavailable runtime test or unverified policy fact.
