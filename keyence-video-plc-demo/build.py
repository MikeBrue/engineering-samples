import re
from docx import Document
from docx.shared import Pt, Inches, RGBColor, Emu
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from content import *

NAVY=RGBColor(0x1F,0x38,0x64); ORANGE=RGBColor(0xC5,0x5A,0x11)
doc=Document()
sec=doc.sections[0]
sec.page_width=Inches(8.5); sec.page_height=Inches(11)
for m in ("left_margin","right_margin"): setattr(sec,m,Inches(0.8))
sec.top_margin=Inches(0.6); sec.bottom_margin=Inches(0.6)
st=doc.styles["Normal"]; st.font.name="Calibri"; st.font.size=Pt(10)
st.element.rPr.rFonts.set(qn("w:eastAsia"),"Calibri")
st.paragraph_format.space_after=Pt(5); st.paragraph_format.line_spacing=1.04
for name,sz in (("Heading 1",14),):
    h=doc.styles[name]; h.font.name="Calibri"; h.font.size=Pt(sz); h.font.bold=True; h.font.color.rgb=NAVY
    h.element.rPr.rFonts.set(qn("w:asciiTheme"),"") if False else None
    rf=h.element.rPr.rFonts; 
    for k in ("w:asciiTheme","w:hAnsiTheme","w:eastAsiaTheme","w:cstheme"):
        if rf.get(qn(k)) is not None: del rf.attrib[qn(k)]
    rf.set(qn("w:ascii"),"Calibri"); rf.set(qn("w:hAnsi"),"Calibri")
    h.paragraph_format.space_before=Pt(12); h.paragraph_format.space_after=Pt(4); h.paragraph_format.keep_with_next=True

def shade(cell,hexcol):
    tcPr=cell._tc.get_or_add_tcPr(); s=OxmlElement("w:shd")
    s.set(qn("w:val"),"clear"); s.set(qn("w:color"),"auto"); s.set(qn("w:fill"),hexcol); tcPr.append(s)
def cell_margins(table,top=40,bottom=40,left=70,right=70):
    tblPr=table._tbl.tblPr; m=OxmlElement("w:tblCellMar")
    for k,v in (("top",top),("left",left),("bottom",bottom),("right",right)):
        e=OxmlElement(f"w:{k}"); e.set(qn("w:w"),str(v)); e.set(qn("w:type"),"dxa"); m.append(e)
    tblPr.append(m)
def add_runs(p,text,size=None,color=None,bold=False):
    text=text.replace("{EX}","\x00EXAMPLE\x00")
    parts=re.split(r"(\*\*.+?\*\*|\x00EXAMPLE\x00)",text)
    for part in parts:
        if not part: continue
        if part=="\x00EXAMPLE\x00":
            r=p.add_run("EXAMPLE"); r.bold=True; r.font.color.rgb=ORANGE
        elif part.startswith("**"):
            r=p.add_run(part[2:-2]); r.bold=True
        else:
            r=p.add_run(part); r.bold=bold
            if part.strip()=="EXAMPLE" or "EXAMPLE" in part and color is None and False: pass
        if size: r.font.size=size
        if color and part!="\x00EXAMPLE\x00": r.font.color.rgb=color
    return p
def ex_highlight_cell(p,text,size):
    # highlight the word EXAMPLE in orange inside table cells
    pieces=re.split(r"(EXAMPLE)",text)
    for pc in pieces:
        if not pc: continue
        if pc=="EXAMPLE":
            r=p.add_run(pc); r.bold=True; r.font.color.rgb=ORANGE; r.font.size=size
        else:
            add_runs(p,pc,size=size)

def fix_widths(tb,widths):
    grid=tb._tbl.tblGrid
    for gc,w in zip(grid.findall(qn("w:gridCol")),widths): gc.set(qn("w:w"),str(int(w*1440)))
    tblPr=tb._tbl.tblPr
    tw=OxmlElement("w:tblW"); tw.set(qn("w:w"),str(int(sum(widths)*1440))); tw.set(qn("w:type"),"dxa")
    for e in tblPr.findall(qn("w:tblW")): tblPr.remove(e)
    tblPr.append(tw)
    for e in tblPr.findall(qn("w:tblLayout")): tblPr.remove(e)
    lay=OxmlElement("w:tblLayout"); lay.set(qn("w:type"),"fixed"); tblPr.append(lay)
    order=["tblStyle","tblpPr","tblOverlap","bidiVisual","tblStyleRowBandSize","tblStyleColBandSize","tblW","jc","tblCellSpacing","tblInd","tblBorders","shd","tblLayout","tblCellMar","tblLook"]
    kids=list(tblPr); 
    for k in kids: tblPr.remove(k)
    kids.sort(key=lambda e: order.index(e.tag.split("}")[1]) if e.tag.split("}")[1] in order else 99)
    for k in kids: tblPr.append(k)
