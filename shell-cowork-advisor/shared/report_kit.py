"""Shell report kit: the one static report format behind every MatchMaker HTML document.

Standard library only. Renders an assessment or a handbook from one JSON object on
standard input, and supplies the page frame, the style sheet and the Shell logo to the
credit brief. A scenario may carry a calculator input (FORECAST); its figures then come
from credit_forecast.py next to this file, never from typed text. No network, no tenant
access, no external resources.

Every value that comes from input is escaped as plain text. The only markup that is not
generated from escaped text is the Shell logo below, which is fixed artwork.
"""

import base64
import hashlib
import html
import importlib.util
import json
import math
import re
import sys
from functools import lru_cache
from pathlib import Path

PLUGIN_VERSION = "1.0.0"  # Kept equal to manifest.json by the test suite.
PRODUCT = "Shell Impact MatchMaker"
DRAFT_STATUS = "Internal planning draft - not Shell policy approval"
FOOTER_NOTE = (
    "Planning guidance only. Prompt instructions do not enforce tenant access, DLP or retention. "
    "Publisher and policy approval remain required before distribution."
)

# Official Shell pecten artwork: the four paths of the file Shell publishes on shell.com
# (etc.clientlibs/amidala/clientlibs/theme-base/resources/favicon/favicon.svg, retrieved
# 2026-12-08, file sha256 55bbd2451ebd8327271311ef92e65c766854602ced336d7d9677acc84607a8e7),
# copied unaltered: a transparent bounding box, the white keyline, the yellow field and the
# red pecten, in Shell's own fills. Only the outer svg element is ours (size, role, label).
# Never retype, redraw, recolour, crop or stretch it; the test suite pins its hash. Using it
# is the product owner's decision and is not brand approval.
SHELL_LOGO_BODY = (
    '<path fill="none" d="M-12.1.3h141.7V142H-12.1z"/><path d="M56.766 118.605H25.01L22.186 95.14 2.78 81.202c-.882-4.058-1.235-8.292-1.235-12.527C1.544 34.095 29.596 6.22 64 6.22c34.58 0 62.456 28.052 62.456 62.456 0 4.235-.353 8.469-1.235 12.527l-19.23 13.938-3 23.465H71.234l-1.765 1.411c-1.588 1.235-3.528 1.765-5.469 1.765-1.94 0-3.881-.706-5.47-1.765l-1.764-1.411z" fill="none" stroke="#fff" stroke-width="3.087525" stroke-miterlimit="40"/><path d="M56.766 118.605H25.01L22.186 95.14 2.78 81.202c-.882-4.058-1.235-8.292-1.235-12.527C1.544 34.095 29.596 6.22 64 6.22c34.58 0 62.456 28.052 62.456 62.456 0 4.235-.353 8.469-1.235 12.527l-19.23 13.938-3 23.465H71.234l-1.765 1.411c-1.588 1.235-3.528 1.765-5.469 1.765-1.94 0-3.881-.706-5.47-1.765l-1.764-1.411z" fill="#fbce07"/><path d="M56.766 118.605H25.01L22.186 95.14 2.78 81.202c-.882-4.058-1.235-8.292-1.235-12.527C1.544 34.095 29.596 6.22 64 6.22s62.456 28.052 62.456 62.456c0 4.235-.353 8.469-1.235 12.527l-19.23 13.938-3 23.465H71.234l-1.765 1.411c-1.588 1.235-3.528 1.765-5.469 1.765-1.94 0-3.881-.706-5.47-1.765l-1.764-1.411zm1.059-10.939H34.713l-2.294-18.701-19.054-13.762c-.53-2.117-.883-4.41-.883-6.704 0-3.705.706-7.41 2.294-10.762l33.698 34.05-32.64-40.402c1.236-5.293 4.058-9.88 8.116-13.585l29.288 50.635-25.935-55.222c3.352-4.41 8.115-7.763 13.408-9.35L58.707 86.67 45.651 21.216c4.058-2.294 8.469-3.353 13.056-3.353.882 0 1.94 0 2.823.177l2.646 67.925 2.647-67.925c.882-.177 1.94-.177 2.823-.177 4.587 0 8.998 1.235 13.056 3.353L69.646 86.67l17.996-62.985c5.293 1.587 10.056 4.94 13.408 9.35l-26.111 55.4L104.226 37.8c4.058 3.529 6.88 8.292 8.116 13.585l-32.64 40.403L113.4 57.737c1.588 3.352 2.294 7.057 2.294 10.762 0 2.293-.353 4.41-.882 6.704L95.757 88.965l-2.293 18.701H70.528l-3.529 2.47c-.882.706-1.94.883-2.999.883-1.059 0-2.117-.353-3-.883l-3.175-2.47z" fill="#dd1d21" fill-rule="evenodd"/>'
)
SHELL_LOGO_SVG = (
    '<svg class="shell-logo" width="64" height="64" viewBox="0 0 128 128" '
    'role="img" aria-label="Shell" focusable="false">' + SHELL_LOGO_BODY + "</svg>"
)

# The rich-html-report skill's engine, copied verbatim from its references/template.html when this
# file is built (template sha256 71ceb2550d5512408cf34ee0df09cd26e0e5725ea9a3a8ebc582100a314c4ae9). Three blocks, each under 1700 characters with
# no shared state, because Teams, Outlook and SharePoint preview panes skip larger inline scripts.
# Block 1 builds the contents bar, block 2 is the screen-share concealment toggle, block 3 expands
# every <details>. None of them reads input text or reaches a network.
TEMPLATE_SCRIPTS = (
    "\n  // Block 1 of 3 - table of contents. Self-contained: creates no global anything\n  // other blocks read. Keep under ~1700 characters.\n  (function(){\n    var list = document.getElementById('tocList');\n    if(!list) return;\n    var secs = Array.prototype.slice.call(document.querySelectorAll('section[id]'));\n    secs.forEach(function(s){\n      var h = s.querySelector('h2');\n      if(!h) return;\n      var label = h.textContent.replace(/^\\s*\\d+\\s*/,'').trim();\n      var li = document.createElement('li');\n      var a = document.createElement('a');\n      a.href = '#' + s.id; a.textContent = label;\n      li.appendChild(a); list.appendChild(li);\n    });\n    var links = Array.prototype.slice.call(list.querySelectorAll('a'));\n    if('IntersectionObserver' in window){\n      var obs = new IntersectionObserver(function(entries){\n        entries.forEach(function(e){\n          if(!e.isIntersecting) return;\n          links.forEach(function(l){\n            l.classList.toggle('active', l.getAttribute('href') === '#' + e.target.id);\n          });\n        });\n      }, {rootMargin:'-30% 0px -65% 0px'});\n      secs.forEach(function(s){ obs.observe(s); });\n    }\n  })();\n",
    '\n  // Block 2 of 3 - screen-share concealment. NOT redaction: the text stays in the\n  // file and in the printed page. Disabled entirely for a customer audience.\n  (function(){\n    var root = document.documentElement;\n    var btn = document.getElementById(\'redact\');\n    var count = document.getElementById(\'sensCount\');\n    var n = document.querySelectorAll(\'[data-sensitive="true"]\').length;\n    if(root.getAttribute(\'data-audience\') === \'customer\'){\n      if(btn) btn.remove();\n      if(count) count.remove();\n      return;\n    }\n    if(count) count.textContent = n\n      ? n + \' internal-only item\' + (n===1?\'\':\'s\') + \' - hidden on screen only, still in the file\'\n      : \'\';\n    if(!n && btn) btn.disabled = true;\n    if(btn) btn.addEventListener(\'click\', function(){\n      var on = root.getAttribute(\'data-redact\') === \'on\';\n      root.setAttribute(\'data-redact\', on ? \'off\' : \'on\');\n      btn.setAttribute(\'aria-pressed\', String(!on));\n      btn.textContent = on ? \'Redact for screen share\' : \'Show internal-only items\';\n    });\n  })();\n',
    "\n  // Block 3 of 3 - expand every <details> the author added.\n  (function(){\n    var btn = document.getElementById('expandAll');\n    if(!btn) return;\n    var ds = document.querySelectorAll('details');\n    if(!ds.length){ btn.style.display = 'none'; return; }\n    btn.addEventListener('click', function(){\n      var anyClosed = Array.prototype.some.call(ds, function(d){ return !d.open; });\n      Array.prototype.forEach.call(ds, function(d){ d.open = anyClosed; });\n      btn.textContent = anyClosed ? 'Collapse all' : 'Expand all';\n    });\n  })();\n",
)
TEMPLATE_TOOLBAR = '<div class="toolbar">\n    <button class="btn" id="expandAll">Expand all</button>\n    <button class="btn" onclick="window.print()">Print / PDF</button>\n  </div>'
PRINT_HANDLER = "window.print()"  # The template's print button; the only inline handler.

