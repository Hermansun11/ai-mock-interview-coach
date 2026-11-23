"""Shared presentation primitives for the Streamlit product."""

from html import escape

import streamlit as st


TOKENS = {
    "paper": "#f3f3f8", "surface": "#ffffff", "ink": "#251e35", "secondary": "#625b72",
    "line": "#e3dfea", "accent": "#553ec5", "accent-soft": "#efebff",
    "stage": "#231d38", "play": "#c5b4ff", "listen": "#a9ddc5",
    "success": "#17624d", "success-soft": "#e7f4ee",
    "wait": "#805315", "wait-soft": "#faf0dc", "danger": "#a43949", "danger-soft": "#faecef",
    "font": '"Avenir Next","Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",system-ui,sans-serif',
}
VOICE_TOKENS = {name: TOKENS[name] for name in (
    "ink", "secondary", "line", "surface", "stage", "accent", "play", "listen",
    "success", "wait", "danger", "font",
)}
VOICE_TOKENS["soft"] = TOKENS["paper"]


def css_tokens(tokens: dict[str, str], prefix: str = "") -> str:
    return ";".join(f"--{prefix}{name}:{value}" for name, value in tokens.items())


CSS = """
.stApp, [data-testid="stAppHeader"] { background:var(--mm-paper); color:var(--mm-ink); }
.stApp [data-testid="stMain"] { scroll-padding-top:68px; }
.stApp :is(h1,h2,h3,h4,p,li,button,input,textarea,summary) { font-family:var(--mm-font); }
.stApp :is(h1,h2,h3,h4) { color:var(--mm-ink); letter-spacing:-.015em; overflow-wrap:anywhere; }
.stApp :is(p,li,summary) { overflow-wrap:anywhere; }
[data-testid="stMainBlockContainer"] { max-width:1160px; padding:3.2rem 2rem 3rem; }
.mm-heading { padding:18px 0 14px; }
.mm-heading h1, .interview-room-heading h1 {
  margin:0; padding:0; font-size:clamp(30px,4vw,42px); font-weight:700; line-height:1.16;
  text-wrap:balance;
}
.mm-heading p, .interview-room-heading > p, .interview-room-heading > span {
  color:var(--mm-secondary); margin:8px 0 0; max-width:66ch; line-height:1.6;
}
.interview-room-heading { font-family:var(--mm-font); padding:12px 0 8px; }
.interview-room-heading h1 { margin:4px 0 10px; }
.interview-room-heading > p, .interview-room-heading > span { font-size:14px; }
.mm-section { margin:0 0 2px; }
.mm-section h2 { margin:0; padding:0; font-size:clamp(20px,2.3vw,24px); line-height:1.28; font-weight:700; }
.mm-section p { color:var(--mm-secondary); margin:6px 0 0; line-height:1.6; }
.mm-brand { display:flex; align-items:center; gap:9px; line-height:1; font-family:var(--mm-font); color:var(--mm-ink); }
.mm-brand strong { font-size:19px; letter-spacing:-.035em; }
.mm-brand-mark i { width:2px; height:9px; background:currentColor; border-radius:2px; }
.mm-brand-mark i:nth-child(2n) { height:15px; }
.mm-brand-mark i:nth-child(3) { height:20px; }
.mm-brand-mark { width:35px; height:35px; display:flex; align-items:center; justify-content:center; gap:2px; background:var(--mm-stage); color:var(--mm-listen); border-radius:9px; flex:none; }
.st-key-product_nav { border-bottom:1px solid var(--mm-line); padding:0 0 10px; }
.st-key-product_nav [role="radiogroup"] { flex-wrap:wrap; gap:4px; }
.st-key-product_nav [role="radiogroup"] label,
.st-key-practice_options [role="radiogroup"] label,
.st-key-answer_options [role="radiogroup"] label {
  min-height:44px; margin:0; padding:6px 11px; border:1px solid transparent; border-radius:9px;
}
.st-key-product_nav [role="radiogroup"] label:has(input:checked),
.st-key-practice_options [role="radiogroup"] label:has(input:checked),
.st-key-answer_options [role="radiogroup"] label:has(input:checked) {
  background:var(--mm-accent-soft); border-color:var(--mm-line); color:var(--mm-accent);
}
.st-key-product_nav [role="radiogroup"] label :is(div,p) { color:inherit; }
.stApp :is(label,button,a,input,textarea,summary):focus-visible,
.stApp label:has(input:focus-visible) {
  outline:2px solid var(--mm-accent); outline-offset:2px;
}
.stApp [data-testid="stCaptionContainer"] { opacity:1; }
.stApp [data-testid="stCaptionContainer"] p { color:var(--mm-secondary); font-size:.875rem; line-height:1.5; }
.stApp :is([data-testid="stTextInput"], [data-testid="stTextArea"]) [data-baseweb] {
  border-radius:9px;
}
.stApp :is(input, textarea) { color:var(--mm-ink); }
.stApp [data-testid="stTextInput"] input { min-height:42px; }
.stApp :is([data-testid="stButton"],[data-testid="stDownloadButton"],[data-testid="stLinkButton"],[data-testid="stFormSubmitButton"]) :is(button,a) {
  min-height:44px; max-width:100%; white-space:normal; border-radius:9px; box-shadow:none;
  font-size:15px; line-height:22px; font-weight:650; padding:10px 16px;
}
.stApp :is([data-testid="stButton"],[data-testid="stDownloadButton"],[data-testid="stLinkButton"],[data-testid="stFormSubmitButton"]) :is(button,a) p {
  font-size:15px; line-height:22px; font-weight:650; margin:0;
}
.stApp :is([data-testid="stButton"],[data-testid="stDownloadButton"],[data-testid="stLinkButton"],[data-testid="stFormSubmitButton"]) :is(button,a):not(:disabled) { cursor:pointer; }
.stApp :is(button,a)[kind="primary"] { background:var(--mm-accent); color:white; border-color:var(--mm-accent); }
.stApp :is(button,a)[kind="primary"]:hover:not(:disabled) { background:#44309f; border-color:#44309f; color:white; }
.stApp button[kind="secondary"] { background:var(--mm-surface); color:var(--mm-accent); border-color:var(--mm-accent); }
.stApp button[kind="secondary"]:hover:not(:disabled) { color:var(--mm-accent); border-color:var(--mm-accent); background:var(--mm-accent-soft); }
.stApp :is([data-testid="stButton"],[data-testid="stDownloadButton"],[data-testid="stLinkButton"],[data-testid="stFormSubmitButton"]) :is(button,a):focus-visible {
  outline:3px solid #a99ae8; outline-offset:3px;
}
.stApp .st-key-profile_remove button { color:var(--mm-danger); border-color:var(--mm-danger); }
.stApp .st-key-profile_remove button:hover:not(:disabled) { color:var(--mm-danger); border-color:var(--mm-danger); background:var(--mm-danger-soft); }
.stApp [data-testid="stFileUploaderDropzone"] { border:1px dashed #8c7cab; background:var(--mm-paper); border-radius:11px; padding:14px; }
.stApp [data-testid="stFileUploaderDropzone"] button { min-height:44px; }
.stApp :is([data-testid="stExpander"],[data-testid="stAlert"]) { border-radius:11px; }
.stApp [data-testid="stExpander"] details { background:var(--mm-surface); border-color:var(--mm-line); border-radius:11px; }
.stApp [data-testid="stExpander"] summary { min-height:48px; padding:11px 14px; }
.stApp [data-testid="stExpander"] summary > span { min-width:0; }
.stApp [data-testid="stVerticalBlockBorderWrapper"] { border-color:var(--mm-line); }
.stApp :is(.st-key-resume_panel, .st-key-role_panel) {
  background:var(--mm-surface); border-radius:12px; border-color:var(--mm-line);
}
.stApp hr { border-color:var(--mm-line); margin:14px 0; }
.stApp ol.mm-steps { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:10px; padding:0; margin:0 0 10px; list-style:none; }
.mm-steps li { border-top:3px solid var(--mm-line); padding:9px 2px 0; color:var(--mm-secondary); font-size:14px; font-weight:550; }
.mm-steps li[aria-current] { border-color:var(--mm-accent); color:var(--mm-accent); font-weight:700; }
.mm-steps li.is-done { border-color:var(--mm-success); }
.mm-steps span { padding-right:6px; font-variant-numeric:tabular-nums; }
.mm-profile { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px; padding:16px 20px; border:1px solid var(--mm-line); border-radius:12px; background:var(--mm-surface); margin:0; }
.mm-profile dt { color:var(--mm-secondary); font-size:14px; }
.mm-profile dd { margin:2px 0 0; font-weight:700; overflow-wrap:anywhere; }
.mm-callout { background:var(--mm-surface); border-left:3px solid var(--mm-accent); padding:13px 16px; color:var(--mm-ink); white-space:pre-wrap; overflow-wrap:anywhere; }
.mm-privacy { color:var(--mm-secondary); padding-top:15px; border-top:1px solid var(--mm-line); font-size:14px; }
.mm-status { display:inline-block; border-radius:5px; padding:3px 8px; font-size:13px; font-weight:650; line-height:1.4; white-space:normal; background:var(--mm-paper); color:var(--mm-secondary); }
.mm-status.complete { background:var(--mm-success-soft); color:var(--mm-success); }
.mm-status.partial { background:var(--mm-wait-soft); color:var(--mm-wait); }
.mm-session { display:flex; gap:8px 14px; flex-wrap:wrap; align-items:center; margin-bottom:4px; color:var(--mm-secondary); font-size:14px; }
.stApp ol.mm-turns { margin:0; padding:0; list-style:none; border-top:1px solid var(--mm-line); }
.mm-turns li { padding:10px 0; border-bottom:1px solid var(--mm-line); }
.mm-turns li.candidate { padding-inline-start:14px; }
.mm-turns li.candidate b { color:var(--mm-accent); }
.mm-turns p { white-space:pre-wrap; margin:3px 0 0; max-width:72ch; }
.mm-turns header { display:flex; align-items:baseline; gap:8px; flex-wrap:wrap; }
.mm-turns time { margin-inline-start:auto; color:var(--mm-secondary); font-size:13px; }
.mm-report { font-family:var(--mm-font); color:var(--mm-ink); line-height:1.6; }
.mm-report p { margin:0; }
.mm-report h2 { font-size:clamp(21px,2.4vw,27px); line-height:1.25; margin:0 0 12px; padding:0; }
.mm-report h3 { font-size:17px; line-height:1.35; margin:0 0 5px; padding:0; }
.mm-report > section { margin:22px 0; }
.mm-report-head { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,2fr); border-radius:14px; overflow:hidden; background:var(--mm-surface); border:1px solid var(--mm-line); }
.mm-report-score { padding:22px; background:var(--mm-stage); color:white; }
.mm-report-score > span { display:block; font-size:14px; color:var(--mm-play); }
.mm-report-score strong { font-size:clamp(26px,5.1vw,48px); line-height:1.2; font-variant-numeric:tabular-nums; }
.mm-report-score small { padding-left:4px; font-size:15px; color:var(--mm-play); }
.mm-report-summary { padding:22px; }
.mm-report-summary p, .mm-answer p, .mm-recommendations li { white-space:pre-wrap; overflow-wrap:anywhere; max-width:72ch; }
.mm-report .mm-note { color:var(--mm-secondary); font-size:14px; margin:8px 0 0; }
.stApp ul.mm-dimensions { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:8px; margin:0; padding:0; list-style:none; }
.mm-dimensions li { border-top:2px solid #c2bacf; background:var(--mm-surface); padding:10px 12px; min-width:0; }
.mm-dimensions strong { display:block; margin-top:6px; font-variant-numeric:tabular-nums; font-size:17px; }
.mm-report details { background:var(--mm-surface); border:1px solid var(--mm-line); border-radius:11px; margin:7px 0; }
.mm-report summary { padding:12px 14px; min-height:48px; cursor:pointer; }
.mm-report summary::marker { color:var(--mm-accent); }
.mm-report summary strong { margin-inline-end:7px; }
.mm-answer { padding:8px 16px 16px; }
.mm-answer-voice, .mm-dimension-quote { margin:8px 0 14px; padding:10px 12px; border-left:3px solid var(--mm-accent); background:var(--mm-accent-soft); }
.mm-answer-voice h3, .mm-dimension-quote b { color:var(--mm-accent); }
.mm-dimension-quote { border-color:#9c80ca; background:var(--mm-paper); }
.mm-answer .mm-dimension { border-top:1px solid var(--mm-line); padding:12px 0; margin:3px 0; }
.mm-answer .mm-dimension > p { margin:3px 0; }
.mm-answer .mm-dimension .mm-suggestion { margin-top:8px; }
.mm-recommendations { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px; }
.mm-recommendations + div { margin-top:12px; }
.mm-recommendations ul, .mm-report ol { padding-inline-start:20px; margin:2px 0; }
.mm-star { margin:8px 0 0; display:grid; grid-template-columns:max-content minmax(0,1fr); column-gap:12px; row-gap:4px; }
.mm-star dt { color:var(--mm-secondary); font-weight:650; }
.mm-star dd { margin:0; overflow-wrap:anywhere; }
@media (max-width:760px) {
  [data-testid="stMainBlockContainer"] { padding:3rem 1rem 2.4rem; }
  .mm-heading { padding:8px 0 10px; }
  .mm-steps { gap:6px; }
  .st-key-product_nav [data-testid="stHorizontalBlock"] {
    display:grid; grid-template-columns:auto minmax(0,1fr); gap:4px 10px;
  }
  .st-key-product_nav [data-testid="stColumn"] { width:auto !important; min-width:0 !important; }
  .st-key-product_nav [data-testid="stColumn"]:last-child { grid-column:1/-1; }
  .st-key-product_nav [role="radiogroup"] { gap:1px; }
  .st-key-product_nav [role="radiogroup"] label { padding-inline:7px; }
  .st-key-product_nav [role="radiogroup"] label p { font-size:14px; }
  .mm-report-head, .mm-recommendations { grid-template-columns:1fr; }
  .mm-report-summary, .mm-report-score { padding:16px; }
  .stApp ul.mm-dimensions { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .mm-answer { padding-inline:11px; }
}
@media (prefers-reduced-motion:reduce) {
  .stApp :is(button,summary) { transition:none !important; }
}
"""


