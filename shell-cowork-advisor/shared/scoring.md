# Evidence-led surface recommendation

Read safety first. A fit recommendation is not permission to run it.
All matches and weights are this prototype's heuristic, not a validated
statistical model or a Shell approval rule.

## Eligibility before points

If availability or approval is unknown, give a conditional design comparison,
not a runnable recommendation. Known unavailable surfaces are excluded.
High-impact energy activity is escalated, not legitimised by a winning score.
Reuse/governed publication favours Studio design review. Deterministic output
needs designed, tested controls and may need conventional software.
Single-turn answer/draft work normally favours Chat or a Copilot in-app feature.

## Reproducible matches

For each known signal award **1** when the table's condition fits, **0.5** for
a documented partial match, **0** for a confirmed mismatch. Explain each
partial match. For an UNKNOWN signal use **[0,1]**, never zero or a guessed
midpoint. An inferred signal also carries [0,1] until confirmed; the proposed
match may be discussed but is not scored as a fact.

| Signal | Weight | Chat/in-app full match | Cowork full match | Studio full match |
|---|---:|---|---|---|
| Steps/duration | 15 | One answer/draft | Multi-step plan | Defined repeatable process |
| Autonomy/actions | 15 | Answer/draft only | Ad-hoc actions with checkpoints | Governed actions/workflows |
| Cross-app work | 10 | One source/app | Multiple sources/apps | Designed connector integration |
| Frequency | 8 | One-off | Recurring personal/team | Recurring organisation standard |
| Reuse/audience | 15 | Personal | Personal/team | Shared department/org/external asset |
| Custom configuration | 12 | None | Skills/plugins | Bespoke knowledge/actions/dialogues |
| Determinism | 10 | Flexible human-reviewed answer | Guided human-reviewed work | Designed control requirement, subject to validation |
| Deliverable breadth | 5 | One artefact | Connected outputs | Defined service output |
| Run while away | 5 | Not needed | Useful/required | Designed background process |
| Data/governance | 10 | Confirmed permitted simple scope | Confirmed permitted scoped orchestration | Explicit governed service need, subject to approval |
| Maturity/reuse intent | 5 | Individual starting point | Delegable task, no packaged service | Confirmed build/operate ownership and reuse intent |

Weights total **110**. For each eligible surface:

`fit_low = 100 * sum(weight * lower_match) / 110`

`fit_high = 100 * sum(weight * upper_match) / 110`

Show the match/weight rows and round display only (one decimal). Do not use
rounded values for ranking. With all inputs confirmed these are point scores.
Unknown readiness is not a zero-point governance match.

## Decision and uncertainty

With all scores known, choose the highest. Within 5 points prefer the
documented simpler/lower-effort eligible surface for this task, stating the
trade-off. Label any other surface within 10 points of the chosen surface a
viable alternative; do not label a distant runner-up as an alternative.

With intervals, a definitive fit winner requires its lower bound to exceed
every other's upper bound by more than 5. Otherwise say **Provisional - deciding
evidence missing** and ask the question that would change the choice. Never
label a scenario runnable while readiness is unknown, even with a robust fit.

Evidence confidence is separate from scores:

- **High:** all deciding signals confirmed, no material contradictions or gaps.
- **Medium:** deciding signals confirmed but noncritical inferences remain.
- **Low:** a deciding signal is unknown/inferred or the evidence conflicts.

These are qualitative evidence bands, not probabilities. A large score margin,
agreement within one model, or a branded report cannot raise confidence.

Perform a **single-model self-check**: functional fit, simplest good-enough
surface, and safety/ownership. State dissent or limits. Do not invent reviewer
names or independent calls. If the user requests independent review, only
claim it when separate calls actually occurred and identify what was reviewed.
Do not make model availability claims from geography alone.
