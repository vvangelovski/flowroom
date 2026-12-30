"""Build a self-contained, searchable manual from the tested sources."""

import re
from html import escape
from pathlib import Path

import markdown

root = Path(__file__).parent
pages = [
    root / "README.md",
    *sorted((root / "docs").glob("*.md")),
    root / "SECURITY.md",
    root / "CONTRIBUTING.md",
    root / "LICENSE",
]
nav = []
articles = []
for i, page in enumerate(pages):
    raw = page.read_text()
    if page.name == "README.md":
        raw = re.sub(r"<img [^>]+>", "", raw)
        raw = raw.replace("[Quick start](#quick-start) · ", "")
        raw = raw.replace(
            "and the [offline handbook](flowroom-handbook.html)", "and the offline handbook"
        )
    if page.name == "LICENSE":
        raw = "# " + raw
    title = raw.splitlines()[0][2:]
    nav.append(f'<a href="#p{i}">{i:02} · {escape(title)}</a>')
    for j, item in enumerate(pages):
        raw = raw.replace("](" + item.relative_to(root).as_posix() + ")", f"](#p{j})")
        if item.parent == page.parent:
            raw = raw.replace("](" + item.name + ")", f"](#p{j})")
    content = []
    for section in re.split(r"(?=^## )", raw, flags=re.M):
        body = markdown.markdown(section, extensions=["tables", "fenced_code", "sane_lists"])
        content.append(
            "<section>"
            + body.replace("<table>", '<div class="scroll"><table>').replace(
                "</table>", "</table></div>"
            )
            + "</section>"
        )
    articles.append(f'<article id="p{i}">' + "".join(content) + "</article>")
html = (
    """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Flowroom · Field guide</title>
<style>
*{box-sizing:border-box}body{margin:0;display:grid;grid-template-columns:290px minmax(0,1fr);color:#172e43;background:#fafcfd;font:16px/1.65 system-ui}aside{padding:28px 22px;background:#152d43;position:sticky;top:0;height:100vh;color:white;overflow:auto}aside strong{font-size:24px;letter-spacing:-1px}aside p{color:#9de9cf;font-size:14px}input{padding:10px;border:0;border-radius:6px;font:inherit;width:100%}nav a{display:block;color:#f1f8fe;padding:8px 0;font-size:14px;text-decoration:none}nav a:hover,nav a:focus{color:#87edce;text-decoration:underline}main{width:min(100%,940px);margin:auto;padding:0 5% 100px;overflow-wrap:anywhere}article{padding:26px 0;border-bottom:1px solid #ddd}h1,h2{line-height:1.2;letter-spacing:-.6px}h1{font-size:clamp(30px,4vw,46px)}h2{margin-top:36px}a{color:#08654f}pre{background:#142f43;color:#dcf7ed;padding:34px 18px 15px;overflow:auto;position:relative;border-radius:10px;font-size:14px}button{position:absolute;right:8px;top:6px;background:#255269;color:white;border:0;padding:5px 12px;cursor:pointer;border-radius:5px}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:10px;vertical-align:top;border:1px solid #d7dfe5;text-align:left}th{background:#e4efef}.scroll{overflow:auto}small{color:#9de9cf}
@media(max-width:750px){body{display:block}aside{height:auto;position:static;padding:14px}nav{display:grid;grid-template-columns:1fr 1fr;gap:5px}nav a{font-size:12px}pre{font-size:12px}}
@media print{aside,button{display:none}body{display:block}article{break-before:page}pre{color:black;white-space:pre-wrap}}
</style><aside><strong>Flowroom</strong><p>Developer handbook · Python 3.12+</p><input id="search" aria-label="Search" type="search" placeholder="Search prose and code"><br><small role="status"></small><nav>"""
    + "".join(nav)
    + """</nav></aside><main>"""
    + "".join(articles)
    + """</main>
<script>
const search=document.querySelector('input');
function filter(){let q=search.value.trim().toLowerCase(),n=0;for(let a of document.querySelectorAll('article')){let sections=[...a.children],all=sections[0].textContent.toLowerCase().includes(q);for(let s of sections){s.hidden=!all&&!s.textContent.toLowerCase().includes(q);if(!s.hidden)n++}a.hidden=sections.every(s=>s.hidden);sections[0].hidden=false}document.querySelector('small').textContent=q?n+' matching sections':'Offline edition · M20'}
search.oninput=filter;filter();
document.querySelectorAll('a').forEach(a=>a.onclick=()=>{search.value='';filter()});
for(let p of document.querySelectorAll('pre')){let b=document.createElement('button');b.textContent='Copy';b.onclick=async()=>{let c=p.querySelector('code');try{await navigator.clipboard.writeText(c.textContent);b.textContent='Copied'}catch{let range=document.createRange();range.selectNodeContents(c);window.getSelection().removeAllRanges();window.getSelection().addRange(range);b.textContent='Selected'}};p.append(b)}
</script></html>"""
)
(root / "flowroom-handbook.html").write_text(html)
