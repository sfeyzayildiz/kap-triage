"""Shared design tokens and base styles for the local panel and the synthetic demo.

Pure strings, no imports: the demo wheel may include this file without pulling in any data access code.
Variable names stay compatible with kap_triage.web.reliability.CSS (--surface, --q, --tint-*).
Contrast: --ink, --muted, --accent, --amber and --red meet WCAG AA (4.5:1) on --bg and --surface in both themes.
"""

LIGHT_TOKENS = (
    '--bg:#f6f7f9;--surface:#fff;--surface-2:#f2f3f5;--ink:#111318;--muted:#565c66;--line:#e2e4e8;'
    '--line-2:#c9cdd4;--accent:#047857;--on-accent:#fff;--q:#e6f3ed;--amber:#9a5706;--red:#b42318;'
    '--green:#047857;--tint-red:#fdf0ef;--tint-green:#ebf6f0;--tint-amber:#fdf5e7;--shadow:none;color-scheme:light'
)

DARK_TOKENS = (
    '--bg:#050506;--surface:#0f1115;--surface-2:#151820;--ink:#f3f4f6;--muted:#9aa0aa;--line:#22262d;'
    '--line-2:#363b45;--accent:#34d399;--on-accent:#04140d;--q:#0e261c;--amber:#f2b34c;--red:#f87171;'
    '--green:#34d399;--tint-red:#2a1415;--tint-green:#0d2018;--tint-amber:#281e0d;--shadow:none;color-scheme:dark'
)

TOKENS_CSS = f':root{{{LIGHT_TOKENS}}}:root[data-theme=dark]{{{DARK_TOKENS}}}'

