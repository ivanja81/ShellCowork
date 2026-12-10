# Complexity and Cowork credit planning

This is a planning aid, not a quotation, invoice, spending control or Shell
policy. No Shell tariffs, entitlements or measured Shell usage are bundled. The
only numbers the package carries are Microsoft's published planning bands and
list price, with their edition and a check date; prompt instructions cannot
enforce a plan or cap consumption.

## Predict first, then refine

The goal of a credit request is a number the colleague can plan with, before
anything runs. Deliver that number from the best basis available, label the
basis, and show what would move it. Never answer "not estimated" when a
published band and a complexity tier exist; answer with the band and its
caveats instead.

| Basis | When | How it is shown |
|---|---|---|
| Measured pilot runs | Three or more comparable whole-run `/cost` totals exist, with `comparable` and `covers_all_credits` confirmed true | Minimum to maximum of the observations; the published band stays visible as reference. Fewer or unconfirmed observations are shown as reference only and the band stays the headline |
| Microsoft published band | No comparable measurements yet (the usual case upfront) | The band for the task's tier, with edition, check date and Microsoft's own disclaimer |
| None | Complexity signals missing and no measurements | Not predicted; the brief lists exactly which inputs are missing |

## Classify the task: four signals, highest tier wins

| Signal | Light | Medium | Heavy |
|---|---|---|---|
| Deliverables | 0-1 | 2-3 | 4+ |
| Consequential actions | 0-1 | 2-5 | 6+ |
| Distinct systems (mail, calendar, Teams, SharePoint or OneDrive, external) | 1 | 2-3 | 4+ |
| History covered | Thread or day | Week or project | Quarter or broad account |

Record the four values with the sanitised task description. The calculator
derives the tier and shows which signal triggered it. The thresholds are Shell
Impact MatchMaker's own planning heuristic, deliberately conservative:
Microsoft publishes the qualitative task descriptions, not these numbers.
Count systems, not documents: three files on one SharePoint site are one
system. The heuristic places Microsoft's light example (a weekly status update
from calendar and priorities) in the medium band because it covers a week;
that is a known conservative choice, open to the product owner. The tier is a
planning heuristic that selects a published band; it is not a tariff.

## Microsoft's published planning bands

Source: Microsoft Copilot Credits Guide, November 2026 edition, section
"Copilot Cowork tasks and task types" (document dated 29 October 2026, reached
through aka.ms/CopilotCredits/LicensingGuide). Checked 8 November 2026.

| Task type | Microsoft's description | Published estimate per task |
|---|---|---|
| Light | A handful of knowledge sources, light reasoning, usually one short deliverable | 100 to 300 credits |
| Medium | Many sources over varying timeframes, structured reasoning, two or more deliverables | 300 to 700 credits |
| Heavy | Deep analysis and broad source aggregation over long timeframes, many outputs | more than 700 credits |

Microsoft's wording: "These figures are rough planning estimates. Actual
credit consumption will vary based on workflows and usage patterns." The same
guide names four cost drivers: models, runtime, context and tools, and lists
the pay-as-you-go Copilot Credit meter at USD 0.01 per credit with a one-year
pre-purchase plan discounted from 5 percent at 300,000 credits to 20 percent
at 300 million credits.

The bands are constants in `scripts/credit_forecast.py`, so the brief cannot
mistype them. Before using them, **open the current guide edition and confirm
the edition month and the three bands**. Then set `bands.checked_on` to that
date. If nobody opened the guide in this session, set `bands.checked_on` to
the check date recorded above (2026-11-08), never to today: the brief prints
it as the attested check date and flags a check older than 90 days. If the
guide has changed, do not use the bundled bands: report the change, request a
plugin update, and fall back to a measured basis or an explicit "not
predicted".

