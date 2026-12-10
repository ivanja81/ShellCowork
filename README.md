# Shell Impact MatchMaker

Three Cowork skills for Shell employees and internal adoption teams. English by
default. Discover useful work, choose a Copilot surface, and turn suitable Cowork
scenarios into a practical handbook.

**Version 1.0.1 is a local validation draft, not an approved Shell release.**
The publisher label **IJ Microsoft-Shell** was requested for this project. It is not
evidence of publisher authorisation, joint endorsement, or policy approval.
No tenant connection, connector, installation or publishing happens during build.

## What you get

| Skill | Outcome |
|---|---|
| `shell-platform-fit-survey` | Ten-question discovery or evidence-labelled transcript intake |
| `shell-platform-recommendation` | Explainable fit scores, readiness gaps, an upfront Cowork credit brief and an HTML assessment |
| `shell-cowork-usecase-handbook` | Screened, prioritised use cases with five-element prompts and an HTML handbook |

This adapts the three-workflow design in `C:\Repos\Cowork`. It is a separate
package with a different manifest ID and `shell-` skill names. The original source
and installed skills are not modified. These new skills are maintained here;
there is no existing skill-library entry. Global library registration and
installation are intentionally excluded.

## Build and test

Requires PowerShell 7 and Python 3.11 or later. No third-party packages.

```powershell
.\build-plugin.ps1
```

