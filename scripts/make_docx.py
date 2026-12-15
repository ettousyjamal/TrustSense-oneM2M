"""Word version of the paper: main.tex -> main.docx on the URUAE Word template.
Uses only the standard library. Inputs (paper root): main.tex, tables/results_macros.tex, the template
_PaperTemplate-URUAE.docx (converted from the .doc with LibreOffice), main.bbl and main.aux from a LaTeX
build, and PNG renders of the two figures.
Usage: python3 code/scripts/make_docx.py TEMPLATE.docx main.bbl main.aux fig1.png fig2.png OUT.docx"""
import re, sys, zipfile, struct
from xml.sax.saxutils import escape

tpl, bbl_f, aux_f, fig1, fig2, out = sys.argv[1:7]
tex = open("main.tex").read()

# ---------------------------------------------------------------- macros, labels, citations
MAC = dict(re.findall(r"\\newcommand\{\\(r[A-Za-z]+)\}\{(.*)\}", open("tables/results_macros.tex").read()))
LAB = {}
for k, v in re.findall(r"\\newlabel\{([^}]*)\}\{\{([^}]*)\}", open(aux_f).read()):
    LAB[k] = v
LAB["sec:scr"] = "B"
bbl = re.sub(r"\\hskip\s+1em\s+plus\s+0\.5em\s+minus\s+0\.4em\\relax", " ", open(bbl_f).read())
KEYS = re.findall(r"\\bibitem\{([^}]*)\}", bbl)
NUM = {k: i + 1 for i, k in enumerate(KEYS)}


def expand(s):
    for _ in range(3):
        s = re.sub(r"\\(r[A-Za-z]+)\b", lambda m: MAC.get(m.group(1), m.group(0)), s)
    return s


# ---------------------------------------------------------------- inline LaTeX -> runs
SYM = {"Delta": "Δ", "varepsilon": "ε", "mid": "|", "neq": "≠", "geq": "≥", "epsilon": "ε", "delta": "δ", "alpha": "α", "rho": "ρ", "tau": "τ", "le": "≤", "leq": "≤",
       "ge": "≥", "pm": "±", "dots": "…", "ldots": "…", "lceil": "⌈", "rceil": "⌉", "in": "∈", "times": "×",
       "max": "max", "min": "min", "textdegree": "°", "infty": "∞", "cdot": "·", "sim": "∼", "approx": "≈",
       "mathrm": "", "text": "", "left": "", "right": "", "qquad": "    ", "quad": "  ", ",": " ", ";": " ",
       "!": "", " ": " ", "%": "%", "&": "&", "_": "_", "#": "#", "{": "{", "}": "}", "lbrace": "{", "rbrace": "}"}


def group(s, i):
    """s[i] == '{' -> (content, index after the closing brace)."""
    d, j = 0, i
    while j < len(s):
        if s[j] == "{": d += 1
        elif s[j] == "}":
            d -= 1
            if d == 0: return s[i + 1:j], j + 1
        elif s[j] == "\\": j += 1
        j += 1
    return s[i + 1:], len(s)


def arg(s, i):
    while i < len(s) and s[i] == " ": i += 1
    if i < len(s) and s[i] == "{": return group(s, i)
    if i < len(s) and s[i] == "\\":
        m = re.match(r"\\([A-Za-z]+|.)", s[i:]); return s[i:i + m.end()], i + m.end()
    return s[i:i + 1], i + 1


def cites(keys):
    return "[" + "], [".join(str(NUM[k.strip()]) for k in keys.split(",")) + "]"