Microsoft's interactive Copilot Credit Estimator (aka.ms/CustomerCoworkEstimator)
is a persona and intensity planner that assumes 22 working days per month. At
the check date it showed per-prompt bands of 100 to 300, 300 to 500 and 500 or
more credits, slightly tighter than the guide for medium and heavy prompts.
Use the guide for task forecasts and the estimator only for the separate
team-level persona reference described below.

## Credit workflow

1. **Frame without executing.** Capture a sanitised task summary, the model
   setting, the sources read, the outputs produced, every tool or action the
   run will use, and the retry and revision limits. A limit is an assumption,
   not a host-enforced cap. Ask for missing information without fetching
   tenant data.
2. **Classify.** Fill the four signals. State them in the brief's words so a
   colleague can dispute them.
3. **Choose the basis.** Default to the published band after checking the
   guide. Measured runs drive the forecast only when they are at least three
   comparable whole-run totals for this task with `comparable` and
   `covers_all_credits` confirmed true; otherwise the calculator keeps the
   band as the headline and shows the observations as reference.
4. **Volume.** Users and runs per user per month, with `confirmed: true` only
   when the owner confirmed them. Unconfirmed volume still produces a monthly
   figure, labelled as a planning assumption.
5. **Money.** A forecast before deployment states money. Use
   `price.use: "published_list"` for Microsoft's list price in USD, always
   labelled as list price, unless the colleague supplies a confirmed Shell
   rate with currency, source, date, purchase option and scope. Omit `price`
   only when the colleague asks for credits only. In an assessment or a
   handbook a `FORECAST` without a `price` key gets the list price; write
   `"price": null` there for credits only. Never assume an exchange rate or
   a discount.
6. **Run the calculator.** Execute `scripts/credit_forecast.py` with an
   available Python 3 runtime, one JSON object on standard input. It makes no
   network call, discovers nothing and runs nothing. Run it again with
   `--html` to render the **credit brief**. If the script cannot run or
   reports an error, show the error and withhold numbers; do not substitute
   model arithmetic. Save the brief only to a user-authorised location and
   read it back before saying it is saved.
7. **Report honestly.** The brief is the deliverable, a cost forecast before
   deployment: what to plan for each month and year, how firm it is, what a
   month could reach, each figure with its evidence, risks and blockers with
   a path forward, and next actions. Do not retype its numbers. Do not call the range a
   guaranteed maximum or an approval to run.
8. **Validate after an approved pilot.** Ask separately before any tenant
   call, spend or execution. Run the task in isolated comparable sessions,
   type `/cost` after each, record the totals as a measured basis or under
   `calibration`, and compare. Official billing records remain the source for
   reconciliation.

## Calculator input

The object below is **synthetic**. Replace every value with confirmed,
sanitised information for the real task; do not copy the numbers as defaults.
Omit `basis`, `planning`, `benchmark` or `calibration` when unavailable.

```json
{
  "version": "2",
  "as_of": "2026-11-08",
  "scenario": "Synthetic weekly project briefing",
  "task": {
    "summary": "Read synthetic milestone notes and issue summaries, then draft one project briefing and one list of owner questions for human review.",
    "model": "Auto (organisation default); exact model not disclosed",
    "sources": "Three synthetic documents of up to ten pages each and one synthetic Teams channel thread from the past week",
    "outputs": "One briefing document and one question list, both as drafts",
    "tools": ["Read SharePoint documents", "Read Teams channel", "Draft Word document"],
    "deliverables": 2,
    "consequential_actions": 0,
    "systems": 2,
    "history": "week_project",
    "max_retries": 1,
    "max_revisions": 1
  },
  "bands": {"source": "published", "checked_on": "2026-11-08"},
  "usage": {"users": 3, "runs_per_user_per_month": 4, "confirmed": true},
  "price": {"use": "published_list", "checked_on": "2026-11-08"}
}
```

`task.history` is `thread_day`, `week_project` or `quarter_broad`. `tools`
lists what the run reads, drafts or changes; every tool that sends, schedules,
moves, shares or changes something needs its own approval at run time.

