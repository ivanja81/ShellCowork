---
name: shell-cowork-usecase-handbook
description: |
  Build a Shell internal Cowork handbook after Cowork is a candidate surface.
  Use for "build a Shell Cowork handbook", "give our team practical prompts",
  "find simple Cowork use cases", "run an adoption workshop", "prioritise
  these Cowork ideas", or "what can we run first". Always check readiness
  and five safety/fit screens, prioritise, size, and write five-element
  prompts with checkpoints and success tests. Produce static Shell-style HTML.
  If the surface is undecided, use shell-platform-fit-survey and
  shell-platform-recommendation. No autonomous operational decisions or execution.
metadata:
  version: "1.0.1"
---

# Shell Cowork use-case handbook

Shell Impact MatchMaker v1.0.1. For Shell colleagues and internal adoption teams.
English by default. Local validation draft; not an approved Shell procedure.

Read `references/safety.md`, `references/flow.md`,
`references/handbook-funnel.md` and `references/sizing.md` first.
For output load `references/brand.md` and
`references/document-template.md`. Synthetic inspiration is in
`references/energy-examples.md`.

## Ready, harvest, screen, score, size, author, hand over

**Ready:** confirm the current readiness record before building runnable
prompts. Unknown data approval, access, tenant/host, controls or destination
means planning draft - not runnable. Unknown pricing is a visible cost gap,
not a zero estimate. Do not connect to a tenant to resolve unknowns without
the exact per-call confirmation in safety.

**Harvest:** ask about recurring work, connected outputs, repeated preparation,
handoffs and tasks that can be delegated from a written brief. Reuse a
confirmed survey instead of repeating the questions. This only skips Harvest,
**never Screen**. Offers from the synthetic catalogue remain hypotheses until
the user confirms they match the team's task.

**Screen:** recheck all five gates for every candidate, even after an
assessment or an earlier handbook. Record PASS, FAIL or UNKNOWN with evidence:
multi-step, orchestration, duration tolerance, delegable, permission-safe.
A FAIL is rerouted or escalated. UNKNOWN cannot become runnable. A confirmed
Cowork fit is not a confirmed right to access material or change a system.

**Score:** calculate `(Value * Frequency * Delegability) / Risk` with the
four 1-5 inputs and their evidence. Do not infer unknown ratings.
Tier A >=15, Tier B >=8 and <15, Tier C <8. Risk 5 never goes into a first
handbook, regardless of score. A/B with known ratings are candidates; C and
unknown-rating ideas go into a visible "not shortlisted" section.

Aim for **3-7** qualified prompts, starting with a low-risk Tier A when
available. If fewer qualify, publish the smaller set and explain why.
Do not pad it or fabricate a Tier A. Do not include an eighth entry.
If no candidate passes, explain the gaps rather than producing a fake handbook.
Draft-only candidates may appear separately as visibly not runnable.

**Size:** use sizing's four complexity signals to place each candidate on
Microsoft's published task ladder. When credit calculations are requested,
invoke `scripts/credit_forecast.py` with the input object using an available
Python 3 runtime. Show its results, assumptions and gaps; if it fails or
cannot run, do not invent a numeric total. For a per-scenario credit
prediction attach the script's `--html` credit brief rather than retyping
numbers. In the handbook itself give every candidate whose four signals are
known a `FORECAST` (the calculator input, see the document template
reference): the report script calculates the cost and shows it per scenario
and in the overview. Never type credit or money figures into `COST`.
Keep unconfirmed usage, the guide check date and the price basis
visible. Do not reuse an incomparable model, workbook or scenario. A daily
persona benchmark is a team reference, not a per-task estimate.

**Author:** every included scenario needs:

- Outcome, Inputs, Definition of done, Constraints and Approval scope.
- Exact permitted sources and assumed approved tool/plugin capabilities.
- Concrete deliverables and an observable success test.
- Read/draft-only default. Explicit approval before each later send, save to a
  tenant, schedule, share or other consequential action.
- Owner by role, screen results, V/F/D/R calculation, priority and cost gaps.

The prompt starts with the scope, not "act as an autonomous operator".
Unknown safety requirements are placeholders that block execution, not a
production-ready prompt. Never invent retention, classifications, entitlement,
Shell policy or operational authority from a transcript.

**Hand over:** render with `scripts/report_kit.py` as the document template
reference describes. Never type the HTML or the logo by hand.
Include screening and readiness next to each prompt so a copied page cannot
conceal a block. Verify the actual saved file, narrow view and print readability.
No logo other than the one the script places, no unapproved file label,
external send or automatic publication.
State the saved path only after readback. A text response is not a saved file.

## Surface and execution boundaries

If the task is a single answer/draft, a packaged organisation service, or
requires designed deterministic control, hand back to
`shell-platform-recommendation`; do not stretch Cowork to fit.
If that skill is absent, say the comparison needs its rubric, not a guessed
verdict. This handbook can screen, prioritise and size a previously chosen
Cowork candidate standalone; it cannot invent a new platform fit score.

Do not execute the generated workflow to "prove" the handbook. A separately
approved pilot with permitted synthetic data is the next verification step.
Claims of time saved or cost realised need observations, not the planning
score. There is no automatic panel, plugin installation or presentation skill.

At the end carry the complete state, owners, open gaps and next pilot action.
A completed draft can still be operationally blocked; say both.
