# Shell house style for planning documents

Two brand colours, taken from the logo file Shell publishes on shell.com,
retrieved 8 December 2026. Everything else in the table is the report
template's own neutral set, not a Shell colour. All needed rules are included
here; no separate brand skill is required. This is not the official brand
manual, a licence to use a corporate mark, or brand approval.

| Role | Value | Origin |
|---|---|---|
| Yellow accent | #fbce07 | Shell logo |
| Red headline and attention line | #dd1d21 | Shell logo |
| Body | #333333 | Template |
| Heading and yellow-button label | #212121 | Template |
| Secondary text | #696969 | Template |
| Slate labels and chart bars | #404040 | Template |
| Focus / links | #335d7d | Template |
| Soft surface | #eef0f3 | Template |
| Surface | #ffffff | Template |

Use `font-family: arial, helvetica, sans-serif`. Do not embed a font and do
not name a Shell typeface: none is licensed to this package. Sentence-case
headings, short active sentences, plain words, generous whitespace. Speak to
the colleague directly, in the second person.

Yellow is an accent, not body copy or a full-panel wash. Use dark text on
yellow, never white text. Red is for the headline and for one attention
line, not for body copy, chart bars or status: status colours are the
template's own. Normal text needs at least 4.5:1 contrast; large type needs
3:1. The build measures the combinations the template uses.
Links need an underline, not colour alone. Do not add a dark palette from
memory; v1 is a light document with a light print style.

The report masthead carries the Shell pecten. It is the artwork Shell
publishes on shell.com, retrieved 8 December 2026 and copied unaltered into
`scripts/report_kit.py`; the build pins its hash. Including it is the product
owner's decision of 8 December 2026. It is not brand approval, a licence or
a Shell endorsement: Shell brand approval is required before any distribution.

Only the script places the logo: once, in the masthead, on a plain light
surface with clear space around it. Do not retype, trace, redraw, recolour,
crop, stretch or restyle it, and do not add a second one. No Microsoft logo
is used; a customer mark next to a vendor mark composes an unapproved
combined mark. No copyright claim is made. The plugin's two icons are drawn by the build
from the same pinned paths; they are not a licence either. Do not silently
add remote images.

Display "Internal planning draft - not Shell policy approval" as document status.
This is not a sensitivity label. Never invent Shell classification names.
Only show exact classification wording supplied by an authorised user, as
plain text; applying an actual file label is a separate approved action.

Co-branding, official publication, logo lock-ups and regulated mandatory wording
require the accountable human's guidance. Mandatory wording wins over house
style; flag a conflict instead of rewriting it.
