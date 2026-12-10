# Forecast Copilot Credits with Power Platform Admin in Cowork

Use **Power Platform Admin** and the **Copilot Credits Cost Estimator** together in one Cowork conversation to turn Power Platform admin center (PPAC) usage data into a cost and usage forecast.

## 1. What each skill does

**Power Platform Admin in Cowork** is a Microsoft plugin, currently in preview. It lets administrators ask plain-language questions about Power Platform environments, apps, flows, agents, ownership, usage, capacity, and licensing. Instead of manually collecting information across PPAC pages, ask Cowork to gather the available data and explain it.

The plugin provides **read-only insights and guidance**; it does not independently change administrative settings. Availability depends on your permissions and the data exposed by the plugin. Answers are AI-generated, so validate important findings against PPAC.

The **Copilot Credits Cost Estimator** uses that evidence, together with your planning assumptions, to estimate future credit consumption and its monetary value.

| Component | Role in the forecast |
|---|---|
| Power Platform Admin | Supplies available agent usage, tenant entitlement, consumption, and environment allocation data. |
| Copilot Credits Cost Estimator | Calculates low/high forecasts, growth scenarios, sensitivity, and an illustrative capacity-adjusted cost. |
| You | Confirm the agent, environment, assumptions, applicable price, and whether capacity is shared with other workloads. |