# The cost sliders of an assessment or handbook: a fourth block, kept under the same size limit as
# the template's three. It reads only the data-* figures this script wrote and reaches no network.
# Per-run ranges for the three task sizes come from the calculator (data-b), so a slider never
# applies a rule of its own. Money rounds as the calculator does: the low end down, the high end up.
SIM_SCRIPT = """
  // Block 4 - cost sliders: people, runs, task size and retries change the month and the year.
  (function(){
    var S=[].slice.call(document.querySelectorAll('.sim'));
    if(!S.length)return;
    document.documentElement.classList.add('sim-on');
    var N=['Light','Medium','Heavy'],T=document.querySelector('.sim-total');
    function f(n,d){return n.toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});}
    function t(a,b,c){
      var d=c?2:0,p=c?100:1,l=f(Math.floor(a*p+1e-6)/p,d),h=b&&f(Math.ceil(b*p-1e-6)/p,d);
      return (c?c+' ':'')+l+(h?h===l?'':' to '+h:'+')+(c?'':' credits');
    }
    function calc(s){
      var d=s.dataset,v={},c=d.rate&&d.cur;
      [].forEach.call(s.querySelectorAll('input'),function(i){
        v[i.name]=+(i.value===i.defaultValue&&i.dataset.x||i.value);
      });
      var b=d.b.split(';')[v.size].split(','),k=v.people*v.runs*(1+v.retries)*(c?+d.rate:1);
      s.m=[b[0]*k,b[1]*k];
      s.querySelector('.sim-month').textContent=t(s.m[0],s.m[1],c);
      s.querySelector('.sim-year').textContent=t(s.m[0]*12,s.m[1]*12,c);
      s.querySelector('.fill').style.width=Math.min(100,(s.m[1]||s.m[0])/d.max*100)+'%';
    }
    function all(e){
      var i=e.target,a=0,b=0,o=0,c=T&&T.dataset.cur;
      i.parentNode.querySelector('output').textContent=i.name==='size'?N[+i.value]:i.value;
      S.forEach(function(s){calc(s);if(s.dataset.sum){a+=s.m[0];b+=s.m[1];o=o||!s.m[1];}});
      if(T)T.textContent=t(a,o?0:b,c)+' a month, '+t(a*12,o?0:b*12,c)+' for 12 months of runs';
    }
    S.forEach(function(s){s.addEventListener('input',all);});
  })();
"""



def _csp_hash(text):
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode("ascii") + "'"


# Only the three template blocks, the cost sliders and the print handler may run. Any other script, including one
# that somehow got past the escaping, is refused by the browser; nothing may load from anywhere.
CONTENT_SECURITY_POLICY = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; base-uri 'none'; form-action 'none'; "
    "script-src 'unsafe-hashes' " + " ".join(_csp_hash(text) for text in (*TEMPLATE_SCRIPTS, SIM_SCRIPT, PRINT_HANDLER))
)

# Control and bidirectional formatting characters, as inclusive code point ranges.
_REJECTED_RANGES = (
    (0x00, 0x08), (0x0B, 0x0C), (0x0E, 0x1F), (0x7F, 0x9F),
    (0x200B, 0x200F), (0x2028, 0x202E), (0x2066, 0x2069), (0xFEFF, 0xFEFF),
)
CONTROL_CHARACTERS = re.compile(
    "[" + "".join(f"{re.escape(chr(low))}-{re.escape(chr(high))}" for low, high in _REJECTED_RANGES) + "]"
)

_STEPS = range(0, 101, 5)