def runs(s, st=None, math=False):
    """Return a list of (text, style dict)."""
    st = dict(st or {}); out = []; i = 0; buf = ""

    def flush():
        nonlocal buf
        if buf: out.append((buf, dict(st, i=st.get("i", False) or False))); buf = ""
    while i < len(s):
        c = s[i]
        if c == "$":
            flush(); j = s.index("$", i + 1)
            out += runs(s[i + 1:j], st, math=True); i = j + 1; continue
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+|.)", s[i:]); cmd = m.group(1); i += m.end()
            if cmd in ("textit", "emph", "textbf", "texttt", "mathrm", "text", "textsc", "mathit"):
                a, i = arg(s, i); flush()
                ns = dict(st)
                if cmd in ("textit", "emph", "mathit"): ns["i"] = True
                if cmd == "textbf": ns["b"] = True
                if cmd == "texttt": ns["tt"] = True
                if cmd in ("mathrm", "text"): ns["up"] = True
                out += runs(a, ns, math and cmd not in ("text",)); continue
            if cmd in ("cite",):
                a, i = arg(s, i); buf += cites(a); continue
            if cmd == "ref":
                a, i = arg(s, i); buf += LAB.get(a, "??"); continue
            if cmd == "frac":
                a, i = arg(s, i); b, i = arg(s, i); flush()
                out += runs("(" + a + ")/" + b, st, math); continue
            if cmd in ("label", "vspace", "hspace"):
                _, i = arg(s, i); continue
            if cmd == "url":
                a, i = arg(s, i); buf += a; continue
            if cmd in SYM:
                buf += SYM[cmd]; continue
            if cmd == "\\": buf += " "; continue
            if cmd in ("raggedright", "scriptsize", "footnotesize", "small", "centering", "relax", "protect",
                       "noindent", "newblock", "BIBentryALTinterwordspacing", "BIBentrySTDinterwordspacing"):
                continue
            if cmd in ("'", "^", "`", '"', "~"):  # accents in bib entries
                a, i = arg(s, i)
                acc = {"'": "\u0301", "^": "\u0302", "`": "\u0300", '"': "\u0308", "~": "\u0303"}[cmd]
                import unicodedata
                buf += unicodedata.normalize("NFC", a + acc); continue
            buf += cmd; continue
        if c == "{":
            a, i = group(s, i); flush(); out += runs(a, st, math); continue
        if math and c in "_^":
            a, i = arg(s, i + 1); flush()
            out += runs(a, dict(st, va="subscript" if c == "_" else "superscript"), math); continue
        if c == "~": buf += "\u00a0" if not math else " "; i += 1; continue
        if s.startswith("---", i): buf += "—"; i += 3; continue
        if s.startswith("--", i): buf += "–"; i += 2; continue
        if s.startswith("``", i): buf += "“"; i += 2; continue
        if s.startswith("''", i): buf += "”"; i += 2; continue
        if math and c == "-": buf += "−"; i += 1; continue
        if math and c.isalpha() and not st.get("up"):
            flush(); out.append((c, dict(st, i=True))); i += 1; continue
        if math and c == " ": i += 1; continue
        if c == "\n": buf += " "; i += 1; continue
        buf += c; i += 1
    flush()
    return out


def rxml(rs, size=None):
    x = []
    for t, st in rs:
        if not t: continue
        p = ""
        if st.get("tt"): p += '<w:rFonts w:ascii="Courier New" w:hAnsi="Courier New"/>'
        if st.get("b"): p += "<w:b/><w:bCs/>"
        if st.get("i"): p += "<w:i/><w:iCs/>"
        if size: p += f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
        if st.get("va"): p += f'<w:vertAlign w:val="{st["va"]}"/>'
        t = re.sub(r" {2,}", " ", t) if not st.get("tt") else t
        x.append(f'<w:r><w:rPr>{p}</w:rPr><w:t xml:space="preserve">{escape(t)}</w:t></w:r>')
    return "".join(x)


def para(style, rs, extra="", size=None):
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/>{extra}</w:pPr>{rxml(rs, size)}</w:p>'


def P(style, latex, **kw):
    return para(style, runs(expand(latex)), **kw)


# ---------------------------------------------------------------- equations (OMML)
def mr(t, plain=False):
    pr = "<m:rPr><m:sty m:val=\"p\"/></m:rPr>" if plain else ""
    return f'<m:r>{pr}<m:t xml:space="preserve">{escape(t)}</m:t></m:r>'


def sub(b, s):
    return f"<m:sSub><m:e>{b}</m:e><m:sub>{s}</m:sub></m:sSub>"


def frac(n, d):
    return f"<m:f><m:num>{n}</m:num><m:den>{d}</m:den></m:f>"


def eqpara(omml, n):
    return ('<w:p><w:pPr><w:pStyle w:val="Equation"/><w:tabs><w:tab w:val="center" w:pos="2520"/>'
            '<w:tab w:val="right" w:pos="5040"/></w:tabs></w:pPr><w:r><w:tab/></w:r>'
            f'<m:oMath>{omml}</m:oMath><w:r><w:tab/><w:t>({n})</w:t></w:r></w:p>')


