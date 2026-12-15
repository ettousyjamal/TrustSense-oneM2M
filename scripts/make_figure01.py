"""Generate figure01.drawio: TrustSense-oneM2M architecture (stdlib only).

Three horizontal layers, numbered steps along the path of one missing observation:
  Field and applications:   sensors -> sensor AE            consumer applications
  oneM2M CSE (ACME):        <subscription> <- <timeSeries>   <container> estimates
  TrustSense recovery AE:   (1) notification -> (2) context -> (3) frozen TSFM -> (4) conformal interval
                            -> (5) context checks -> (6) release? -> estimate | abstain record
No line crosses another line or any text.
Usage:  python3 scripts/make_figure01.py figure01.drawio
Render: bash scripts/render_drawio.sh figure01.drawio figure01
"""
import sys
from xml.sax.saxutils import quoteattr

cells = []
INK = "#000000"
FS = 17
EDGE = (f"edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;endArrow=block;endFill=1;strokeWidth=2.6;strokeColor=#1A1A1A;"
        f"fontSize={FS - 2};fontStyle=1;fontColor={INK};labelBackgroundColor=#FFFFFF;")
BOX = (f"rounded=1;arcSize=8;whiteSpace=wrap;html=1;fontSize={FS};fontColor={INK};strokeWidth=2.6;verticalAlign=middle;"
       "fillColor=#FFFFFF;strokeColor=#3A4350;")
FIELD = BOX
RES = BOX.replace("fillColor=#FFFFFF", "fillColor=#F3F3F3").replace("strokeColor=#3A4350", "strokeColor=#4F4F4F")
STEP = BOX.replace("fillColor=#FFFFFF", "fillColor=#EAF1FB").replace("strokeColor=#3A4350", "strokeColor=#2B4A75")
STORE = RES + "dashed=1;dashPattern=6 4;"
ACC, ABS = "#1B7F4C", "#7048B0"   # accept green, abstain purple (no red)


def v(i, val, style, x, y, w, h):
    cells.append(f'<mxCell id="{i}" value={quoteattr(val)} style={quoteattr(style)} vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry" /></mxCell>')


def e(i, s, t, label="", style="", pts=None, exit=None, entry=None):
    st = EDGE + style
    if exit:
        st += f"exitX={exit[0]};exitY={exit[1]};exitDx=0;exitDy=0;"
    if entry:
        st += f"entryX={entry[0]};entryY={entry[1]};entryDx=0;entryDy=0;"
    g = '<mxGeometry relative="1" as="geometry">'
    if pts:
        g += '<Array as="points">' + "".join(f'<mxPoint x="{a}" y="{b}" />' for a, b in pts) + "</Array>"
    g += "</mxGeometry>"
    cells.append(f'<mxCell id="{i}" value={quoteattr(label)} style={quoteattr(st)} edge="1" parent="1" '
                 f'source="{s}" target="{t}">{g}</mxCell>')


def lab(title, sub):
    return f"<b>{title}</b><br><span style=\"font-size:{FS - 1}px\">{sub}</span>"


def badge(i, n, x, y):
    v(i, f"<b>{n}</b>", "ellipse;whiteSpace=wrap;html=1;aspect=fixed;fillColor=#232F3E;strokeColor=#FFFFFF;"
      f"strokeWidth=1.5;fontColor=#FFFFFF;fontSize={FS - 2};fontStyle=1;", x, y, 26, 26)


def layer(i, title, y, h, fill, stroke, strip):
    v(i, "", f"rounded=0;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};strokeWidth=2.6;", 0, y, W, h)
    v(i + "s", f"<b>{title}</b>", f"rounded=0;whiteSpace=wrap;html=1;horizontal=0;fillColor={strip};strokeColor={stroke};"
      f"strokeWidth=2.6;fontSize={FS - 1};fontColor={INK};verticalAlign=middle;align=center;", 0, y, 44, h)


W = 1230
# ---- layers -------------------------------------------------------------------------------------
layer("L1", "Field and<br>applications", 0, 150, "#FFFFFF", "#9AA5B1", "#EEF1F4")
layer("L2", "oneM2M CSE<br>(ACME)", 160, 190, "#FAFAFA", "#9AA5B1", "#E6E9ED")
layer("L3", "TrustSense-oneM2M<br>recovery AE", 360, 260, "#F7FAFE", "#6C8EBF", "#DCE7F5")

# ---- field and applications ---------------------------------------------------------------------
v("sens", lab("IoT sensors", "temperature,<br>humidity"), FIELD + "align=right;spacingRight=12;", 62, 35, 230, 80)
ICON = ("sketch=0;outlineConnect=0;gradientColor=none;fillColor=#232F3E;strokeColor=none;dashed=0;html=1;aspect=fixed;"
        "pointerEvents=1;shape=mxgraph.aws4.")       # standard draw.io IoT resource icons (AWS 4 set), neutral colour