REPORT_CSS = """
/* Copied from the rich-html-report skill template (references/template.html): same layout,
   type scale, components and print rules. Yellow and red are the colours of Shell's published logo; neutrals, the link
   colour and status colours are the template's own. Light only: no dark palette is defined. The only scripts are the template's three blocks and the cost sliders. */
:root{
  color-scheme:light;
  --bg:#f6f7f9; --panel:#ffffff; --ink:#333333; --heading:#212121; --muted:#696969;
  --line:#e2e5ea; --line-hi:#c9ced7;
  --accent:#fbce07; --accent-soft:#fff8d9;
  --slate:#404040; --focus:#335d7d; --red:#dd1d21; --soft:#eef0f3;
  --good:#0b6a3f; --good-soft:#e6f4ec;
  --warn:#8a5a00; --warn-soft:#fdf3e0;
  --bad:#a4262c; --bad-soft:#fbeaeb;
  --sans:arial,helvetica,sans-serif;
  --mono:"Cascadia Code","SF Mono",ui-monospace,Consolas,monospace;
  --radius:10px;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{background:var(--bg);color:var(--ink);font-family:var(--sans);line-height:1.6;font-size:16px;-webkit-font-smoothing:antialiased}

/* Classification banner: a fixed colour on purpose, never theme dependent. */
.classification{position:sticky;top:0;z-index:50;background:#212121;color:#ffffff;text-align:center;font-size:.74rem;letter-spacing:.14em;text-transform:uppercase;font-weight:700;padding:.45rem 1rem;overflow-wrap:anywhere;-webkit-print-color-adjust:exact;print-color-adjust:exact}

.wrap{max-width:1180px;margin:0 auto;padding:0 1.4rem 5rem}
header.head{position:relative;padding:2.4rem 0 1.6rem;border-bottom:1px solid var(--line)}
/* The logo sits where the template places its lockup: the masthead, top right. */
.shell-logo{position:absolute;top:2.4rem;right:0;width:64px;height:auto;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.kicker{font-size:.72rem;letter-spacing:.16em;text-transform:uppercase;color:var(--slate);font-weight:700;margin:0 0 .5rem;padding-right:90px}
h1,h2,h3,h4{color:var(--heading)}
h1{font-size:clamp(1.6rem,3vw,2.1rem);line-height:1.15;margin:0 0 .6rem;letter-spacing:-.02em;color:var(--red);max-width:26em;overflow-wrap:anywhere}
.status{display:inline-block;margin:.5rem 0 0;padding:.25rem .75rem;border:1px solid var(--line-hi);border-radius:999px;background:var(--panel);color:var(--heading);font-size:.82rem;font-weight:700}
.meta{display:flex;flex-wrap:wrap;gap:.5rem 1.4rem;color:var(--muted);font-size:.9rem;margin-top:.9rem}
.meta b{color:var(--heading);font-weight:700}

/* Contents: the template's pill bar; block 1 of the template fills it. */
nav.toc{position:sticky;top:2rem;z-index:40;background:var(--bg);padding:.7rem 0;border-bottom:1px solid var(--line);margin-bottom:2rem}
nav.toc ul{list-style:none;display:flex;flex-wrap:wrap;gap:.35rem;margin:0;padding:0 0 .2rem}
nav.toc li{margin:0}
nav.toc a{display:block;max-width:14rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:.8rem;font-weight:600;text-decoration:none;color:var(--muted);padding:.3rem .7rem;border-radius:999px;border:1px solid var(--line-hi);background:var(--panel)}
nav.toc a:hover,nav.toc a:focus-visible{color:var(--heading);border-color:var(--accent)}
a:focus-visible,summary:focus-visible{outline:3px solid var(--focus);outline-offset:2px}
@media (max-width:700px),(max-height:700px){
  nav.toc{position:static}
  nav.toc ul{flex-wrap:nowrap;overflow-x:auto;-webkit-overflow-scrolling:touch;scrollbar-width:thin;padding-bottom:.2rem}
  nav.toc a{white-space:nowrap}
}

/* Template toolbar and contents behaviour (the scripts fill and drive them). */
.toolbar{display:flex;flex-wrap:wrap;gap:.6rem;align-items:center;margin:1.2rem 0 0}
.btn{font:inherit;font-size:.83rem;font-weight:600;color:var(--heading);background:var(--panel);border:1px solid var(--line-hi);border-radius:999px;padding:.4rem .95rem;cursor:pointer}
.btn:hover,.btn:focus-visible{border-color:var(--accent)}
.btn:disabled{cursor:default;color:var(--muted)}
.btn[aria-pressed="true"]{background:var(--accent);border-color:var(--accent);color:var(--heading)}
.hint{color:var(--muted);font-size:.8rem}
.print-hint{margin:.5rem 0 0}
html[data-audience="customer"] #redact,html[data-audience="customer"] #sensCount{display:none}
nav.toc a.active{color:var(--heading);border-color:var(--accent)}
#tocList:empty{display:none}
nav.toc:has(#tocList:empty){display:none}
[data-sensitive="true"]{position:relative}
html[data-redact="on"] [data-sensitive="true"]{filter:blur(6px);user-select:none;pointer-events:none}

/* Sections */
section{margin:0 0 2.6rem;scroll-margin-top:6.5rem}
h2{font-size:1.28rem;line-height:1.3;margin:0 0 .9rem;letter-spacing:-.01em;display:flex;align-items:baseline;gap:.6rem}
h2 .n{flex:none;font:600 .78rem/1 var(--mono);color:var(--heading);background:var(--accent-soft);border:1px solid var(--accent);padding:.32rem .5rem;border-radius:6px;letter-spacing:.04em;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.sub{color:var(--muted);font-size:.92rem;margin:0 0 1.1rem}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:1.15rem 1.3rem;min-width:0;overflow-wrap:break-word}
.panel + .panel{margin-top:.7rem}
.grid{display:grid;gap:.7rem;margin:.7rem 0}
.grid .panel + .panel{margin-top:0}
.g2{grid-template-columns:repeat(auto-fit,minmax(310px,1fr))}
.g3{grid-template-columns:repeat(auto-fit,minmax(220px,1fr))}
.verdict{background:var(--accent-soft);border:1px solid var(--line-hi);border-left:4px solid var(--accent);border-radius:var(--radius);padding:1.2rem 1.4rem;font-size:1.05rem}
.verdict p:first-child{margin-top:0}
.verdict p:last-child{margin-bottom:0}
h3{font-size:.98rem;line-height:1.35;margin:0 0 .35rem}
h4{font-size:.95rem;line-height:1.35;margin:0 0 .35rem}
p{margin:.5rem 0}
ul,ol{margin:.5rem 0;padding-left:1.25rem}
li{margin:.3rem 0}
.small,.note{font-size:.85rem;color:var(--muted)}
.label{color:var(--muted)}
.lead{font-size:1.15rem;line-height:1.5;color:var(--heading);margin:.8rem 0 0}

/* Tables */
.table-wrap{overflow-x:auto;background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);margin:.7rem 0}
.panel .table-wrap{border:none;border-radius:0;margin:.5rem 0}
table{width:100%;border-collapse:collapse;font-size:.9rem}
th,td{text-align:left;padding:.6rem .7rem;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:break-word}
th{font-size:.72rem;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);font-weight:700}
tbody tr:last-child td{border-bottom:none}
td.num,th.num{text-align:right;white-space:nowrap}
td.nowrap{white-space:nowrap}
.verdict .tag{vertical-align:2px;margin-right:.35rem}
tr.hit td{background:var(--accent-soft)}
tr.hit td:first-child{box-shadow:inset 3px 0 0 var(--accent);color:var(--heading);font-weight:700}

/* Tags */
.tag{display:inline-block;margin:0;font-size:.7rem;font-weight:700;letter-spacing:.06em;text-transform:uppercase;padding:.2rem .5rem;border-radius:5px;white-space:nowrap;border:1px solid currentColor;background:var(--good-soft);color:var(--good)}
.tag.partial{background:var(--warn-soft);color:var(--warn)}
.tag.blocked{background:var(--bad-soft);color:var(--bad)}
.tag.info{background:var(--soft);color:var(--slate)}
.tag.tier{background:var(--accent-soft);color:var(--heading);border-color:var(--accent)}
.tag.none{background:transparent;color:var(--muted);border-color:var(--line-hi)}

/* Scenario cards */
article{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);margin:0 0 1rem;overflow:hidden}
.case{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.5rem 1rem;padding:.9rem 1.3rem;border-bottom:1px solid var(--line);box-shadow:inset 4px 0 0 var(--accent)}
.case h3{margin:0}
.case .tags{display:flex;flex-wrap:wrap;gap:.4rem}
article{scroll-margin-top:6.5rem}
.verdict ul{margin:.4rem 0 0}
.matrix th,.matrix td{padding:.55rem .5rem}
.overview td p{margin:0 0 .3rem}
.overview td ul{margin:0}
.risks td:first-child{width:22%}
.risks td:last-child{width:36%}
ol.actions a{color:var(--muted)}
.case-body{padding:1rem 1.2rem;font-size:.94rem}
.case-body .panel{background:var(--bg);border-color:var(--bg)}
.prompt{border:1px solid var(--line);border-radius:var(--radius);margin:.7rem 0;background:var(--panel)}
.prompt h4{margin:0;padding:.55rem 1rem;border-bottom:1px solid var(--line);font-size:.72rem;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
pre{margin:0;padding:.9rem 1rem;white-space:pre-wrap;overflow-wrap:anywhere;font:.86rem/1.6 var(--mono);color:var(--ink)}
.gaps,.assumptions{background:var(--panel);border:1px solid var(--line);border-left:4px solid var(--slate);border-radius:var(--radius);padding:.9rem 1.2rem;margin:.7rem 0}
.gaps{border-left-color:var(--red)}
.gaps > :first-child,.assumptions > :first-child{margin-top:0}
.gaps > :last-child,.assumptions > :last-child{margin-bottom:0}

/* Credit answer and figures */
.answer{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:.7rem;margin:.9rem 0 .7rem}
.answer > div{min-width:0;background:var(--panel);border:1px solid var(--line);border-top:4px solid var(--accent);border-radius:var(--radius);padding:1.1rem 1.3rem}
.answer .label{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.4rem;font-size:.72rem;letter-spacing:.1em;text-transform:uppercase;font-weight:700}
.answer .big{display:block;margin:.45rem 0 .3rem;font-size:2.1rem;line-height:1.15;font-weight:700;color:var(--heading);overflow-wrap:anywhere}
.answer .small{display:block}

/* Task ladder: CSS-only bars with fixed width and offset classes */
.ladder{list-style:none;margin:.7rem 0;padding:0;background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);overflow:hidden}
.ladder li{display:grid;grid-template-columns:9rem 1fr;gap:.5rem 1.1rem;align-items:center;margin:0;padding:.85rem 1.2rem;border-bottom:1px solid var(--line)}
.ladder li:last-child{border-bottom:none}
.ladder li.chosen{background:var(--accent-soft);box-shadow:inset 4px 0 0 var(--accent)}
.ladder .name{font-weight:700;color:var(--heading)}
.ladder .name .small{font-weight:400}
.ladder .track{position:relative;height:.7rem;background:var(--bg);border:1px solid var(--line);border-radius:999px;overflow:hidden}
.ladder .fill{position:absolute;top:0;bottom:0;background:var(--line-hi);border-radius:999px}
.ladder li.chosen .fill{background:var(--accent)}
.ladder .fill.open{background:linear-gradient(90deg,var(--line-hi),var(--bg))}
.ladder li.chosen .fill.open{background:linear-gradient(90deg,var(--accent),var(--accent-soft))}
.ladder .desc{grid-column:2;font-size:.88rem}
__STEP_CLASSES__

/* What a month could cost: one bar per case on a shared scale */
ol.bars{list-style:none;margin:.5rem 0 1.2rem;padding:.3rem 1.2rem;background:var(--panel);border:1px solid var(--line);border-radius:var(--radius)}
ol.bars li{display:grid;grid-template-columns:minmax(9rem,17rem) minmax(6rem,1fr) minmax(11rem,max-content);gap:.3rem 1.1rem;align-items:center;margin:0;padding:.7rem 0;border-bottom:1px solid var(--line)}
ol.bars li:last-child{border-bottom:none}
ol.bars .name{font-weight:600;color:var(--heading)}
ol.bars .track{position:relative;height:.9rem;background:var(--bg);border:1px solid var(--line);border-radius:999px;overflow:hidden}
ol.bars .fill{position:absolute;top:0;bottom:0;background:var(--slate);border-radius:999px}
ol.bars li.expected .fill{background:var(--accent)}
ol.bars .fill.open{background:linear-gradient(90deg,var(--slate),var(--bg))}
ol.bars .val{text-align:right}
ol.bars .val strong{color:var(--heading);white-space:nowrap}
ol.bars .val .small{display:block}
ol.bars .name a{color:inherit;text-decoration-color:var(--line-hi);text-underline-offset:3px}
/* Cost before deployment inside a scenario card: the calculator's cards and chart */
.case-body .panel.cost{background:var(--panel);border-color:var(--line-hi);margin-top:.7rem}
.cost h4{margin:1rem 0 .35rem}
.cost > h4:first-child{margin-top:0}
.cost .answer{margin:.5rem 0 .2rem}
.case-body > p{margin:0 0 .5rem}
.case-body > .cost .answer{margin:.6rem 0 0}
.cost .answer > div{background:var(--bg)}
.cost .answer .big{font-size:1.7rem}
.cost ol.bars{margin-bottom:.4rem;background:var(--bg)}
section h3{margin:1.3rem 0 .35rem}
.panel h3{margin-top:0}
.panel ul{margin:.3rem 0 0;padding-left:1.1rem}
.panel li{margin:.25rem 0}

/* How the number is built: a left-to-right flow of the calculation steps */
ol.flow{list-style:none;display:flex;flex-wrap:wrap;gap:.5rem 0;margin:.2rem 0 .7rem;padding:0}
ol.flow li{display:flex;flex-direction:column;justify-content:center;min-width:0;margin:0;padding:.8rem 1.1rem;background:var(--panel);border:1px solid var(--line);border-radius:var(--radius)}
ol.flow li + li{margin-left:1.6rem;position:relative}
ol.flow li + li::before{content:"\\2192";position:absolute;left:-1.25rem;top:50%;transform:translateY(-50%);color:var(--accent);font-weight:700}
ol.flow li:last-child{border-color:var(--accent);background:var(--accent-soft)}
ol.flow .label{font-size:.68rem;letter-spacing:.1em;text-transform:uppercase;font-weight:700}
ol.flow strong{color:var(--heading);font-size:1.3rem;line-height:1.25;white-space:nowrap}
ol.flow li:last-child strong{font-size:1.5rem}
/* Upfront prediction against cost management afterwards */
.upfront p{margin:.2rem 0 0;font-size:.92rem}
/* Decision overview: one row per scenario */
.overview td:first-child a{color:var(--heading);font-weight:700;text-decoration:underline;text-decoration-color:var(--line-hi);text-underline-offset:3px}
.overview td{font-size:.88rem}

/* Label rows */
dl{display:grid;grid-template-columns:minmax(8rem,max-content) minmax(0,1fr);gap:.4rem 1.2rem;margin:.5rem 0}
dt{color:var(--muted);font-size:.85rem;font-weight:700;padding-top:.1rem}
dd{margin:0;overflow-wrap:anywhere}
dd ul{margin:0}
section > dl{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:1rem 1.3rem;margin:.7rem 0}

/* Numbered actions */
ol.actions{list-style:none;counter-reset:a;margin:0;padding:0 1.2rem;background:var(--panel);border:1px solid var(--line);border-radius:var(--radius)}
ol.actions li{counter-increment:a;display:flex;flex-wrap:wrap;align-items:flex-start;gap:.5rem .9rem;margin:0;padding:.85rem 0;border-bottom:1px solid var(--line)}
ol.actions li:last-child{border-bottom:none}
ol.actions li::before{content:counter(a);flex:0 0 1.8rem;height:1.8rem;border-radius:50%;background:var(--accent);color:var(--heading);font-weight:700;font-size:.85rem;display:flex;align-items:center;justify-content:center;-webkit-print-color-adjust:exact;print-color-adjust:exact}
ol.actions li > div{flex:1 1 16rem;min-width:0}
ol.actions strong{color:var(--heading)}

details{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);margin:0 0 2rem}
summary{padding:.75rem 1.1rem;cursor:pointer;color:var(--focus);font-weight:600;font-size:.9rem;text-decoration:underline;text-underline-offset:3px}
details pre{border-top:1px solid var(--line);font-size:.78rem}
/* Detail on request: closed by default, so the page shows the answer and nothing else. */
details.more{margin:1rem 0 0}
details.more > summary{padding:.6rem 1rem;font-size:.86rem}
.more-body{padding:.2rem 1rem 1rem;border-top:1px solid var(--line)}
.more-body > :first-child{margin-top:.8rem}
ol.actions p{margin:.2rem 0 0}
p.upfront-line{margin:1rem 0 0;color:var(--muted);font-size:.9rem}
p.upfront-line strong{color:var(--heading)}

footer{margin-top:3rem;padding-top:1.2rem;border-top:1px solid var(--line);color:var(--muted);font-size:.82rem}
footer p{margin:.4rem 0;max-width:80ch}
footer .sources{margin:.6rem 0;max-width:80ch}
footer .sources p,footer .sources dl{margin:.25rem 0}

@media (max-width:1100px){
  ol.flow{flex-direction:column;align-items:flex-start}
  ol.flow li + li{margin:1.5rem 0 0}
  ol.flow li + li::before{content:"\\2193";left:1.1rem;top:-1.3rem;transform:none}
  ol.flow strong{white-space:normal}
}
@media (max-width:760px){
  .wrap{padding:0 1rem 3rem}
  .shell-logo{position:static;display:block;margin:0 0 1rem;width:56px}
  .kicker{padding-right:0}
  .answer .big{font-size:1.7rem}
  dl{grid-template-columns:minmax(0,1fr)}
  dd{margin-bottom:.4rem}
  .ladder li{grid-template-columns:minmax(0,1fr)}
  ol.bars li{grid-template-columns:minmax(0,1fr)}
  ol.bars .val{text-align:left}
  .ladder .desc{grid-column:1}
  table{min-width:34rem}
}

/* Cost sliders: shown only when the script runs; paper and script-less previews keep the table. */
.sim-wrap{display:none}
html.sim-on .sim-wrap{display:block}
html.sim-on .sim-static{display:none}
.sim,.sim-sum{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:1rem 1.2rem;margin:.7rem 0}
.sim h4{margin:0 0 .7rem}
.sim h4 a{color:inherit;text-decoration-color:var(--line-hi);text-underline-offset:3px}
.sim-in{display:grid;grid-template-columns:repeat(auto-fit,minmax(11rem,1fr));gap:.7rem 1.6rem}
.sim label{display:block;font-size:.85rem;color:var(--muted)}
.sim output{float:right;font-weight:700;color:var(--heading)}
.sim input{display:block;width:100%;height:1.4rem;margin:.2rem 0 0;background:transparent;-webkit-appearance:none;appearance:none;cursor:pointer}
.sim input:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
.sim input::-webkit-slider-runnable-track{height:.4rem;background:var(--line-hi);border-radius:999px}
.sim input::-webkit-slider-thumb{-webkit-appearance:none;width:1.15rem;height:1.15rem;margin-top:-.38rem;border-radius:50%;background:var(--accent);border:2px solid var(--panel);box-shadow:0 0 0 1px var(--accent)}
.sim input::-moz-range-track{height:.4rem;background:var(--line-hi);border-radius:999px}
.sim input::-moz-range-thumb{width:1rem;height:1rem;border-radius:50%;background:var(--accent);border:2px solid var(--panel)}
.sim .track{position:relative;height:.9rem;margin:1rem 0 .5rem;background:var(--bg);border:1px solid var(--line);border-radius:999px;overflow:hidden}
.sim .fill{position:absolute;top:0;bottom:0;left:0;width:25%;background:var(--accent);border-radius:999px;transition:width .15s}
.sim-out p,.sim-sum p{margin:0}
.sim-month,.sim-total{font-size:1.2rem;font-weight:700;color:var(--heading)}
.sim-sum{border-top:4px solid var(--accent)}
.sim-sum .label{display:block;font-size:.72rem;letter-spacing:.1em;text-transform:uppercase;font-weight:700;margin:0 0 .3rem}

/* Print resets every themed token, so a reader's settings never reach the paper. */
@media print{
  .sim-wrap{display:none !important}
  .sim-static{display:block !important}
  :root{
    --bg:#f6f7f9; --panel:#ffffff; --ink:#333333; --heading:#212121; --muted:#696969;
    --line:#e2e5ea; --line-hi:#c9ced7;
    --accent:#fbce07; --accent-soft:#fff8d9;
    --slate:#404040; --focus:#335d7d; --red:#dd1d21; --soft:#eef0f3;
    --good:#0b6a3f; --good-soft:#e6f4ec;
    --warn:#8a5a00; --warn-soft:#fdf3e0;
    --bad:#a4262c; --bad-soft:#fbeaeb;
  }
  body{background:#ffffff;font-size:11pt}
  .classification{position:static}
  nav.toc,.toolbar,.print-hint{display:none}
  details.more::details-content{content-visibility:visible;display:block;height:auto}
  .wrap{max-width:none;padding:0}
  .shell-logo{position:static;display:block;margin:0 0 1rem}
  .kicker{padding-right:0}
  article,.panel,.answer > div,.ladder li,ol.bars li,tr,.prompt,.verdict,ol.actions li{break-inside:avoid}
  h2,h3,h4{break-after:avoid}
  .tag,.verdict,.answer > div,.ladder li.chosen,.fill,tr.hit td,.case{-webkit-print-color-adjust:exact;print-color-adjust:exact}
}
@page{margin:14mm}
""".replace(
    "__STEP_CLASSES__",
    "".join(f".w{step}{{width:{step}%}}" for step in _STEPS)
    + "\n"
    + "".join(f".l{step}{{left:{step}%}}" for step in _STEPS if step < 100),
)