lk, yk, uk, qr, mk = sub(mr("l"), mr("k")), sub(mr("y"), mr("k")), sub(mr("u"), mr("k")), sub(mr("q"), mr("r")), sub(mr("m"), mr("k"))
EQ = {
    "eq:score": mr("s") + mr("=") + mr("max", True) + mr("(") + lk + mr("−") + yk + mr(", ") + yk + mr("−") + uk + mr(", 0)"),
    "eq:interval": sub(mr("C"), mr("k")) + mr("=") + mr("[") + lk + mr("−") + qr + mr(", ") + uk + mr("+") + qr + mr("]"),
    "eq:accept": "<m:eqArr><m:e>" + sub(mr("w"), mr("k")) + mr("=") + frac(uk + mr("−") + lk + mr("+2") + qr, mr("S")) + mr("≤τ")
                 + "</m:e><m:e>" + sub(mr("b"), mr("min", True)) + mr("≤") + mk + mr("≤") + sub(mr("b"), mr("max", True))
                 + mr(",   |") + mk + mr("−") + sub(mr("m"), mr("k−1")) + mr("|≤ρ") + "</m:e></m:eqArr>",
}

# ---------------------------------------------------------------- tables
COLW2 = 5040; COLW1 = 10368
BORDER = '<w:top w:val="single" w:sz="6" w:color="000000"/>'


def table(tab, width, size=14, firstw=None):
    body = tab.split("\\begin{tabular}", 1)[1]
    body = group(body, 0)[1] and body[group(body, 0)[1]:] if body.startswith("{") else body
    body = body.split("\\end{tabular}")[0]
    lines = [l for l in body.split("\n") if not l.strip().startswith("%")]
    body = "\n".join(lines)
    rows, rule_before = [], False
    for chunk in re.split(r"\\\\", body):
        rules = re.findall(r"\\(toprule|midrule|bottomrule)", chunk)
        chunk = re.sub(r"\\(toprule|midrule|bottomrule)|\\cmidrule\([a-z]*\)\{[^}]*\}", "", chunk).strip()
        if rules and rows: rows[-1]["below"] = True
        if not chunk: continue
        cells = []
        for c in chunk.split("&"):
            c = c.strip(); span = 1
            m = re.match(r"\\multicolumn\{(\d+)\}\{[a-z]\}\{(.*)\}$", c, re.S)
            if m: span, c = int(m.group(1)), m.group(2)
            cells.append((span, c))
        rows.append({"cells": cells, "below": False})
    ncol = max(sum(sp for sp, _ in r["cells"]) for r in rows)
    fw = firstw or int(width * 0.30)
    ws = [fw] + [int((width - fw) / (ncol - 1))] * (ncol - 1)
    ws[-1] = width - sum(ws[:-1])
    x = [f'<w:tbl><w:tblPr><w:tblW w:w="{width}" w:type="dxa"/><w:jc w:val="center"/>'
         '<w:tblBorders><w:top w:val="single" w:sz="8" w:color="000000"/><w:bottom w:val="single" w:sz="8" w:color="000000"/></w:tblBorders>'
         '<w:tblLayout w:type="fixed"/><w:tblCellMar><w:left w:w="30" w:type="dxa"/><w:right w:w="30" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>'
         + "".join(f'<w:gridCol w:w="{w}"/>' for w in ws) + "</w:tblGrid>"]
    for ri, r in enumerate(rows):
        x.append("<w:tr><w:trPr><w:cantSplit/></w:trPr>")
        col = 0
        for span, c in r["cells"]:
            w = sum(ws[col:col + span]); col += span
            b = '<w:tcBorders><w:bottom w:val="single" w:sz="4" w:color="000000"/></w:tcBorders>' if r["below"] and ri < len(rows) - 1 else ""
            jc = "left" if col - span == 0 else "center"
            x.append(f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>' + (f'<w:gridSpan w:val="{span}"/>' if span > 1 else "")
                     + b + f'</w:tcPr><w:p><w:pPr>{"<w:keepNext/>" if ri < len(rows) - 1 else ""}<w:spacing w:before="0" w:after="0"/><w:jc w:val="{jc}"/></w:pPr>'
                     + rxml(runs(expand(c)), size) + "</w:p></w:tc>")
        x.append("</w:tr>")
    x.append("</w:tbl>")
    return "".join(x)


# ---------------------------------------------------------------- images
RELS = []


def image(path, width_in, rid, pid):
    b = open(path, "rb").read(24); w, h = struct.unpack(">II", b[16:24])
    cx = int(width_in * 914400); cy = int(cx * h / w)
    RELS.append((rid, path))
    return (f'<w:p><w:pPr><w:pStyle w:val="Normal"/><w:keepNext/><w:spacing w:before="60" w:after="60"/><w:jc w:val="center"/></w:pPr><w:r><w:drawing>'
            f'<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{pid}" name="Figure {pid}"/>'
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f'<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr><pic:cNvPr id="{pid}" name="fig{pid}.png"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
            '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')