def apply_styles() -> None:
    st.html(f"<style>:root{{{css_tokens(TOKENS, 'mm-')}}}{CSS}</style>")


def text(value: object) -> str:
    return escape(str(value), quote=True)


def heading(title: str, subtitle: str = "") -> None:
    copy = f"<p>{text(subtitle)}</p>" if subtitle else ""
    st.html(f'<header class="mm-heading"><h1>{text(title)}</h1>{copy}</header>')


def section(title: str, subtitle: str = "") -> None:
    copy = f"<p>{text(subtitle)}</p>" if subtitle else ""
    st.html(f'<header class="mm-section"><h2>{text(title)}</h2>{copy}</header>')


def steps(labels: tuple[str, ...], current: int) -> None:
    items = []
    for number, label in enumerate(labels, 1):
        marker = ' aria-current="step"' if number == current else ' class="is-done"' if number < current else ""
        items.append(f'<li{marker}><span>{number:02}</span>{text(label)}</li>')
    st.html(f'<ol class="mm-steps">{"".join(items)}</ol>')


def brand() -> None:
    st.html(
        '<div class="mm-brand"><span class="mm-brand-mark" aria-hidden="true">'
        '<i></i><i></i><i></i><i></i><i></i></span><strong>MockMate</strong></div>'
    )