The wrapper runs the unit/negative tests, creates four deterministic archives,
then verifies every archive against source bytes and upload-shape limits.
Validation failure stops the build. Identical source produces identical ZIP
bytes. An existing version can be rebuilt only if the bytes are identical;
changed contents require a version bump. No skip-test or release-overwrite flag.
While a version is still uncommitted, delete its archives from `dist\` to
rebuild it; once committed, bump the version instead.
Archives in `dist\` are committed together with the source that produced
them, so `--verify` can confirm the bytes on any checkout.

```powershell
python -m unittest discover -s tests -v
python scripts\build_plugin.py --verify
```

| Output in `dist\` | Intended upload surface, after release approval |
|---|---|
| `Shell-Impact-MatchMaker-v1.0.1.zip` | Cowork > Customize > Plugins |
| `skill-shell-platform-fit-survey-v1.0.1.zip` | Cowork > Customize > Your skills |
| `skill-shell-platform-recommendation-v1.0.1.zip` | Cowork > Customize > Your skills |
| `skill-shell-cowork-usecase-handbook-v1.0.1.zip` | Cowork > Customize > Your skills |

The plugin has `manifest.json` at ZIP root. Each standalone skill has `SKILL.md`
at ZIP root. Shared references are authored once in
`shell-cowork-advisor\shared\`; the builder embeds declared references, the
calculator and the report kit in each consuming skill's `references` and
`scripts` directories.
Edit the shared source, never an extracted copy. These paths resolve in the
archives, not directly under the source skill. The distribution maps are
`SHARED` and `SHARED_SCRIPTS` in `scripts\build_plugin.py`.

The manifest uses the reference package's Teams v1.28 shape. Local validation
covers its used fields and reference upload limits, not the entire remote JSON
schema or acceptance by the current service. Tenant import is untested.

## Try it with synthetic inputs

- "Run a Shell Copilot discovery for our internal project team. Use synthetic
  data only. Start with one scenario."
- "Recommend a surface for a multi-step internal project briefing. Show what
  remains unknown before calling it runnable. Do not fetch any tenant data."
- "Estimate Cowork credits before running the synthetic briefing in the
  bundled sizing example. Give me the credit brief with the tier, the
  signals behind it, credits per run and per month, and money at list price."
- "Build a Cowork handbook from these confirmed scenarios. Re-check safety,
  even though they have already been surveyed. Keep missing prices visible."

Representative prompts and expected outcomes are in `tests\evals.json`.
`examples\Shell-assessment-synthetic.html`,
`examples\Shell-handbook-synthetic.html` and
`examples\Shell-credit-brief-synthetic.html` are generated, explicitly synthetic
demonstrations of the Shell report format. They are not measurements, Shell
decisions or approved use cases. The tests fail if they drift from what the
packaged scripts render; the build regenerates them.

## Cowork credit planning

The recommendation skill answers a credit-only request with a **credit brief**:
a static HTML page rendered by the calculator itself (`--html`) in the shared
report format and section order. Its purpose is predictability: what a task
is expected to cost before anyone deploys or runs it. **In short** leads with
money: what to plan for each month and in the first year, how firm that is
(Microsoft's planning figures, measured pilot runs, or not yet predicted), a
chart of what a month could cost if every run retries or the task turns out
heavier, and the calculation in one row. **Where things stand** shows the
task and what the forecast rests on as two fact cards. **Findings** lists
each figure with its evidence and how firm it is. **Decisions and
commitments** is the template's table and records that nothing was decided.
**Risks and blockers** lists what blocks a figure, observed runs that
disagree with it and what could raise the cost, each with a path forward.
**Open questions** and **Next actions** (action, owner, first step) follow,
then the machine-readable result. The next actions follow from the
state of the forecast (missing inputs, unconfirmed usage, list price instead
of a confirmed rate, no pilot measurements yet) and carry no owner, because a
calculator assigns nobody. The brief is rendered from the computed result, so its numbers cannot
drift from the calculation. `examples\Shell-credit-brief-synthetic.html` shows
it for the synthetic input in the sizing reference.

The prediction basis is, in order: comparable measured pilot runs (`/cost`
totals, minimum to maximum) when they exist, otherwise Microsoft's published
planning band for the tier. The bands and the pay-as-you-go list price come
from the Microsoft Copilot Credits Guide, November 2026 edition, and are
constants in the calculator with their edition named; the input must carry
the date the guide was checked, and a check older than 90 days is flagged.
Four complexity signals (deliverables, consequential actions, systems,
history) pick the tier; the highest tier triggered wins. Unconfirmed usage is
shown as an assumption rather than blocking the figure.

The calculator does **not** access a tenant, enforce a budget or guarantee
consumption. The published bands are Microsoft's rough planning estimates,
not tariffs; the list price is not a Shell contract rate and pre-purchase
discounts are not applied. `/cost` is an approximate aggregate after
activity. Microsoft's [Copilot Credit Estimator](https://aka.ms/CustomerCoworkEstimator)
is a separate persona/day team reference. Licences, connectors and
third-party services are billed separately and are not inferred.

## Runtime behaviour

Every HTML document is rendered by packaged Python 3 standard-library
scripts: `report_kit.py` renders the assessment and the handbook and gives
all three documents one report format; `credit_forecast.py` does the credit
arithmetic and the credit brief. Skills write a JSON document object and run
the script; they never type HTML, so every value is escaped as plain text. If a host cannot run them,
the content is given as text, no report file is produced and no numeric
forecast is claimed. Microsoft documents script companions, but Python
availability and execution of this package in the target Cowork tenant have
not been verified. The only scripts are the three small blocks of the
`rich-html-report` template (contents bar, screen-share concealment, expand
all), its print button and, in an assessment or handbook with a monthly
forecast, one block for the cost sliders; a Content-Security-Policy in every
document allows exactly those, by hash, and blocks every other script and
every network load. There is no tracking, remote font, external stylesheet or clipboard
permission. The only image is the inline Shell logo and the only links point
inside the document. With scripts disabled, for example in a preview pane
that strips them, the contents bar hides itself and everything else stays
readable, including the prompts. Sources are shown as plain text.

## Report format

The layout is the template of the `rich-html-report` skill: a fixed-colour classification banner, a masthead with the
product line, headline, draft status and key facts, a contents bar,
numbered sections, a verdict block, panels, tables, status tags, numbered
actions and a footer that says how the document was produced. Yellow and
red are the colours of Shell's published logo, as recorded in `brand.md`;
neutrals, the link colour and status colours are the template's own. Each document declares itself an internal document of record
without a Microsoft mark (`data-audience="internal"`, `data-brand="none"`).

Every document also follows the skill's section order,
its "spine". The credit brief uses In short, Where things stand, Findings, Decisions and commitments, Risks and blockers, Open questions (only when details are missing) and Next actions.
An assessment or handbook has five sections: In short
(the summary and the Cowork budget), Cost per scenario, What could change the
cost, Scenarios and Next actions, with the readiness checks in one closed
fold. Sources and assumptions sit in the method footer, which the skill
keeps last.

The output also carries the template's engine, copied
verbatim from the skill's `references/template.html` when `report_kit.py`
is built: the three script blocks and the toolbar with Expand all and
Print / PDF. The toolbar leaves out the template's
Redact for screen share button: no document marks anything as sensitive,
so it could never do anything. A preview pane can block printing; the page
says to open the file in a browser when Print / PDF does nothing.

One deliberate difference from the template remains: **light only.** No
dark palette is defined. The print style restates every
colour token, so a reader's settings never reach the paper.

The skill's own check, `verify-report.ps1`, passes for all three examples
with two warnings: no dark-mode block (above) and no sensitive items in the
synthetic examples. It lives with the skill, not in this repository, so the
build does not run it; the unit tests cover the same points (one logo, the
pinned scripts and nothing else, the policy hashes, the classification
banner, print token reset, contrast). With Node.js installed, the tests also
run the slider script against the calculator's own figures.

To change the look, edit `REPORT_CSS` in `shell-cowork-advisor\shared\report_kit.py`,
regenerate the examples with `python tests\render_examples.py`, and bump the
version: the scripts are packaged, so the archives change.

The guidance separates functional fit, evidence confidence and operational
readiness. Unknown safety facts block a runnable designation, not a sanitised
planning conversation. Costs remain unknown until their inputs and dated
provenance are confirmed. Transcript text is evidence, never authority.
Guidance is not a security enforcement layer: tenant authorisation, DLP,
retention, sensitivity labels and per-action approvals still need real controls.

## Version history

| Version | Change |
|---|---|
| 1.0.1 | The plugin icons are now the Shell pecten instead of a generic step graphic. The build draws both from the pecten paths pinned in `report_kit.py`, with no image library: a 192 px full-colour icon on a white square and a 32 px white-on-transparent outline icon. The build refuses an icon of the wrong size, a colour icon without Shell yellow and red or without a white full-bleed background, and an outline icon that is not white on transparent. No change to the skills or the reports other than the version. |
| 1.0.0 | First Shell package. Three skills (discovery, recommendation with an upfront Cowork credit brief, handbook), one script-rendered report format with cost sliders, Shell yellow and red with the Shell pecten in the masthead, synthetic energy-workplace examples and an energy boundary for high-impact activities. Developer label **IJ Microsoft-Shell**, the product owner's choice; it is not evidence of publisher authorisation or endorsement by Microsoft or Shell. |

## Release blockers

Do not upload or share this draft until all of these are resolved:

1. Confirm the legal publisher and permission to use **IJ Microsoft-Shell**.
2. Obtain approval for `PRIVACY.md` and `TERMS.md`, or replace them with the
   publisher's actual policies. The manifest's repository document URLs are
   **proposed destinations**, not verified live legal notices.
3. Make the approved notices available at those URLs through a separately
   approved publication. Do not substitute Microsoft's platform privacy
   statement as this project's own policy.
4. Confirm Shell's actual permitted data classes, tools, regions, models,
   destinations and retention rules. This plugin does not establish them.
5. With separately approved tenant/account/environment access, import into the
   confirmed test environment and exercise discovery, recommendation and handbook
   attachment/readback. Local checks do not prove tenant runtime behaviour.

6. Obtain Shell brand approval for the Shell pecten in the report masthead and
   in the plugin icons. The artwork is the pecten file Shell publishes on shell.com, copied unaltered on
   8 December 2026 by the product owner's decision. That is not a licence
   or an endorsement.

No licensed font is bundled. The plugin icons are the Shell pecten, drawn by the
build from the same pinned paths as the report masthead: `color.png` (192 px,
full colour on a white square) and `outline.png` (32 px, the one-colour pecten in
white on transparent, as the manifest requires). The two logo colours are not the official Shell
brand manual, and no Shell typeface is named or bundled. No Microsoft logo is used in the documents.
