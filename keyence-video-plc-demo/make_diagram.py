from PIL import Image, ImageDraw, ImageFont
S=2  # scale
W,H=1600*S,820*S
img=Image.new("RGB",(W,H),"white"); d=ImageDraw.Draw(img)
F="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"; FB="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
def f(sz,b=False): return ImageFont.truetype(FB if b else F, sz*S)
NAVY=(31,56,100); BLUE=(222,234,246); GREEN=(226,239,218); ORANGE=(252,228,214); GREY=(90,90,90); RED=(192,0,0)
def box(x,y,w,h,fill,title,lines,tsz=22,lsz=17):
    d.rounded_rectangle([x*S,y*S,(x+w)*S,(y+h)*S],radius=14*S,fill=fill,outline=NAVY,width=3*S)
    d.text(((x+w/2)*S,(y+14)*S),title,font=f(tsz,True),fill=NAVY,anchor="ma")
    yy=y+14+tsz+12
    for ln in lines:
        d.text(((x+w/2)*S,yy*S),ln,font=f(lsz),fill=(30,30,30),anchor="ma"); yy+=lsz+7
def arrow(x1,y1,x2,y2,label=None,col=NAVY,lx=0,ly=-26):
    d.line([x1*S,y1*S,x2*S,y2*S],fill=col,width=4*S)
    import math
    a=math.atan2(y2-y1,x2-x1); L=18
    p=[(x2*S,y2*S),((x2-L*math.cos(a-0.4))*S,(y2-L*math.sin(a-0.4))*S),((x2-L*math.cos(a+0.4))*S,(y2-L*math.sin(a+0.4))*S)]
    d.polygon(p,fill=col)
    if label: d.text((((x1+x2)/2+lx)*S,((y1+y2)/2+ly)*S),label,font=f(15),fill=GREY,anchor="ma")
d.text((W/2,22*S),"Video-integrated PLC: how a fault gets recorded and replayed",font=f(30,True),fill=NAVY,anchor="ma")
# column headers
for x,t in [(170,"1. MACHINE / LINE"),(760,"2. PLC (RECORDER)"),(1350,"3. STORAGE AND REPLAY")]:
    d.text((x*S,78*S),t,font=f(19,True),fill=GREY,anchor="ma")
# col1
box(30,135,280,140,ORANGE,"Cameras",["KV-CA1H (640 x 480)","or KV-CA1W (1280 x 960)","aimed at the fault zone"])
box(30,300,280,150,ORANGE,"Sensors, I/O, drives",["photo-eyes, valves,","servos, analog values","(all PLC devices)"])
box(30,485,280,150,ORANGE,"HMI touch panel",["operator actions and","setting changes are","logged as events"])
# col2 big
d.rounded_rectangle([400*S,110*S,1120*S,660*S],radius=18*S,fill=(245,248,252),outline=NAVY,width=4*S)
d.text((760*S,122*S),"Keyence KV-8000A (or KV-X) PLC",font=f(24,True),fill=NAVY,anchor="ma")
box(430,165,660,120,BLUE,"KV-CA02 camera input unit",["2 camera ports per unit, up to 4 units per CPU","rolling video buffer: approx. 3 min (1 camera, 30 fps, default quality)"],tsz=20,lsz=16)
box(430,305,660,140,BLUE,"CPU operation recorder",["records every device value on every scan,","plus the event / error log and program data,","time-aligned with the camera video"],tsz=20,lsz=16)
arrow(760,285,760,305)
d.rounded_rectangle([430*S,465*S,1090*S,645*S],radius=14*S,fill=(255,242,204),outline=RED,width=3*S)
d.text((760*S,477*S),"Trigger: fault or alarm bit turns ON",font=f(21,True),fill=RED,anchor="ma")
for i,t in enumerate(["On the trigger the PLC saves a set time BEFORE and AFTER the fault",
                      "(pre- and post-trigger times are set in KV STUDIO).",
                      "Up to 4 recording setups (IDs), e.g. fault capture + cycle capture."]):
    d.text((760*S,(514+i*26)*S),t,font=f(16),fill=(30,30,30),anchor="ma")
y=608; d.line([470*S,y*S,1050*S,y*S],fill=GREY,width=3*S)
d.rectangle([520*S,(y-10)*S,880*S,(y+10)*S],fill=(189,215,238),outline=NAVY,width=2*S)
d.rectangle([880*S,(y-10)*S,990*S,(y+10)*S],fill=(197,224,180),outline=NAVY,width=2*S)
d.line([880*S,(y-20)*S,880*S,(y+20)*S],fill=RED,width=4*S)
d.text((700*S,(y+13)*S),"before fault",font=f(13),fill=GREY,anchor="ma")
d.text((935*S,(y+13)*S),"after",font=f(13),fill=GREY,anchor="ma")
# col3
box(1210,150,340,170,GREEN,"Saved operation record",["CPU SD card or CPU memory","one folder per event (record.TMN)","industrial SD cards,","e.g. KV-M16G / KV-M4G"],lsz=16)
box(1210,390,340,250,GREEN,"Engineering PC",["KV STUDIO Replay mode, or","free KV REPLAY VIEWER:","video + ladder + waveforms","+ event log, all in sync;","step one scan or one frame;","jump to the fault from the log"])
arrow(310,225,430,225,"video",ly=-24)
arrow(310,375,430,375,"I/O, data",ly=-24)
arrow(310,560,430,430,"events",lx=-28,ly=-10)
arrow(1120,235,1210,235)
arrow(1380,320,1380,390,"via SD card or network",lx=92,ly=-10)
d.text((W/2,700*S),"Simplified view based on Keyence published product information (sources [1]-[7]). Camera count, buffer length and",font=f(15),fill=GREY,anchor="ma")
d.text((W/2,724*S),"pre/post-trigger times depend on settings; confirm the exact configuration with Keyence for the pilot line.",font=f(15),fill=GREY,anchor="ma")
img=img.crop((0,0,W,750*S))
img.save("/workspace/keyence_doc/architecture.png",dpi=(300,300))