# Compact base: 13.5px root, 8px radius, one accent colour. Component styles stay with each surface.
BASE_CSS = """
html{font-size:13.5px}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);line-height:1.47;overflow-wrap:anywhere;
font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Inter","Segoe UI",system-ui,sans-serif;
font-variant-numeric:tabular-nums;-webkit-font-smoothing:antialiased}
a{color:var(--accent);text-underline-offset:.18em}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
mark{background:var(--q);color:var(--ink);padding:0 3px;border-radius:3px;font-weight:650}
header.top{position:sticky;top:0;z-index:20;background:var(--surface);border-bottom:1px solid var(--line)}
.topin{max-width:1320px;margin:0 auto;padding-inline:clamp(12px,2.4vw,22px)}
.masthead{min-height:46px;display:flex;align-items:center;justify-content:space-between;gap:12px}
.brand{display:flex;align-items:center;gap:9px;color:var(--ink);text-decoration:none;min-width:0}
.brand-mark{width:26px;height:26px;border-radius:7px;background:var(--ink);color:var(--surface);
display:grid;place-items:center;font:800 .82rem/1 ui-monospace,SFMono-Regular,Menlo,monospace;flex:none}
.brand b{font-size:1.02rem;font-weight:720;letter-spacing:-.015em;white-space:nowrap}
.brand small{color:var(--muted);font-size:.74rem;font-weight:600;letter-spacing:.06em;text-transform:uppercase}
.top-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;justify-content:flex-end}
.env-pill{display:inline-flex;align-items:center;gap:6px;font-size:.76rem;font-weight:650;padding:3px 9px;
border-radius:999px;border:1px solid var(--line-2);color:var(--ink);background:var(--surface-2);white-space:nowrap}
.env-pill i{width:7px;height:7px;border-radius:50%;background:var(--amber);display:block}
.env-pill.real i{background:var(--accent)}
.theme-form{margin:0}
.theme-btn{padding:4px 10px;border:1px solid var(--line-2);border-radius:7px;background:var(--surface);
color:var(--ink);font:600 .8rem inherit;cursor:pointer}
.theme-btn:hover{border-color:var(--ink)}
.app-shell{max-width:1320px;margin:0 auto;padding-inline:clamp(12px,2.4vw,22px);display:grid;
grid-template-columns:196px minmax(0,1fr);gap:22px;align-items:start}
.side-nav{position:sticky;top:58px;padding-top:16px}
nav.main-nav{display:flex;flex-direction:column;gap:1px}
nav.main-nav .nav-group{font-size:.7rem;font-weight:700;letter-spacing:.1em;text-transform:uppercase;
color:var(--muted);padding:12px 9px 4px}
nav.main-nav .nav-group:first-child{padding-top:0}
nav.main-nav a{display:block;color:var(--muted);text-decoration:none;font-size:.92rem;font-weight:560;
padding:6px 9px;border-radius:7px;white-space:nowrap}
nav.main-nav a:hover{background:var(--surface-2);color:var(--ink)}
nav.main-nav a.active{background:var(--surface);color:var(--ink);font-weight:680;
box-shadow:inset 2px 0 0 var(--accent),0 0 0 1px var(--line)}
main{min-width:0;padding-block:16px 40px}
footer.foot{max-width:1320px;margin:0 auto;padding:14px clamp(12px,2.4vw,22px) 26px;border-top:1px solid var(--line);
display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 18px;font-size:.8rem;color:var(--muted)}
h1{font-size:1.55rem;line-height:1.2;letter-spacing:-.025em;margin:0 0 4px;font-weight:720}
h2{font-size:1.13rem;line-height:1.3;letter-spacing:-.015em;margin:16px 0 6px;font-weight:680}
h3{font-size:1rem;margin:8px 0 5px;font-weight:660}
.page-head{display:flex;align-items:flex-end;justify-content:space-between;gap:10px 16px;flex-wrap:wrap;margin:0 0 12px}
.page-head p{margin:0;color:var(--muted);font-size:.93rem;max-width:72ch}
.eyebrow{font-size:.72rem;font-weight:700;letter-spacing:.09em;text-transform:uppercase;color:var(--muted);margin:0 0 3px}
.muted{color:var(--muted)}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
.pill{display:inline-block;font-size:.76rem;font-weight:650;padding:1px 8px;border-radius:999px;border:1px solid var(--line-2);
color:var(--ink);background:var(--surface);white-space:nowrap}
.pill.red{color:var(--red);border-color:var(--red);background:var(--tint-red)}
.pill.amber{color:var(--amber);border-color:var(--amber);background:var(--tint-amber)}
.pill.green{color:var(--green);border-color:var(--green);background:var(--tint-green)}
.tiles-row{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:0 0 12px}
.tile-mini{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:8px 11px;min-width:0}
.tile-mini small,.tile-mini span{display:block;color:var(--muted);font-size:.8rem}
.tile-mini strong{display:block;font-size:1.45rem;line-height:1.2;font-weight:700;letter-spacing:-.02em}
.tile-mini.red strong{color:var(--red)}.tile-mini.amber strong{color:var(--amber)}
table.grid{width:100%;border-collapse:collapse;font-size:.92rem}
table.grid th{font-size:.72rem;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);
text-align:left;padding:7px 8px;border-bottom:1px solid var(--line-2);white-space:nowrap;background:var(--surface)}
table.grid td{padding:8px;border-bottom:1px solid var(--line);vertical-align:top}
table.grid tr:last-child td{border-bottom:0}
table.grid td.n,table.grid th.n{text-align:right;white-space:nowrap}
.drawer{display:none}
.drawer:target{display:flex;position:fixed;inset:0;z-index:60;justify-content:flex-end;background:#0007}
.drawer-panel{width:min(520px,96vw);height:100%;overflow-y:auto;background:var(--surface);color:var(--ink);
border-left:1px solid var(--line-2);padding:14px 18px 26px}
.drawer-head{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;
padding-bottom:10px;margin-bottom:10px;border-bottom:1px solid var(--line)}
.drawer-head h2{margin:2px 0 0}
.drawer-close{font-weight:650;text-decoration:none;border:1px solid var(--line-2);border-radius:7px;padding:3px 9px;
color:var(--ink);white-space:nowrap}
.drawer-backdrop{flex:1;display:block}
@media (max-width:960px){.app-shell{display:block}.side-nav{position:static;padding-top:8px}
nav.main-nav{flex-direction:row;flex-wrap:wrap;gap:3px}nav.main-nav .nav-group{display:none}
nav.main-nav a{padding:4px 8px;font-size:.85rem;border:1px solid var(--line)}
nav.main-nav a.active{box-shadow:inset 0 -2px 0 var(--accent)}.tiles-row{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:640px){.brand small{display:none}.env-pill{font-size:.7rem}h1{font-size:1.32rem}}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
"""

CSS = TOKENS_CSS + BASE_CSS