v("ic_t", "", ICON + "thermostat;", 74, 51, 46, 46)
v("ic_s", "", ICON + "sensor;", 128, 51, 46, 46)
# one Sensor AE per device: two cards behind the front one show that there are many
v("sae_b2", "", FIELD, 336, 19, 160, 80)
v("sae_b1", "", FIELD, 328, 27, 160, 80)
v("sae", lab("Sensor AEs", "one per device,<br>periodic readings"), FIELD, 320, 35, 160, 80)
v("app", lab("Consumer applications", "dashboards, alarms, audit"), FIELD, 900, 35, 270, 80)

# ---- CSE resources ------------------------------------------------------------------------------
v("sub", lab("&lt;subscription&gt;", "event: missing data"), RES, 62, 205, 170, 95)
v("ts", lab("&lt;timeSeries&gt; (measured)", "periodicInterval<br>missingDataDetect = true<br>missingDataList"),
  RES, 260, 190, 290, 125)
DB = ("shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;size=16;fontSize=%d;fontColor=%s;"
      "strokeWidth=2.6;fillColor=#F3F3F3;strokeColor=#4F4F4F;verticalAlign=middle;" % (FS, INK))
v("est", lab("&lt;container&gt; estimates", "one &lt;contentInstance&gt; per missing<br>timestamp: value, interval, model,<br>horizon regime, status"),
  DB, 890, 168, 290, 160)

# ---- recovery AE pipeline -----------------------------------------------------------------------
Y, H = 405, 95
v("s1", lab("Notification<br>handler", "gap timestamps"), STEP, 62, Y, 145, H)
v("s2", lab("Context window", "past observations<br>only"), STEP, 228, Y, 160, H)
v("s3", lab("Frozen TSFM", "Chronos-2 or<br>TimesFM-2.5"), STEP, 410, Y, 160, H)
v("s4", lab("Conformal interval", "widened by q<br>for the horizon"), STEP, 592, Y, 165, H)
v("s5", lab("Context checks", "bounds, rate of<br>change, drift"), STEP, 778, Y, 150, H)
v("s6", "<b>Release?</b>", "rhombus;whiteSpace=wrap;html=1;fillColor=#FFFFFF;strokeColor=#2B4A75;strokeWidth=2.6;"
  f"fontSize={FS};fontColor={INK};", 960, Y - 5, 140, H + 10)
v("cal", lab("Calibration store (offline)", "scores from simulated gaps in each<br>sensor's past data, or other sensors'<br>for a new sensor"),
  STORE, 545, 528, 260, 84)
v("abs", lab("Abstain", "status unavailable,<br>with reason"),
  BOX.replace("strokeColor=#3A4350", f"strokeColor={ABS}"), 952, 535, 156, 70)

badge("b1", 1, 52, Y - 12)
badge("b2", 2, 218, Y - 12)
badge("b3", 3, 400, Y - 12)
badge("b4", 4, 582, Y - 12)
badge("b5", 5, 768, Y - 12)
badge("b6", 6, 948, Y + 5)

# ---- edges --------------------------------------------------------------------------------------
e("e1", "sens", "sae")
e("e2", "sae", "ts", "CREATE<br>timeSeriesInstance", exit=(0.5, 1), entry=(0.37, 0))
e("e3", "ts", "sub", "", exit=(0, 0.5), entry=(1, 0.5))
e("e4", "sub", "s1", "NOTIFY<br>missingData", exit=(0.5, 1), entry=(0.5, 0))
e("e5", "ts", "s2", "RETRIEVE", exit=(0.07, 1), entry=(0.5, 0), pts=[(308, 352)])
e("e6", "ts", "app", "RETRIEVE measured", exit=(0.85, 0), entry=(0, 0.5), pts=[(506, 75)])
e("p12", "s1", "s2")
e("p23", "s2", "s3")
e("p34", "s3", "s4")
e("p45", "s4", "s5")
e("p56", "s5", "s6")
e("cal4", "cal", "s4", "", "dashed=1;", exit=(0.5, 0), entry=(0.47, 1))
e("acc", "s6", "est", "release: CREATE<br>(status estimated)", f"strokeColor={ACC};fontColor={ACC};",
  exit=(0.5, 0), entry=(0.44, 1))
e("abs1", "s6", "abs", "abstain", f"strokeColor={ABS};fontColor={ABS};", exit=(0.5, 1), entry=(0.5, 0))
e("abs2", "abs", "est", "CREATE<br>record", f"strokeColor={ABS};fontColor={ABS};", exit=(1, 0.5), entry=(1, 0.5),
  pts=[(1205, 570), (1205, 252)])
e("e7", "est", "app", "RETRIEVE with<br>provenance", exit=(0.5, 0), entry=(0.5, 1))

xml = ('<mxfile host="drawio"><diagram id="fig1" name="architecture"><mxGraphModel dx="1400" dy="900" grid="1" '
       'gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" '
       f'pageWidth="{W + 20}" pageHeight="660" math="0" shadow="0"><root><mxCell id="0" /><mxCell id="1" parent="0" />'
       + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>")
open(sys.argv[1], "w").write(xml)
print("wrote", sys.argv[1], len(cells), "cells")