# ---------------------------------------------------------------- sections
z = zipfile.ZipFile(tpl)
doc = z.read("word/document.xml").decode()
SECT2 = re.search(r"<w:sectPr><w:headerReference.*?</w:sectPr>", doc, re.S).group(0)
SECT1 = re.sub(r"<w:cols[^>]*>(</w:cols>)?", "", SECT2).replace(re.search(r"<w:headerReference[^>]*/>", SECT2).group(0), "")
SECT2b = SECT2.replace(re.search(r"<w:headerReference[^>]*/>", SECT2).group(0), "")


def brk(sect):  # a paragraph that ends a section with the given properties
    return f'<w:p><w:pPr><w:spacing w:before="0" w:after="0"/>{sect}</w:pPr></w:p>'


first_sect = [True]


def wide(content):
    return brk(SECT2b) + content + brk(SECT1)


# ---------------------------------------------------------------- body
body = tex.split("\\begin{document}")[1].split("\\end{document}")[0]
body = re.sub(r"(?m)^%.*\n", "", body)
X = []
title = re.search(r"\\uruaetitle\{(.*?)\}\s*\{(.*?)\}", body, re.S)
notes = re.findall(r"\\manuscriptnote\{(.*)\}", body)
abstract = re.search(r"\\begin\{abstractuae\}(.*?)\\end\{abstractuae\}", body, re.S).group(1).strip()
keywords = re.search(r"\\begin\{keywordsuae\}(.*?)\\end\{keywordsuae\}", body, re.S).group(1).strip()
X.append('<w:p><w:pPr><w:pStyle w:val="Abstract"/><w:ind w:start="202" w:end="0"/></w:pPr>'
         + rxml([("Abstract", {"i": True}), ("—", {})] + runs(expand(abstract))) + "</w:p>")
X.append('<w:p><w:pPr><w:pStyle w:val="IndexTerms"/><w:ind w:start="202" w:end="0"/></w:pPr>'
         + rxml([("Keywords", {"i": True}), ("—", {})] + runs(expand(keywords))) + "</w:p>")
main = body.split("\\end{keywordsuae}")[1]
main = main.split("\\bibliographystyle")[0]
# Word has no floats: put Fig. 1 where it fits on the page (start of Related Work) instead of Section III
fig1_blk = re.search(r"\\begin\{figure\*\}.*?\\label\{fig:arch\}.*?\\end\{figure\*\}\n", main, re.S).group(0)
main = main.replace(fig1_blk, "").replace("\\subsection{Missing Data in IoT and oneM2M}", fig1_blk + "\\subsection{Missing Data in IoT and oneM2M}", 1)

blocks = re.split(r"(\\begin\{(?:table\*?|figure\*?|equation|itemize)\}.*?\\end\{(?:table\*?|figure\*?|equation|itemize)\})", main, flags=re.S)
pid = 10
for blk in blocks:
    if blk.startswith("\\begin{table"):
        star = blk.startswith("\\begin{table*}")
        cap = re.search(r"\\caption\{(.*?)\}\n", blk, re.S).group(1)
        lab = re.search(r"\\label\{(.*?)\}", blk).group(1)
        note = re.search(r"\\end\{tabular\}\\\\\[2pt\]\s*(.*?)\n\\end\{table", blk, re.S)
        t = [P("TableTitle", f"TABLE {LAB[lab]}: {cap}", extra='<w:keepNext/><w:spacing w:before="120" w:after="60"/>')]
        width = COLW1 if star else COLW2
        t.append(table(blk, width, size=14 if star else 14, firstw=int(width * (0.24 if star else 0.36))))
        if note:
            t.append(para("FigureCaption", runs(expand(note.group(1))), extra='<w:spacing w:before="40" w:after="120"/>', size=14))
        X.append(wide("".join(t)) if star else "".join(t))
        continue
    if blk.startswith("\\begin{figure"):
        cap = re.search(r"\\caption\{(.*)\}\s*\n\s*\\label", blk, re.S).group(1)
        lab = re.search(r"\\label\{(.*?)\}", blk).group(1)
        pid += 1
        img = image(fig1 if lab == "fig:arch" else fig2, 7.0, f"rIdFig{pid}", pid)
        c = para("figurecaption1", [(f"Fig. {LAB[lab]}. ", {})] + runs(expand(cap)), extra='<w:jc w:val="both"/><w:spacing w:before="40" w:after="160"/>')
        X.append(wide(img + c))
        continue
    if blk.startswith("\\begin{equation}"):
        lab = re.search(r"\\label\{(.*?)\}", blk).group(1)
        X.append(eqpara(EQ[lab], LAB[lab])); continue
    if blk.startswith("\\begin{itemize}"):
        for it in re.findall(r"\\item\s+(.*?)(?=\\item|\\end\{itemize\})", blk, re.S):
            X.append(para("Text", runs(expand(it.strip())), extra='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="90"/></w:numPr><w:ind w:start="288" w:hanging="216"/>'))
        continue
    # running text: headings and paragraphs
    for chunk in re.split(r"\n\s*\n", blk):
        chunk = chunk.strip()
        if not chunk: continue
        for piece in re.split(r"(\\(?:sub)?section\*?\{[^}]*\}(?:\\label\{[^}]*\})?)", chunk):
            piece = piece.strip()
            if not piece: continue
            m = re.match(r"\\(sub)?section(\*?)\{([^}]*)\}", piece)
            if m:
                X.append(P("ReferenceHead" if m.group(2) else ("Heading2" if m.group(1) else "Heading1"), m.group(3)))
            else:
                X.append(P("Text", piece))