**Measured basis.** Replace the published band with observed whole-run totals:

```json
{
  "basis": {
    "type": "measured",
    "unit": "credits_per_run",
    "source": "Synthetic comparable /cost session totals",
    "as_of": "2026-11-08",
    "scope": "whole_run",
    "comparable": true,
    "covers_all_credits": true,
    "includes_planning": false,
    "samples": [310, 420, 560]
  }
}
```

For official per-run evidence use `"type": "official"` with
`"range": [low, high]`. Keep `bands` in the input as well: the brief then shows
where the measurements sit against the published band.

**Planning or set-up.** Add separately evidenced credits either once (with a
`count` of occurrences in the first month) or per run:

```json
{
  "planning": {
    "type": "measured",
    "source": "Synthetic set-up sessions",
    "as_of": "2026-11-08",
    "frequency": "once",
    "count": 1,
    "samples": [120, 260]
  }
}
```

If a measured basis already includes planning, set `includes_planning` to
`true` and omit `planning`; the calculator rejects both together.

**Confirmed price** instead of the list price:

```json
{
  "price": {
    "rate": 0.009,
    "currency": "EUR",
    "source": "Synthetic contract rate, not a Shell tariff",
    "as_of": "2026-11-08",
    "purchase_option": "Synthetic pre-purchase plan",
    "scope": "Copilot Credits only; excludes licences and connectors"
  }
}
```

**Calibration** after an approved pilot. The forecast must predate the
observations, which must be independent of any samples used as the basis:

```json
{
  "calibration": {
    "source": "Synthetic independent /cost observations",
    "forecast_issued_on": "2026-11-01",
    "observed_as_of": "2026-11-08",
    "independent": true,
    "comparable": true,
    "forecast": [300, 700],
    "observed": [280, 410, 760]
  }
}
```

## Team-level persona reference, not a task forecast

Microsoft's Copilot Credit Estimator models whole teams: users per persona,
a light, medium and heavy intensity split, per-user **daily** credit bands and
22 working days per month. Its results are illustrative and not a quote.
If the user confirms an applicable persona reading, pass it as `benchmark`
with `unit: "credits_per_user_day"`, a dated `source`, `assumptions`,
`range: [low, high]`, `users` and `days_per_month`. The brief shows it in a
separate section. Never divide a daily band into a per-run rate or add it to
the task forecast.

## Monetary costs and scope

Credits per run and per month need no currency. Money needs either the
published list price (USD, labelled list price, discounts not applied) or a
confirmed rate with currency, source, date, purchase option and scope. The
calculator rejects a zero rate: a licence-covered or free stream is an
exclusion to name in `scope`, not a zero tariff. When the first-year volume
reaches 300,000 credits the brief says that the first pre-purchase tier is in
reach; it does not apply the discount.

Cowork requires a Microsoft Copilot licence, Cowork enabled, usage-based
billing enabled and the relevant model providers enabled in the tenant. These
are prerequisites and separate costs, not part of the credit figure. Only
aggregate non-overlapping scenarios in the same currency; flag shared runs
instead of double-counting them.

## Public sources checked 2026-11-08

- Microsoft Copilot Credits Guide, November 2026 edition: aka.ms/CopilotCredits/LicensingGuide
- Copilot Credit Estimator (persona planner): aka.ms/CustomerCoworkEstimator
- [Usage-based billing overview](https://learn.microsoft.com/en-us/copilot/plan/usage-based-billing-overview-copilot-credits)
- [Cowork `/cost`](https://learn.microsoft.com/en-us/copilot/implement/usage-based-billing-copilot-credits-cost): approximate cumulative session usage, not a billing record
- [Admin center versus Azure bill](https://learn.microsoft.com/en-us/copilot/implement/usage-based-billing-compare-dashboard-views): credits vary with models, context, runtime and tools

Public documentation is not evidence of Shell tenant access, approval or prices.