def esc(value):
    """Escape any value as plain text for element content or a quoted attribute."""
    return html.escape(str(value), quote=True)


def clean_text(value, path, limit=8000):
    """Accept bounded plain text only; never markup, control or bidirectional characters."""
    if not isinstance(value, str):
        raise TypeError(f"{path} must be text")
    text = value.replace("\r\n", "\n").strip()
    if not text or len(text) > limit:
        raise ValueError(f"{path} must be non-empty text of at most {limit} characters")
    if CONTROL_CHARACTERS.search(text):
        raise ValueError(f"{path} must not contain control or bidirectional formatting characters")
    return text


# --- Plain text to report blocks -------------------------------------------------------

_LABEL = re.compile(r"^([A-Z][A-Za-z0-9 /&()'-]{0,39}): (\S.*)$")
_BULLET = re.compile(r"^[-*] (\S.*)$")
_NUMERIC = re.compile(r"^[\[\]()0-9.,:+%/ -]+$")
_NUM = ' class="num"'


def _cells(line):
    return [cell.strip() for cell in line.split(" | ")]


def _table(rows):
    head, body = rows[0], rows[1:]
    numeric = [all(_NUMERIC.fullmatch(row[index]) for row in body) for index in range(len(head))]

    def cells(row, tag):
        return "".join(
            f"<{tag}{_NUM if numeric[index] else ''}>{esc(cell)}</{tag}>" for index, cell in enumerate(row)
        )

    return (
        '<div class="table-wrap"><table><thead><tr>' + cells(head, "th") + "</tr></thead><tbody>"
        + "".join(f"<tr>{cells(row, 'td')}</tr>" for row in body)
        + "</tbody></table></div>"
    )