def spacer(pt=5):
    p=doc.add_paragraph(); p.paragraph_format.space_after=Pt(0); p.paragraph_format.line_spacing=1.0
    r=p.add_run(" "); r.font.size=Pt(pt)
# Title block
p=doc.add_paragraph(); r=p.add_run(TITLE); r.bold=True; r.font.size=Pt(22); r.font.color.rgb=NAVY
p.paragraph_format.space_after=Pt(2)
p=doc.add_paragraph(); r=p.add_run(SUBTITLE); r.italic=True; r.font.size=Pt(12.5); r.font.color.rgb=RGBColor(0x40,0x40,0x40)
p.paragraph_format.space_after=Pt(2)
p=doc.add_paragraph(); r=p.add_run(META); r.font.size=Pt(9.5); r.font.color.rgb=RGBColor(0x59,0x59,0x59)
# rule
pPr=p._p.get_or_add_pPr(); bdr=OxmlElement("w:pBdr"); b=OxmlElement("w:bottom")
for k,v in (("w:val","single"),("w:sz","12"),("w:space","4"),("w:color","1F3864")): b.set(qn(k),v)
bdr.append(b); pPr.append(bdr); p.paragraph_format.space_after=Pt(8)

TW=6.9
prev=None
for idx,blk in enumerate(B):
    t=blk[0]
    nxt=B[idx+1][0] if idx+1<len(B) else None
    if t=="h1":
        doc.add_heading(blk[1],level=1)
    elif t=="p":
        pp=add_runs(doc.add_paragraph(),blk[1])
        if nxt in ("table","formula","bul","num"): pp.paragraph_format.keep_with_next=True
    elif t in ("bul","num"):
        for i,item in enumerate(blk[1],1):
            if t=="bul":
                p=doc.add_paragraph(style="List Bullet")
            else:
                p=doc.add_paragraph(); p.add_run(f"{i}.\t")
                pf=p.paragraph_format; pf.left_indent=Inches(0.3); pf.first_line_indent=Inches(-0.3)
                pf.tab_stops.add_tab_stop(Inches(0.3))
            p.paragraph_format.space_after=Pt(3)
            add_runs(p,item)
    elif t=="note":
        tb=doc.add_table(rows=1,cols=1); tb.alignment=WD_TABLE_ALIGNMENT.CENTER
        c=tb.cell(0,0); shade(c,"FCE4D6"); c.width=Inches(TW)
        pp=c.paragraphs[0]; add_runs(pp,blk[1],size=Pt(9.5)); pp.runs[0].bold=True
        cell_margins(tb,80,80,120,120); fix_widths(tb,[TW]); spacer()
    elif t=="box":
        tb=doc.add_table(rows=1,cols=1); tb.alignment=WD_TABLE_ALIGNMENT.CENTER
        c=tb.cell(0,0); shade(c,"DEEAF6"); c.width=Inches(TW)
        pp=c.paragraphs[0]; r=pp.add_run(blk[1]); r.bold=True; r.font.size=Pt(12); r.font.color.rgb=NAVY
        for para in blk[2]:
            q=c.add_paragraph(); add_runs(q,para); q.paragraph_format.space_after=Pt(3)
        cell_margins(tb,100,100,140,140); fix_widths(tb,[TW])
        tblPr=tb._tbl.tblPr; borders=OxmlElement("w:tblBorders")
        for side in ("top","left","bottom","right"):
            e=OxmlElement(f"w:{side}"); e.set(qn("w:val"),"single"); e.set(qn("w:sz"),"12"); e.set(qn("w:color"),"1F3864"); borders.append(e)
        tblPr.append(borders); fix_widths(tb,[TW]); spacer()
    elif t=="formula":
        tb=doc.add_table(rows=1,cols=1); tb.alignment=WD_TABLE_ALIGNMENT.CENTER
        c=tb.cell(0,0); shade(c,"F2F2F2"); c.width=Inches(TW)
        for i,ln in enumerate(blk[1]):
            q=c.paragraphs[0] if i==0 else c.add_paragraph()
            r=q.add_run(ln); r.font.name="Consolas"; r.font.size=Pt(9)
            r._element.rPr.rFonts.set(qn("w:hAnsi"),"Consolas")
            q.paragraph_format.space_after=Pt(0)
        cell_margins(tb,90,90,140,140); fix_widths(tb,[TW])
        spacer()
    elif t=="img":
        p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(blk[1],width=Inches(6.7))
        p.paragraph_format.keep_with_next=True; p.paragraph_format.space_after=Pt(2)
        cp=doc.add_paragraph(); cp.alignment=WD_ALIGN_PARAGRAPH.CENTER
        r=cp.add_run(blk[2]); r.italic=True; r.font.size=Pt(9); r.font.color.rgb=RGBColor(0x59,0x59,0x59)
    elif t=="table":
        hdr,rows,widths=blk[1],blk[2],blk[3]
        if prev in ("num","bul"): spacer(4)
        tb=doc.add_table(rows=1+len(rows),cols=len(hdr)); tb.style="Table Grid"; tb.alignment=WD_TABLE_ALIGNMENT.CENTER
        tb.autofit=False
        sz=Pt(8.5)
        for j,h in enumerate(hdr):
            c=tb.cell(0,j); shade(c,"1F3864"); c.width=Inches(widths[j])
            r=c.paragraphs[0].add_run(h); r.bold=True; r.font.size=sz; r.font.color.rgb=RGBColor(255,255,255)
        # repeat header row
        trPr=tb.rows[0]._tr.get_or_add_trPr(); th=OxmlElement("w:tblHeader"); th.set(qn("w:val"),"true"); trPr.append(th)
        for i,row in enumerate(rows,1):
            for j,val in enumerate(row):
                c=tb.cell(i,j); c.width=Inches(widths[j])
                if i%2==0: shade(c,"F2F6FB")
                ex_highlight_cell(c.paragraphs[0],val,sz)
                c.paragraphs[0].paragraph_format.space_after=Pt(0)
                if j==0: 
                    for r in c.paragraphs[0].runs: r.bold=True
            tr=tb.rows[i]._tr.get_or_add_trPr(); cs=OxmlElement("w:cantSplit"); cs.set(qn("w:val"),"true"); tr.append(cs)
        cell_margins(tb)
        fix_widths(tb,widths)
        spacer()

    prev=t