# references
X.append(P("ReferenceHead", "References"))
for ent in re.findall(r"\\bibitem\{[^}]*\}\s*(.*?)(?=\\bibitem|\\end\{thebibliography\})", bbl, re.S):
    X.append(para("References", runs(expand(ent.strip())), size=16))

# ---------------------------------------------------------------- assemble document.xml
head = doc[:doc.index("<w:body>") + len("<w:body>")]
pre = doc[doc.index("<w:body>") + len("<w:body>"):]
au = re.sub(r"\s+", " ", title.group(2)).strip()
front = (para("Heading", runs(expand(title.group(1).strip())), extra='<w:spacing w:before="240" w:after="200"/>')
         + '<w:p><w:pPr><w:pStyle w:val="Authors"/></w:pPr>' + rxml([(au, {})])
         + '<w:r><w:rPr><w:rStyle w:val="FootnoteReference"/></w:rPr><w:footnoteReference w:customMarkFollows="1" w:id="2"/><w:t></w:t></w:r></w:p>'
         + brk(SECT1.replace("<w:sectPr>", "<w:sectPr>" + re.search(r"<w:headerReference[^>]*/>", SECT2).group(0), 1)))
if 'xmlns:m=' not in head:
    head = head.replace("<w:document ", '<w:document xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" ', 1)
newdoc = head + front + "".join(X) + SECT2b + "</w:body></w:document>"

# footnotes: first-page notes
fn = z.read("word/footnotes.xml").decode()
fpar = "".join(para("FootnoteText", runs(expand(n))) for n in notes)
fn = re.sub(r'(<w:footnote w:id="2">).*?(</w:footnote>)', lambda m: m.group(1) + fpar + m.group(2), fn, flags=re.S)
fn = re.sub(r'<w:footnote w:id="3">.*?</w:footnote>', "", fn, flags=re.S)

num = z.read("word/numbering.xml").decode()
bullet = ('<w:abstractNum w:abstractNumId="90"><w:multiLevelType w:val="singleLevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/>'
          '<w:numFmt w:val="bullet"/><w:lvlText w:val="\u2022"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="288" w:hanging="216"/></w:pPr></w:lvl></w:abstractNum>')
num = num.replace("<w:num ", bullet + "<w:num ", 1).replace("</w:numbering>", '<w:num w:numId="90"><w:abstractNumId w:val="90"/></w:num></w:numbering>')

rels = z.read("word/_rels/document.xml.rels").decode()
rels = rels.replace('<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.png"/>', "")
rels = rels.replace("</Relationships>", "".join(
    f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/{rid}.png"/>'
    for rid, _ in RELS) + "</Relationships>")

with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as o:
    for item in z.infolist():
        n = item.filename
        if n.endswith("/") or n == "word/media/image1.png": continue
        data = z.read(n)
        if n == "word/document.xml": data = newdoc.encode()
        elif n == "word/footnotes.xml": data = fn.encode()
        elif n == "word/numbering.xml": data = num.encode()
        elif n == "word/_rels/document.xml.rels": data = rels.encode()
        o.writestr(n, data)
    for rid, path in RELS:
        o.write(path, f"word/media/{rid}.png")
print("wrote", out, len(X), "blocks")