def rich_text(text):
    """Turn plain text into paragraphs, lists, label rows and tables. Everything is escaped.

    Rules, applied line by line: two or more consecutive lines with the same number of
    " | " separated cells form a table whose first line is the header; lines starting
    with "- " form a list; two or more consecutive "Label: value" lines form label rows;
    a single one gets a bold label; every other line is a paragraph.
    """
    lines = [line.strip() for line in text.split("\n")]
    blocks = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line:
            index += 1
            continue
        if " | " in line:
            width = len(_cells(line))
            end = index
            while end < len(lines) and " | " in lines[end] and len(_cells(lines[end])) == width:
                end += 1
            if end - index >= 2:
                blocks.append(_table([_cells(row) for row in lines[index:end]]))
                index = end
                continue
        if _BULLET.match(line):
            end = index
            while end < len(lines) and _BULLET.match(lines[end]):
                end += 1
            items = "".join(f"<li>{esc(_BULLET.match(row)[1])}</li>" for row in lines[index:end])
            blocks.append(f"<ul>{items}</ul>")
            index = end
            continue
        if _LABEL.match(line):
            end = index
            while end < len(lines) and _LABEL.match(lines[end]):
                end += 1
            pairs = [_LABEL.match(row).groups() for row in lines[index:end]]
            if len(pairs) >= 2:
                rows = "".join(f"<dt>{esc(key)}</dt><dd>{esc(value)}</dd>" for key, value in pairs)
                blocks.append(f"<dl>{rows}</dl>")
            else:
                key, value = pairs[0]
                blocks.append(f"<p><strong>{esc(key)}:</strong> {esc(value)}</p>")
            index = end
            continue
        blocks.append(f"<p>{esc(line)}</p>")
        index += 1
    return "\n".join(blocks)


# --- Page frame ------------------------------------------------------------------------


def page(*, title, doc_type, classification, facts, sections, method, heading=None, tail="", status=DRAFT_STATUS,
         sources_html="", standfirst=""):
    """Assemble one report page in the rich-html-report template layout.

    ``title``, ``heading``, ``doc_type``, ``classification``, ``method``, ``status`` and the
    ``facts`` pairs are plain text and are escaped here. ``classification`` is the banner
    wording, ``method`` says how the document was produced and ``heading`` is the visible
    headline (default: the title). ``sections`` is a list of ``(label, heading, body_html)``:
    the short label names the section in the contents bar, both are escaped here, and the
    body is markup the caller built from escaped text. ``sources_html`` (markup built from escaped
    text) joins the method footer, which the rich-html-report spine keeps last. ``standfirst`` is one
    plain-text line under the headline saying what the document is for.
    """
    body = "".join(
        f'<section id="s{number}" aria-label="{esc(label)}">\n'
        f'<h2><span class="n">{number:02d}</span> {esc(heading)}</h2>\n{content}\n</section>\n'
        for number, (label, heading, content) in enumerate(sections, 1)
    )
    meta = "".join(f"<span><b>{esc(key)}:</b> {esc(value)}</span>" for key, value in facts)
    return (
        # rich-html-report contract: an internal document of record that carries no Microsoft mark.
        '<!doctype html>\n<html lang="en" data-brand="none" data-audience="internal" data-redact="off">\n'
        '<head>\n<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{CONTENT_SECURITY_POLICY}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{esc(title)}</title>\n<style>{REPORT_CSS}</style>\n</head>\n<body>\n"
        f'<div class="classification">Classification: {esc(classification)}</div>\n'
        '<div class="wrap">\n'
        f'<header class="head">\n{SHELL_LOGO_SVG}\n'
        f'<div class="kicker">{esc(PRODUCT)} | {esc(doc_type)} | version {esc(PLUGIN_VERSION)}</div>\n'
        f"<h1>{esc(title if heading is None else heading)}</h1>\n"
        + (f'<p class="lead">{esc(standfirst)}</p>\n' if standfirst else "")
        +
        f'<p class="status">{esc(status)}</p>\n'
        f'<div class="meta">{meta}</div>\n'
        f"{TEMPLATE_TOOLBAR}\n"
        '<p class="hint print-hint">Folded detail prints with the page. If Print / PDF does nothing here, open this file in your browser.</p>\n'
        "</header>\n"
        '<nav class="toc" aria-label="Sections"><ul id="tocList"></ul></nav>\n'
        f"<main>\n{body}{tail}</main>\n"
        f"<footer><p><strong>How this was produced.</strong> {esc(method)}</p>"
        + (f'<div class="sources"><p><strong>Sources and assumptions.</strong></p>{sources_html}</div>' if sources_html else "")
        +         f"<p>{esc(FOOTER_NOTE)}</p><p>{esc(PRODUCT)} {esc(PLUGIN_VERSION)}</p></footer>\n"
        "</div>\n"
        + "".join(
            f"<script>{script}</script>\n"
            for script in (*TEMPLATE_SCRIPTS, *((SIM_SCRIPT,) if '<div class="sim"' in body else ()))
        )
        + "</body>\n</html>\n"
    )


# --- Assessment and handbook -----------------------------------------------------------