For an introduction, see [Agentic governance with Power Platform Admin in Cowork](https://learn.microsoft.com/en-us/power-platform/guidance/adoption/agentic-governance).

## 2. Before you start

- Have access to **Microsoft Copilot Cowork** and both the Power Platform Admin plugin and the Copilot Credits Cost Estimator skill.
- Ask your Microsoft 365 administrator to install **Power Platform Admin (preview)** for you if it is not available.
- Your connected account needs one of these data-access roles: **Power Platform Administrator**, **Dynamics 365 Administrator**, or **Global Administrator**. Plugin installation alone does not grant data access.
- In Cowork, open **Customize**, find **Power Platform Admin (preview)** under **Installed**, and select **Connect**. Complete the **Power Platform for Admins V2** OAuth connection with the intended work account and organization.
- Make both capabilities available in the same Cowork conversation. In the shared example, both appeared in the workspace's **Plugins** area.
- Know the agent name, environment, forecast period, and your contract price per credit, if available.

Follow the current [installation, prerequisites, and connection instructions](https://learn.microsoft.com/en-us/power-platform/admin/power-platform-admin-cowork) because preview screens and requirements can change.

> Do not paste passwords, access tokens, or client secrets into the conversation. Power Platform Admin questions also consume Copilot Credits; monitor the Cowork analysis workload separately from the agent being forecast.

## 3. Ask for a forecast

### Step 1: Identify the agent and collect evidence

Start with a focused request:

```text
Use Power Platform Admin to find the published "Camping Demo Orchestrator"
agent in the Development environment.

Show the reporting dates and available daily/monthly Copilot Credits usage,
session counts, tenant entitlement, consumption, remaining capacity,
environment allocations, and pay-as-you-go consumption.

Confirm the agent and environment. Flag missing data, partial days, and
differences between reports. Do not change any administrative settings.
```

Review any **Ask Advisor** approval card before approving the request. If Cowork finds several similar agents, confirm the correct one before continuing.

### Step 2: Turn the evidence into a forecast

In the same conversation, ask:

```text
Use the Copilot Credits Cost Estimator with the PPAC evidence above to
forecast the next 3 months for this agent.

Show low/high cases using 22 and 30 active days per month, plus separate
0%, 25%, and 50% month-over-month growth scenarios.

Use $0.01 USD per credit as an illustrative price unless I supply a contract
price. Assume no additional creation or evaluation activity in this forecast;
state that assumption rather than treating all published agents as exempt.

Show monthly and 3-month credits, gross credit value, and illustrative
additional charges after applicable capacity. Account for other workloads
sharing capacity, or clearly state that their future usage is unknown.

Separate measured data from assumptions. Explain missing inputs, confidence,
and how each variable affects the estimate. Calculate using the estimator.
```

The `$0.01` price is an example assumption, not a quote or confirmation of your billing rate.

**Shortcut: one combined prompt**

```text
Use Power Platform Admin and the Copilot Credits Cost Estimator together.
Find the published "Camping Demo Orchestrator" in Development and use the
available PPAC usage and capacity data to forecast credits and cost for the
next 3 months. Show low/high usage, growth scenarios, assumptions, confidence,
and gross credit value versus possible additional charges. Confirm the
reporting period and price used. Do not change administrative settings.
```

## 4. Worked example from the shared screenshots

The screenshots show a forecast for **Camping Demo Orchestrator** in the **Development** environment.

| Input | Evidence or assumption in the example |
|---|---|
| Observed agent consumption | 43 credits on 6 November 2026; only one partial day was available. |
| Tenant capacity snapshot | 57,000 credits entitled, 30 consumed, and 56,970 available. |
| Environment allocation | No specific capacity allocation was reported for Development. |
| Sessions/conversations | Not available, so cost per conversation could not be calculated. |
| Active days | Assumed range of 22 to 30 days per month. |
| Price | Assumed $0.01 USD per credit. |
| Additional creation/evaluation credits | Assumed zero for this forecast. |

With **no growth**, repeating the observed 43 credits/day gives:

| Forecast | 22 active days/month | 30 active days/month |
|---|---:|---:|
| Credits per month | 946 | 1,290 |
| Gross credit value per month | $9.46 | $12.90 |
| Credits over 3 months | 2,838 | 3,870 |
| Gross credit value over 3 months | $28.38 | $38.70 |

These are illustrative projections, **not measured future usage or a bill**. The screenshot's headline rounds the three-month result to approximately **2,840-3,870 credits**, or **$28-$39**.

The example also explores 25% and 50% monthly growth. These are **what-if assumptions**, not trends established by PPAC data. Ask for month-by-month results, retaining calculation precision until the final rounding.

### Why confidence is low

- A partial day may understate a normal full day's consumption.
- One day cannot establish adoption, seasonality, or monthly growth.
- The tenant report showed 30 credits consumed while the agent report showed 43. Reporting windows or refresh timing may differ; verify before combining them.
- Missing session counts prevent a reliable per-conversation estimate.

The screenshot suggests no additional charge under its capacity assumptions. Treat this as **conditional**: entitlement must apply to the workload and billing period, and other workloads must not consume the capacity needed. A current remaining balance is not a guaranteed allowance for every future month.

## 5. Understand what drives the estimate

For an observed-usage forecast:

```text
Monthly runtime credits = observed credits per active day x active days
Month n runtime credits = base monthly runtime credits x (1 + growth rate)^(n - 1)
Gross credit value      = forecast credits x applicable price per credit
```

For a new workload without usable consumption history, the estimator can instead use **users x tasks per user per day x active days x runtime credits per task**, plus applicable creation and preview/evaluation credits. Supply or measure those inputs; do not infer users or credits per conversation from aggregate consumption alone.

- **Daily usage and active days** scale runtime demand directly.
- **Monthly growth** compounds over the forecast period.
- **Price per credit** changes monetary value, not credit consumption.
- **Creation/evaluation activity** adds credits when applicable. State whether modeled once or monthly; do not add it again if already included in the observed baseline.
- **Applicable capacity and other workloads** determine possible additional charges. Compare demand and remaining capacity for the same scope and billing period.

Keep **gross credit value** separate from **incremental charges**. Credits covered by existing capacity still have value; an illustrative $0 additional charge does not mean the underlying subscription is free. Model AI Builder/AI capacity and other separately billed services separately.

## 6. Refine and reuse the forecast

Useful follow-up prompts:

```text
Break down every variable: value, source, assumption, and effect on cost.
```

```text
Show how the forecast changes if daily usage doubles, active days fall to 22,
or other agents consume half of the applicable shared capacity.
```

```text
Create an editable Excel model with inputs, monthly forecasts, growth
scenarios, capacity assumptions, source dates, and confidence notes.
```

Re-run after **2-4 weeks of complete daily usage** to improve the baseline. Use several monthly observations before treating a growth forecast as a reliable trend. If the plugin cannot retrieve a required field, mark it **not available** and, where permitted, provide a dated PPAC export rather than inventing a value.

Before sharing, check the agent identity, reporting dates, full versus partial days, price/currency, capacity scope, shared demand, and rounding. Remove tenant identifiers or other sensitive details from screenshots and reports intended for a wider audience.

## References

- [Agentic governance with Power Platform Admin in Cowork](https://learn.microsoft.com/en-us/power-platform/guidance/adoption/agentic-governance)
- [Power Platform Admin in Cowork: setup and prerequisites](https://learn.microsoft.com/en-us/power-platform/admin/power-platform-admin-cowork)
- [Copilot Credits Cost Estimator package](../dist/copilot-credits-cost-estimator.zip) - estimator guidance and calculator used by this handbook.