for i,(txt,url) in enumerate(SOURCES,1):
    p=doc.add_paragraph(); p.paragraph_format.space_after=Pt(1.5); p.paragraph_format.line_spacing=1.0
    p.paragraph_format.left_indent=Inches(0.35); p.paragraph_format.first_line_indent=Inches(-0.35)
    r=p.add_run(f"[{i}]  {txt} "); r.font.size=Pt(8)
    r=p.add_run(url); r.font.size=Pt(7.5); r.font.color.rgb=RGBColor(0x1F,0x4E,0x99)
p=doc.add_paragraph(); r=p.add_run(SOURCE_NOTE); r.italic=True; r.font.size=Pt(8)

# footer: page numbers
fp=sec.footer.paragraphs[0]; fp.alignment=WD_ALIGN_PARAGRAPH.CENTER
r=fp.add_run("Seeing Every Fault: Keyence Video-Integrated PLC Systems  |  Page "); r.font.size=Pt(8.5); r.font.color.rgb=RGBColor(0x7F,0x7F,0x7F)
for kind,txt in (("begin",None),("instr"," PAGE "),("end",None)):
    rr=fp.add_run(); rr.font.size=Pt(8.5); rr.font.color.rgb=RGBColor(0x7F,0x7F,0x7F)
    if kind=="instr":
        it=OxmlElement("w:instrText"); it.set(qn("xml:space"),"preserve"); it.text=txt; rr._r.append(it)
    else:
        fc=OxmlElement("w:fldChar"); fc.set(qn("w:fldCharType"),kind); rr._r.append(fc)
doc.core_properties.title=TITLE; doc.core_properties.author="Michael Brue"
doc.save("Keyence_Video_PLC_Proposal.docx")

# ---------- Markdown ----------
def md_inline(s): return s.replace("{EX}","**EXAMPLE**")
out=[f"# {TITLE}","",f"*{SUBTITLE}*","",META,""]
prev=None
for idx,blk in enumerate(B):
    t=blk[0]
    nxt=B[idx+1][0] if idx+1<len(B) else None
    if t=="h1": out+=[f"## {blk[1]}",""]
    elif t=="p": out+=[md_inline(blk[1]),""]
    elif t=="bul": out+=[f"- {md_inline(x)}" for x in blk[1]]+[""]
    elif t=="num": out+=[f"{i}. {md_inline(x)}" for i,x in enumerate(blk[1],1)]+[""]
    elif t=="note": out+=[f"> **{blk[1]}**",""]
    elif t=="box": out+=[f"> ### {blk[1]}",">"]+sum([[f"> {md_inline(x)}",">"] for x in blk[2]],[])[:-1]+[""]
    elif t=="formula": out+=["```text"]+blk[1]+["```",""]
    elif t=="img": out+=[f"![{blk[2]}]({blk[1]})","",f"*{blk[2]}*",""]
    elif t=="table":
        hdr,rows=blk[1],blk[2]
        esc=lambda v: md_inline(v).replace("|","\\|")
        out+=["| "+" | ".join(hdr)+" |","| "+" | ".join("---" for _ in hdr)+" |"]
        out+=["| "+" | ".join(esc(v) for v in r)+" |" for r in rows]+[""]
for i,(txt,url) in enumerate(SOURCES,1): out.append(f"- [{i}] {txt} <{url}>")
out+=["",f"*{SOURCE_NOTE}*",""]
open("README.md","w").write("\n".join(out))
print("built")