KINDS = {"assessment": "Platform assessment", "handbook": "Use case handbook"}
FIELDS = ("TITLE", "DEPARTMENT", "DATE", "CLASSIFICATION", "SUMMARY", "SOURCES")
SCENARIO_FIELDS = (
    "STATUS", "SCENARIO", "SURFACE", "SCOPE", "DECISION", "EVIDENCE", "READINESS", "COST", "PROMPT", "SUCCESS",
    "GAPS", "NEXT",
)
# The recommended surface is one of these, so the report can count and colour it: (tag colour, chart label).
SURFACES = {
    "Cowork": ("tier", "Cowork"), "Chat/in-app": ("info", "Chat or in-app"), "Studio": ("", "Studio design review"),
    "Escalate": ("blocked", "Escalate"), "Undecided": ("none", "Undecided"),
}
READINESS_ITEMS = ("Owner", "Data", "Access", "Host", "Capability", "Actions", "Destination", "Controls")
# The words the input uses, and the words a reader sees.
READINESS_LABELS = {
    "Owner": "Owner", "Data": "Data", "Access": "Access", "Host": "Tenant", "Capability": "Licence and tools",
    "Actions": "Actions", "Destination": "Save location", "Controls": "Data rules",
}
_STATE = re.compile(r"\b(CONFIRMED|UNKNOWN|BLOCKED)\b")
_STATE_TAGS = {"CONFIRMED": ("Confirmed", ""), "UNKNOWN": ("Unknown", "partial"), "BLOCKED": ("Blocked", "blocked")}
MAX_SCENARIOS = 7
# Characters per field. A report shows the essentials; the conversation holds the rest.
LIMITS = {
    "TITLE": 120, "DEPARTMENT": 100, "DATE": 40, "CLASSIFICATION": 8000, "SUMMARY": 600, "SOURCES": 900,
    "STATUS": 60, "SCENARIO": 60, "SCOPE": 700, "DECISION": 600, "EVIDENCE": 2500, "READINESS": 900,
    "COST": 600, "PROMPT": 1600, "SUCCESS": 400, "GAPS": 300, "SURFACE": 20, "NEXT": 120,
}
# Their first line is the overview cell and the visible line of the card, so it must stand on its own.
FIRST_LINE = {"DECISION": 120, "COST": 120}
DOCUMENT_METHOD = (
    "Rendered offline from the text recorded in the session. This document fetched nothing, ran no workflow "
    "and contacted no tenant. Each statement is only as strong as the evidence marked in its scenario."
)


def _exact(value, keys, path):
    if not isinstance(value, dict):
        raise TypeError(f"{path} must be an object")
    if set(value) != set(keys):
        missing = sorted(set(keys) - set(value))
        extra = sorted(set(value) - set(keys))
        raise ValueError(f"{path} has missing fields {missing} or unknown fields {extra}")
    clean = {key: clean_text(value[key], f"{path}.{key}") for key in keys}
    return clean, _violations(clean, path)


def _violations(fields, path):
    found = []
    for key, text in fields.items():
        if len(text) > LIMITS[key]:
            found.append(f"{path}.{key} is {len(text)} characters; the report allows {LIMITS[key]}")
        if key in FIRST_LINE:
            first = _first_line(text)
            if len(first) > FIRST_LINE[key]:
                found.append(
                    f"{path}.{key} first line is {len(first)} characters; the overview allows {FIRST_LINE[key]}"
                )
            if first.endswith(":"):
                found.append(f"{path}.{key} first line is only a label; state the decision or cost itself")
    return found


def _first_line(text):
    return text.split("\n", 1)[0].strip()


def _pair(left, right):
    """Side by side only when neither panel holds a table; a table needs the full width."""
    if "<table" in left or "<table" in right:
        return f"{left}\n{right}"
    return f'<div class="grid g2">\n{left}\n{right}\n</div>'


def _panel(heading, text):
    return f'<div class="panel"><h4>{esc(heading)}</h4>\n{rich_text(text)}\n</div>'


def _tag(text, tone=""):
    return f'<span class="tag{" " + tone if tone else ""}">{esc(text)}</span>'


def _readiness(text):
    """Read the state of each readiness item from the text: {item: CONFIRMED | UNKNOWN | BLOCKED}.

    A clause ends at a line break or a semicolon. Every readiness item named before the clause's
    first state word takes that state, so "access/host/capability UNKNOWN" marks all three. An item
    with no state word stays out of the result and is shown as not stated, never as confirmed.
    """
    found = {}
    for clause in re.split(r"[;\n]", text):
        state = _STATE.search(clause)
        if not state:
            continue
        head = clause[:state.start()].lower()
        for item in READINESS_ITEMS:
            if re.search(rf"\b{item.lower()}\b", head):
                found.setdefault(item, state[1])
    return found


def _tone(states):
    """One colour for a scenario: blocked, open, confirmed, or not stated at all."""
    if "BLOCKED" in states.values():
        return "blocked"
    if not states:
        return "none"
    if len(states) == len(READINESS_ITEMS) and set(states.values()) == {"CONFIRMED"}:
        return ""
    return "partial"


def _lead(text):
    """First line in bold, the rest as plain blocks: the reader gets the answer before the reasons."""
    first, _, rest = text.partition("\n")
    return f"<p><strong>{esc(first.strip())}</strong></p>" + ("\n" + rich_text(rest) if rest.strip() else "")


def _summary(text):
    """The verdict in bold, then one short point per remaining sentence or line."""
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if len(lines) == 1:
        lines = re.split(r"(?<=[.!?])\s+(?=[A-Z])", lines[0])
    points = "".join(f"<li>{esc(line)}</li>" for line in lines[1:])
    return f'<div class="verdict">\n<p><strong>{esc(lines[0])}</strong></p>' + (f"\n<ul>{points}</ul>" if points else "") + "\n</div>"


def _card(label, big, small):
    return f'<div><span class="label">{esc(label)}</span><strong class="big">{esc(big)}</strong><span class="small">{esc(small)}</span></div>'


def _plural(count, word):
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


@lru_cache(maxsize=1)
def _calculator():
    """Load the credit calculator shipped next to this script; only a FORECAST needs it."""
    path = Path(__file__).resolve().with_name("credit_forecast.py")
    if not path.is_file():
        raise ValueError("credit_forecast.py must sit next to report_kit.py to render a FORECAST")
    spec = importlib.util.spec_from_file_location("credit_forecast", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _forecast(value, path):
    """Run one scenario's calculator input and return the pieces the report shows.

    Money is the point of a forecast before deployment, so an input without a ``price`` key gets
    Microsoft's list price, labelled as such, with the check date of the bands (same guide edition).
    ``"price": null`` keeps the figures in credits only.
    """
    if not isinstance(value, dict):
        raise TypeError(f"{path}.FORECAST must be an object: the calculator input for this scenario")
    data = dict(value)
    bands = data.get("bands")
    if "price" not in data and isinstance(bands, dict) and isinstance(bands.get("checked_on"), str):
        data["price"] = {"use": "published_list", "checked_on": bands["checked_on"]}
    calculator = _calculator()
    try:
        return calculator.embed(calculator.estimate(data))
    except (ValueError, TypeError) as error:
        raise type(error)(f"{path}.FORECAST: {error}") from None


_BASIS_WORDS = {
    "published_band": "Microsoft's published planning figures",
    "measured": "measured pilot runs",
}


def _provenance(found, missing, elsewhere):
    """One plain sentence group under the headline: where the figures come from and what they leave out."""
    if not found:
        return "Worked out before anything runs. Not a quotation or a guarantee."
    sources = sorted({_BASIS_WORDS.get(item["basis"], "the supplied per-run range") for item in found})
    checked = sorted({item["checked_on"] for item in found if item["basis"] == "published_band" and item["checked_on"]})
    text = "Worked out before anything runs, from " + " and ".join(sources)
    if checked:
        text += f" (guide checked {', '.join(checked)}"
        text += "; older than 90 days, check the current guide)" if any(item["stale"] for item in found) else ")"
    text += ". Not a quotation or a guarantee."
    if any(item["list_price"] for item in found):
        text += " List price is Microsoft's pay-as-you-go price, not a Shell rate."
    text += " Licences, connectors and third-party services are not included."
    if missing:
        text += f" {_plural(missing, 'scenario')} {'has' if missing == 1 else 'have'} no forecast yet."
    if elsewhere:
        text += (
            f" {_plural(elsewhere, 'scenario')} that {'fits' if elsewhere == 1 else 'fit'} elsewhere "
            f"{'is' if elsewhere == 1 else 'are'} not in the total."
        )
    return text


def _cost_chart(rows):
    """One bar per forecast scenario on a shared credit scale: what each is expected to cost a month."""
    top = max(float(value) for _link, found in rows for value in found["month_credits"] if value is not None)

    def step(value):
        return int(min(100, max(0, round(float(value) / top * 20) * 5))) if top > 0 else 0

    items = []
    for link, found in rows:
        low, high = found["month_credits"]
        left = min(step(low), 95)
        if high is None:
            fill = f'<span class="fill open l{left} w{100 - left}"></span>'
        else:
            fill = f'<span class="fill l{left} w{min(max(5, step(high) - left), 100 - left)}"></span>'
        detail = f' <span class="small">{esc(found["month_detail"])}</span>' if found["month_detail"] else ""
        items.append(
            f'<li class="expected"><span class="name">{link}</span><span class="track">{fill}</span>'
            f'<span class="val"><strong>{esc(found["month_text"])}</strong>{detail}</span></li>'
        )
    return '<ol class="bars" aria-label="What each scenario could cost a month">' + "".join(items) + "</ol>"


def _scenario(number, item, forecast=None):
    surface_tone, _label = SURFACES[item["SURFACE"]]
    # The card shows two things: the decision and the cost. Reasons, scope and the working are folded.
    decision = f'<div class="panel"><h4>Decision</h4>\n{_lead(item["DECISION"])}\n</div>'
    scope = _panel("What you want to achieve", item["SCOPE"])
    top = f'<p><strong>{esc(_first_line(item["DECISION"]))}</strong></p>\n'
    if forecast:
        # The calculator's figures; any COST text is a note in the fold, never the number.
        top += f'<div class="cost">{forecast["summary"]}</div>'
        notes = rich_text(item["COST"]) if item.get("COST") else ""
        inner = "\n".join(part for part in (forecast["detail"], notes) if part)
        cost = f'<div class="panel cost"><h4>Cost before deployment</h4>\n{inner}\n</div>' if inner else ""
    else:
        top += f'<p class="small"><strong>Cost:</strong> {esc(_first_line(item["COST"]))}</p>'
        cost = f'<div class="panel"><h4>Complexity and cost</h4>\n{_lead(item["COST"])}\n</div>'
    folded = _pair(decision, scope) + ("\n" + cost if cost else "")
    return (
        f'<article id="c{number}">\n'
        f'<div class="case"><h3>{number}. {esc(item["SCENARIO"])}</h3>'
        f'<div class="tags">{_tag(item["SURFACE"], surface_tone)}</div></div>\n'
        '<div class="case-body">\n'
        + top + "\n"
        # Detail on request: closed by default so the card shows the answer, not the working.
        + '<details class="more"><summary>Why, scope, cost range, readiness, evidence and prompt</summary>'
        + '<div class="more-body">\n'
        + folded + "\n"
        + f'<p>{_tag(item["STATUS"], _tone(_readiness(item["READINESS"])) or "info")}</p>\n'
        + _pair(_panel("Readiness and screening", item["READINESS"]), _panel("How you know it worked", item["SUCCESS"]))
        + "\n" + _panel("Evidence and scores", item["EVIDENCE"]) + "\n"
        + f'<div class="prompt"><h4>Your five-element prompt</h4>\n<pre>{esc(item["PROMPT"])}</pre></div>\n'
        "</div></details>\n</div>\n</article>"
    )


def render_document(data):
    """Render an assessment or a handbook as a static, self-contained HTML report."""
    if not isinstance(data, dict):
        raise TypeError("The document must be a JSON object")
    if set(data) != {"kind", "fields", "scenarios"}:
        raise ValueError("The document needs exactly the keys kind, fields and scenarios")
    kind = data["kind"]
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError(f"kind must be one of {sorted(KINDS)}")
    fields, problems = _exact(data["fields"], FIELDS, "fields")
    scenarios = data["scenarios"]
    if not isinstance(scenarios, list) or not 1 <= len(scenarios) <= MAX_SCENARIOS:
        raise ValueError("The document requires one to seven scenarios")
    forecasts, checked = [], []
    for index, item in enumerate(scenarios):
        keys, found = SCENARIO_FIELDS, None
        if isinstance(item, dict) and "FORECAST" in item:
            found = _forecast(item["FORECAST"], f"scenarios[{index}]")
            item = {key: value for key, value in item.items() if key != "FORECAST"}
            if "COST" not in item:  # The calculator states the cost; a COST note is optional beside it.
                keys = tuple(key for key in SCENARIO_FIELDS if key != "COST")
        forecasts.append(found)
        checked.append(_exact(item, keys, f"scenarios[{index}]"))
    scenarios = [item for item, _found in checked]
    problems += [problem for _item, found in checked for problem in found]
    problems += [
        f"scenarios[{index}].SURFACE must be one of {', '.join(SURFACES)}"
        for index, item in enumerate(scenarios) if item["SURFACE"] not in SURFACES
    ]
    if problems:
        raise ValueError(
            "Keep it crisp: state the essentials and leave the detail in the conversation. "
            + "; ".join(problems)
        )
    total = len(scenarios)
    states = [_readiness(item["READINESS"]) for item in scenarios]
    counts = {surface: sum(item["SURFACE"] == surface for item in scenarios) for surface in SURFACES}
    confirmed = sum(list(found.values()).count("CONFIRMED") for found in states)
    others = ", ".join(f"{SURFACES[surface][1]} {count}" for surface, count in counts.items() if count and surface != "Cowork")

    def link(index, item):
        return f'<a href="#c{index + 1}">{esc(item["SCENARIO"])}</a>'

    # The report answers one question first: what will this cost, before anything is deployed.
    priced = [index for index in range(total) if forecasts[index] and forecasts[index]["month_credits"]]
    missing = total - len(priced)
    # Only Cowork candidates are budgeted. A scenario that fits elsewhere keeps its own figure (what
    # the task would cost as a Cowork task) but never enters the total.
    summed = [index for index in priced if scenarios[index]["SURFACE"] == "Cowork"]
    elsewhere = len(priced) - len(summed)
    combined = None
    if summed:
        combined = _calculator().combine([forecasts[index] for index in summed])
        at_list = " (list price)" if combined["list_price"] else ""
        scope = (
            "1 Cowork scenario" if len(summed) == 1
            else f"{len(summed)} Cowork scenarios added up, assuming they share no runs"
        )
        year_scope = "12 months of runs" + (" plus one-time set-up" if combined["once"] else "")
        cost_cards = (
            _card(f"Plan for, each month{at_list}", combined["month_text"], "; ".join(filter(None, (combined["month_detail"], scope))))
            + _card("First year", combined["year_text"], "; ".join(filter(None, (combined["year_detail"], year_scope))))
        )
    elif priced:
        cost_cards = _card(
            "Cowork budget", "None",
            "No Cowork candidate has a forecast. The figures per scenario show what each task would cost as a Cowork task.",
        )
    else:
        cost_cards = _card(
            "Cost forecast", "Not yet",
            "No scenario has its task size, users and runs per month yet. Add them to get a figure.",
        )
    in_short = (
        _summary(fields["SUMMARY"])
        + '\n<div class="answer">'
        + cost_cards
        + _card("Cowork candidates", f"{counts['Cowork']} of {total}", f"Elsewhere: {others}" if others else "No other surface chosen")
        + "</div>"
    )
    if len(priced) > 1:
        in_short += f"\n<h3>Cost a month, per scenario</h3>\n{_cost_chart([(link(index, scenarios[index]), forecasts[index]) for index in priced])}"
    in_short += f'\n<p class="small">{esc(_provenance([forecasts[index] for index in priced], missing, elsewhere))}</p>'

    def task_cell(found):
        if not found or not found["size"]:
            return "Not sized"
        if not found["runs"]:
            return f"{found['size']} task; runs not given"
        return f"{found['size']} task, {found['runs']} runs a month" + ("" if found["volume_confirmed"] else " (assumed)")

    def cost_cell(index, item):
        found = forecasts[index]
        if found and found["month_credits"]:
            notes = [found["month_detail"]] + (["as a Cowork task; not in the total"] if index not in summed else [])
            detail = "".join(f'<br><span class="small">{esc(note)}</span>' for note in notes if note)
            return f'<strong>{esc(found["month_text"])}</strong>{detail}'
        return esc(found["headline"] if found else _first_line(item["COST"]))

    rows = "".join(
        f'<tr><td>{link(index, item)}</td><td class="nowrap">{_tag(item["SURFACE"], SURFACES[item["SURFACE"]][0])}</td>'
        f'<td>{esc(_first_line(item["DECISION"]))}</td><td>{esc(task_cell(forecasts[index]))}</td>'
        f"<td>{cost_cell(index, item)}</td></tr>"
        for index, item in enumerate(scenarios)
    )
    findings = (
        '<div class="table-wrap overview"><table><thead><tr><th>Scenario</th><th>Where it fits</th>'
        f"<th>Decision</th><th>Task and volume</th><th>Cost a month</th></tr></thead><tbody>{rows}</tbody></table></div>"
    )

    # What could change the cost: the expected month against the two ways it grows.
    if priced:
        moves = "".join(
            f"<tr><td>{link(index, scenarios[index])}</td>"
            + "".join(
                f'<td class="nowrap">{esc(forecasts[index]["what_if"].get(key, absent))}</td>'
                for key, absent in (("expected", "-"), ("retries", "No retries allowed"), ("heavier", "Already the largest size"))
            )
            + f'<td class="nowrap">{_tag("Confirmed") if forecasts[index]["volume_confirmed"] else _tag("Assumed", "partial")}</td></tr>'
            for index in priced
        )
        changes = (
            '<p class="sub sim-static">Each month, per scenario. The figure moves with how often runs retry, how big the task '
            "really is, and how many runs there are. Three measured pilot runs replace the estimate with a measured range.</p>\n"
            '<div class="table-wrap overview sim-static"><table><thead><tr><th>Scenario</th><th>Expected</th>'
            "<th>If every run retries</th><th>If the task is one size bigger</th><th>Users and runs</th></tr></thead>"
            f"<tbody>{moves}</tbody></table></div>"
        )

        def slider(name, label, low, high, value, shown, exact=None):
            keep = f' data-x="{esc(exact)}"' if exact is not None else ""
            return (
                f"<label>{esc(label)} <output>{esc(shown)}</output>"
                f'<input type="range" name="{name}" min="{low}" max="{high}" step="1" value="{value}"{keep}></label>'
            )

        panels = []
        for index in priced:
            found = forecasts[index]
            sim = found["sim"]
            if not sim:
                continue
            month = found["cost"]["month"] if found["cost"] else found["month_credits"]
            runs = float(sim["runs"])
            start = max(1, math.ceil(runs))
            in_total = ' data-sum="1"' if index in summed else ""
            panels.append((index, sim, (
                f'<div class="sim" data-b="{esc(sim["bands"])}"{in_total} '
                f'data-rate="{esc(sim["rate"])}" data-cur="{esc(sim["cur"])}" data-max="{float(month[1] or month[0]) * 4:.6g}">'
                f"<h4>{link(index, scenarios[index])}</h4>\n"
                '<div class="sim-in">'
                + slider("people", "People", 1, max(50, sim["users"] * 4), sim["users"], sim["users"], sim["users"])
                + slider("runs", "Runs each, a month", 1, max(40, start * 4), start, sim["runs_text"], sim["runs"])
                + slider("size", "Task size", 0, 2, sim["tier"], found["size"])
                + slider("retries", "Retries per run", 0, 3, 0, 0)
                + '</div>\n<div class="sim-out"><div class="track"><span class="fill"></span></div>'
                f'<p><strong class="sim-month">{esc(found["month_text"])}</strong> a month &#183; '
                f'<span class="sim-year">{esc(found["what_if"]["year"])}</span> for 12 months of runs</p></div></div>'
            )))
        if panels:
            # The total follows the sliders only when every budgeted scenario has sliders and one price.
            budgeted = [sim for index, sim, _markup in panels if index in summed]
            prices = {(sim["rate"], sim["cur"]) for sim in budgeted}
            together = ""
            if len(budgeted) > 1 and len(budgeted) == len(summed) and len(prices) == 1:
                together = (
                    '\n<div class="sim-sum"><span class="label">Cowork scenarios together</span>'
                    f'<p><span class="sim-total" data-cur="{esc(budgeted[0]["cur"] if budgeted[0]["rate"] else "")}">'
                    f'{esc(combined["month_text"])} a month, {esc(combined["runs_year_text"])} for 12 months of runs</span></p></div>'
                )
            changes += (
                '\n<div class="sim-wrap">\n<p class="sub">Move a slider to see what the month and the year would cost. '
                "Another task size uses Microsoft's published range for that size, plus any planning added to every run. "
                "One-time set-up is not in the slider figures. The printed report keeps the calculated figures.</p>\n"
                + "\n".join(markup for _index, _sim, markup in panels) + together + "\n</div>"
            )
    else:
        changes = (
            '<p class="sub">Nothing to compare yet. A forecast needs four facts about the task (deliverables, actions, '
            "systems and history covered) and the number of users and runs per month.</p>"
        )

    actions = '<ol class="actions">' + "".join(
        f'<li><div><strong>{esc(item["NEXT"])}</strong>'
        f'<p class="small">{link(index, item)} &#183; Owner: not assigned</p></div></li>'
        for index, item in enumerate(scenarios)
    ) + "</ol>"
    # Readiness is recorded, not the subject: one closed fold, in plain words.
    matrix = "".join(
        f"<tr><td>{link(index, item)}</td>"
        + "".join(
            f"<td>{_tag(*_STATE_TAGS[found[name]]) if name in found else _tag('Not stated', 'none')}</td>"
            for name in READINESS_ITEMS
        )
        + f"<td>{rich_text(item['GAPS'])}</td></tr>"
        for index, (item, found) in enumerate(zip(scenarios, states))
    )
    actions += (
        '\n<details class="more"><summary>Before anything runs: '
        f"{confirmed} of {total * len(READINESS_ITEMS)} readiness checks confirmed</summary>"
        '<div class="more-body">\n<p class="small">A cost forecast is not permission to run. Per scenario the owner '
        "confirms eight things first: who owns it, which data, existing access, which tenant, licence and tools, "
        "which actions, where output is saved, and the data rules.</p>\n"
        '<div class="table-wrap overview matrix"><table><thead><tr><th>Scenario</th>'
        + "".join(f"<th>{esc(READINESS_LABELS[name])}</th>" for name in READINESS_ITEMS)
        + f"<th>To confirm</th></tr></thead><tbody>{matrix}</tbody></table></div>\n</div></details>"
    )
    sections = [
        ("In short", "In short", in_short),
        ("Cost per scenario", "Cost per scenario", findings),
        ("What could change it", "What could change the cost", changes),
        ("Scenarios", "Scenarios", "\n".join(
            _scenario(number, item, forecasts[number - 1]) for number, item in enumerate(scenarios, 1)
        )),
        ("Next actions", "Next actions", actions),
    ]
    return page(
        title=fields["TITLE"],
        doc_type=KINDS[kind],
        classification=fields["CLASSIFICATION"],
        facts=(
            ("Department", fields["DEPARTMENT"]),
            ("Date", fields["DATE"]),
            ("Scenarios", str(total)),
        ),
        sections=sections,
        method=DOCUMENT_METHOD,
        sources_html=rich_text(fields["SOURCES"]),
    )


# --- CLI -------------------------------------------------------------------------------


def _reject_constant(_value):
    raise ValueError("JSON must not contain NaN or Infinity")


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON must not contain duplicate object keys")
        result[key] = value
    return result


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    if args:
        print("usage: report_kit.py < document.json > report.html", file=sys.stderr)
        return 2
    try:
        raw = sys.stdin.buffer.read(4_000_001).decode("utf-8-sig")
        if len(raw) > 1_000_000:
            raise ValueError("JSON input exceeds 1000000 characters")
        document = render_document(
            json.loads(raw, parse_constant=_reject_constant, object_pairs_hook=_unique_pairs)
        )
    except RecursionError:
        print("REPORT ERROR: JSON input is nested too deeply", file=sys.stderr)
        return 2
    except (ValueError, TypeError) as error:
        print(f"REPORT ERROR: {error}", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(document.encode("utf-8"))  # The page declares UTF-8 whatever the console uses.
    return 0


if __name__ == "__main__":
    sys.exit(main())
