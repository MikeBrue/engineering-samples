# Shared content model for DOCX and Markdown output.
# Block types: ("h1",text) ("h2",text) ("p",text) ("bul",[..]) ("num",[..]) ("table",header,rows,widths) ("img",path,caption) ("box",title,[paras]) ("formula",[lines]) ("note",text)
# Inline markup: **bold**, {EX} -> EXAMPLE tag
TITLE = "Seeing Every Fault: Keyence Video-Integrated PLC Systems"
SUBTITLE = "A proposal to pilot video-synchronized fault recording on one production line"
META = "Prepared by Michael Brue, Controls and Test Engineer  |  December 2026  |  Draft for management review"

B = []
a = B.append
a(("h1","1. Executive summary"))
a(("p","Our hardest stoppages to fix are intermittent faults: a jam, a missed sensor or a mis-timed actuator that stops the line, gets cleared, and leaves no evidence behind. Engineers then wait for the fault to come back, and the line keeps paying for it."))
a(("p","Keyence's KV-8000 series PLC has a built-in **Machine Operation Recorder**. It records every PLC device value, the event log and camera video, and saves the moments before and after a fault. Engineers can then replay the video in step with the ladder logic and signal traces, one scan or one frame at a time [1][2][4][10]."))
a(("p","The payback depends on three plant numbers: downtime cost per hour, how often hard-to-find faults happen, and how much troubleshooting time each one costs us. Section 7 gives a payback model we can fill in with our own figures. With the example inputs used there, a pilot that costs less than about $94,000 pays for itself within three months. Every one of those inputs is marked {EX}."))
a(("box","The ask",[
 "Approve a 16-week pilot on the one line with the worst unplanned downtime. The pilot covers Keyence hardware and software at quoted price (Keyence does not publish US prices: **request quote**), about 80 hours of controls engineering for integration {EX}, an IT and security review, and short training for maintenance and engineering.",
 "At week 16 we report measured results against the success metrics in Section 10, and management decides whether to scale up, change course or stop."]))

a(("h1","2. The problem: faults nobody sees"))
a(("p","Most chronic downtime isn't one big breakdown. It's a repeating short stop that nobody understands. The usual pattern is:"))
a(("num",[
 "The line stops on a generic alarm such as \"jam\" or \"cycle timeout\".",
 "The operator clears it and restarts, which is the right call for production but wipes out the evidence.",
 "By the time maintenance or engineering arrives, the machine looks normal. The alarm history says **what** tripped but not **why**.",
 "The team guesses. They swap a sensor, adjust a timer, or stand at the machine with a phone camera waiting for the fault to come back.",
 "The fault recurs days later, and the cycle starts over."]))
a(("p","The costs: lost output on every recurrence, hours spent waiting, good parts replaced, corrective actions closed on a guess, and no evidence to show a customer who complains."))

a(("h1","3. What it is"))
a(("p","A video-integrated PLC is a controller that keeps a rolling record of everything it sees: every input, output and data value, plus camera video of the machine. When a fault happens, it saves the seconds before and after so the event can be replayed like a flight recorder. Keyence builds this into the KV-8000 series controller, and into the newer KV-X series, rather than selling it as a separate system [1][8]."))
a(("p","Published facts (copied from Keyence pages, not tested by us):"))
a(("table",["Item","What Keyence publishes","Source"],[
 ["Recorder function","KV-8000 series PLC with a built-in Machine Operation Recorder. Records all equipment data from devices, cameras and events before and after a shutdown.","[1][2]"],
 ["What is recorded","All inputs, outputs, Ethernet-connected devices and program objects, with device changes recorded every scan alongside the ladder program. Touch-panel operations and program changes are timestamped.","[3][7][9]"],
 ["Camera input unit","KV-CA02: 2 camera ports per unit, up to 4 units. Connectable CPUs are the KV-X series and KV-8000A.","[4]"],
 ["Cameras","KV-CA1H: 640 x 480, 10/30/120 fps, approx. 60° x 47° view, IP65F. KV-CA1W: 1280 x 960, 10/30 fps, approx. 180° x 150° view, IP65F.","[5][6]"],
 ["Video buffer","Approx. 3 minutes for one KV-CA1H at 30 fps and quality 3 (default). Varies with settings. Recorded video is cleared when power is turned off.","[4]"],
 ["Triggers","Save is triggered on a bit's rising or falling edge, with pre- and post-trigger times. Up to four recording IDs. Waveforms can be overlaid on a normal cycle for comparison.","[7][8][9][11]"],
 ["Replay","KV STUDIO (Ver.10 or later) Replay mode shows video, ladder, waveforms and event log in sync. Steps one scan or one frame at a time. Jumps to a fault from the event or error log. Can link HMI screens (VT STUDIO 7.10 or later).","[9][10]"],
 ["Viewer software","KV REPLAY VIEWER replays records without KV STUDIO, so programs can't be changed by mistake. Free download.","[7][9]"],
 ["Analysis and remote use","Relation mapping analyzes the ladder automatically and shows a tree of the devices related to a fault. Troubleshoot from the office or off-site. Records can be split or cut and sent by e-mail.","[1][2][3][9]"],
],[1.25,4.65,0.6]))

a(("h1","4. How it works"))
a(("img","architecture.png","Figure 1. System architecture: camera, PLC recorder, saved record and PC replay, triggered by a fault or alarm bit."))
a(("num",[
 "**Capture all the time.** The KV-CA02 cameras and the PLC recorder keep a rolling buffer of video and device values [1][4].",
 "**Trigger on the fault.** A chosen bit, such as a jam alarm, saves a set time before and after the trigger [9][11].",
 "**Store the record.** Each event is saved as its own record on the CPU's SD card (for example KV-M16G, 16 GB) or in CPU memory [7][11].",
 "**Replay on a PC.** KV STUDIO Replay mode or the free KV REPLAY VIEWER moves video, ladder state, signal traces and the event log together [7][10].",
 "**Act and verify.** After a fix, overlay new-cycle waveforms on a normal cycle to confirm it worked [7]."]))

a(("h1","5. Demo walkthrough (illustrative scenario)"))
a(("note","ILLUSTRATIVE SCENARIO. The machine, fault and times below are made up to show the workflow. They aren't measured results, and every duration is an EXAMPLE."))
a(("p","**Setting.** A case-packing line has a pusher that transfers cartons from the infeed conveyor into the packer. About twice a week it stops on \"Jam at transfer\". Each time the operator clears the carton and restarts within minutes, and nobody has seen the jam actually happen."))
a(("num",[
 "**The jam occurs** on night shift. The jam alarm bit triggers the recorder, which saves video from a KV-CA1H camera aimed at the transfer plus all device values around the stop.",
 "**The record is pulled up** next morning in KV REPLAY VIEWER. Clicking the jam alarm in the event log jumps straight to the trigger.",
 "**Step back frame by frame.** The video shows a carton reaching the transfer slightly skewed. Stepping back scan by scan, the ladder shows the pusher-extend output turning on while the carton-present photo-eye was still flickering.",
 "**Check the signals and events.** The waveform view shows supply air pressure dipping each time a neighboring station fires at the same moment. The event log shows that two days before the jams started, someone changed the pusher delay timer on the HMI.",
 "**Root cause and fix.** The shortened delay and the shared-air pressure dip together let the pusher fire on a carton that wasn't seated yet. Corrective action: restore the delay, add a debounce on the photo-eye, and fix the air supply. Overlaying new cycles on a normal cycle confirms the fix."]))
a(("table",["Step","Today (EXAMPLE)","With video recorder (EXAMPLE)"],[
 ["Time to identify the root cause","3 recurrences over about 2 weeks","First recorded event, reviewed in about 30 minutes"],
 ["Downtime spent on diagnosis","About 6 hours in total","Less than 1 hour"],
 ["Engineering hours","About 10 hours, including waiting at the machine","About 2 hours"],
 ["Proof for the corrective action","\"Not seen since\"","Before and after recordings plus normal-cycle comparison"],
],[1.9,2.2,2.4]))

a(("h1","6. Where it pays off"))
a(("table",["Area","How the recorder helps","What we would measure"],[
 ["Downtime","Faults are diagnosed from the first recorded event instead of waiting for recurrence.","MTTR on target faults; downtime hours per month"],
 ["Repeat faults","Real root cause means fewer \"fixed\" faults that come back.","Repeat-fault count per month"],
 ["Root cause and corrective action","Video plus signal evidence backs root-cause reports and verifies fixes.","Percent of faults with a confirmed root cause; time to close corrective actions"],
 ["Quality and customer complaints","Recordings show what happened to product at a given time.","Complaints answered with objective evidence"],
 ["Training and remote support","Real recorded faults become training clips. Records can be reviewed off-site or sent to the machine builder [3][9].","Training clips created; technician time to diagnose"],
],[1.5,3.0,2.0]))

a(("h1","7. Cost and benefit"))
a(("p","The model is deliberately simple so the plant can drop in its own numbers. Every value below marked {EX} is a placeholder, not data. Replace it with the pilot line's real figures from the downtime and maintenance records."))
a(("table",["Symbol","Input","Example value","Status"],[
 ["C","Downtime cost per hour on the pilot line (lost margin, labor, scrap)","$5,000 per hour","EXAMPLE, fill in"],
 ["N","Hard-to-diagnose fault events per month on the pilot line","8 per month","EXAMPLE, fill in"],
 ["t","Downtime saved per fault (faster diagnosis, no waiting for recurrence)","0.75 hour","EXAMPLE, fill in"],
 ["h","Engineering and technician hours saved per fault","2 hours","EXAMPLE, fill in"],
 ["R","Loaded labor rate","$90 per hour","EXAMPLE, fill in"],
 ["F, T_r","Repeat faults avoided per month, and downtime per repeat fault","2 per month, 1.5 hours","EXAMPLE, fill in"],
 ["H","Keyence hardware and software for the pilot line","Request quote","Quote needed"],
 ["I","Integration: engineering hours x R","80 hours x $90 = $7,200","EXAMPLE, fill in"],
 ["T","Training: people x hours x rate","8 x 4 hours x $60 = $1,920","EXAMPLE, fill in"],
],[0.6,3.2,1.75,0.95]))
a(("formula",[
 "Annual downtime savings     S_dt  = 12 x N x t x C",
 "Annual labor savings        S_lab = 12 x N x h x R",
 "Repeat-fault savings        S_rep = 12 x F x T_r x C   (optional; left out of the base case)",
 "Annual benefit              B     = S_dt + S_lab  (+ S_rep)",
 "Pilot cost                  P     = H + I + T",
 "Payback (months)                  = P / (B / 12)",
 "Downtime hours to break even      = P / C"]))
a(("p","**Worked example with EXAMPLE inputs (base case, no repeat-fault savings):**"))
a(("bul",[
 "S_dt = 12 x 8 x 0.75 x $5,000 = **$360,000 per year**. S_lab = 12 x 8 x 2 x $90 = **$17,280 per year**.",
 "B = **$377,280 per year**, or $31,440 per month. S_rep would add 12 x 2 x 1.5 x $5,000 = $180,000 per year if the repeat-fault estimate holds.",
 "Soft costs I + T = $9,120. The pilot pays back within **3 months** if the total P stays below $94,320, which means the hardware quote H stays below about **$85,200**. It pays back within 12 months if H is below about $368,000.",
 "Plain terms: each hour of line downtime avoided is worth C. The pilot breaks even once it has saved P / C hours of downtime."]))
a(("p","**Sensitivity of annual downtime savings S_dt** (N = 8 per month {EX}). The table shows how strongly the result depends on downtime cost and time saved per fault. For context, Siemens' 2024 survey puts the cost of a lost hour at large plants anywhere from about $36,000 (consumer goods) to $2.3 million (automotive) [12]. A single line will usually be lower, which is why the plant's own figure must replace the example."))
a(("table",["Downtime cost C (EXAMPLE)","t = 0.25 h saved","t = 0.75 h saved","t = 1.5 h saved"],[
 ["$1,000 per hour","$24,000","$72,000","$144,000"],
 ["$5,000 per hour","$120,000","$360,000","$720,000"],
 ["$20,000 per hour","$480,000","$1,440,000","$2,880,000"],
],[2.0,1.5,1.5,1.5]))
a(("p","**Published price reference.** Keyence does not publish US prices, so H must come from a quote (**request quote**). For a rough sense of scale only, Keyence Japan lists yen prices for the Japanese market: KV-8000 CPU ¥295,000, KV-CA02 camera input unit ¥83,600, KV-CA1H camera ¥128,000, KV-CA1W camera ¥152,000, KV-M16G SD card ¥116,000 and KV STUDIO site license ¥182,000. KV REPLAY VIEWER is a free download [7]. Don't convert these or use them for budgeting, and confirm the CPU variant (KV-8000A or KV-X) in the quote."))
a(("h1","8. Comparison with today's approach and generic data loggers"))
a(("p","A qualitative comparison. The data-logger column describes a typical tag-based logger without video, and real products vary."))
a(("table",["Capability","Manual logs and alarm history","Standalone cameras","Generic data logger","Keyence video PLC"],[
 ["Shows what physically happened","No","Yes","No","Yes"],
 ["PLC I/O state at the moment of the fault","Alarm only","No","Sampled tags","Every device, every scan [7]"],
 ["Video lined up with signals","No","Manual, by clock","No video","Automatic, synced replay [10]"],
 ["Catches very short events","No","Depends on frame rate","Depends on sample rate","Scan-level device data; up to 120 fps video (KV-CA1H) [5]"],
 ["Records operator and HMI changes","Only if written down","Visible only if in frame","Sometimes","Yes, timestamped [3]"],
 ["Steps through the ladder logic at the fault","No","No","No","Yes, Replay mode [10]"],
 ["Works with any PLC brand","Yes","Yes","Usually","No: needs a KV-8000A or KV-X controller [4]"],
 ["Effort per investigation","High","Medium to high","Medium","Low, starting from the event log"],
],[1.75,1.15,1.05,1.05,1.5]))

a(("h1","9. Risks and requirements"))
a(("table",["Topic","Risk","Requirement or mitigation"],[
 ["Controller platform","The recorder only works on a KV-8000A or KV-X controller [4][10]. A line running another PLC brand would need a controller change or an added Keyence controller.","Pick a pilot line that already runs Keyence, or scope the controller change explicitly in the quote. This is the biggest cost and schedule driver."],
 ["Camera placement","Wrong angle, too close, glare or dirt makes the video useless.","Do a site survey for each fault zone. KV-CA1H needs 200 mm or more from the target, KV-CA1W 100 mm or more [5][6]. Both are IP65F. Cables are 5, 10 or 20 m [4]. Mount on rigid, vibration-isolated brackets away from operator touch points. Aim at the machine, not at operators, and brief HR if site policy requires it."],
 ["Scan time","Recording all devices adds to PLC scan time [11].","Measure scan time before and after. Limit recorded devices if needed. Keyence says the KV-X cuts recorder processing time to about one tenth of the KV-8000's [8]."],
 ["Storage and retention","SD cards fill up, and the video buffer is only about 3 minutes [4][7].","Size the SD card. Set pre- and post-trigger windows. Define a retention and offload policy (for example, a weekly copy to a share)."],
 ["Power loss","Recorded video is cleared at power-off [4], so a power-loss fault may not be captured.","Ask Keyence how to handle this (for example, a control-panel UPS). Keep power-loss events out of the pilot metrics unless they're covered."],
 ["Network and IT security","Remote access to PLC records from office PCs crosses the OT/IT boundary.","Get IT and security review before install. Keep the PLC on a segmented OT network and copy records out through an approved path. Use KV REPLAY VIEWER for read-only review [9]."],
 ["Panel heat and environment","The added unit and cameras draw power and add heat. The KV-CA02 needs a panel without dust or corrosive gas [4].","Add the KV-CA02 (260 mA or less internal) and each camera (70 mA or less) to the panel heat budget [4][5]. Confirm panel ambient stays within 0 to 55 °C for the unit and 0 to 50 °C at the cameras [4][5]."],
 ["Training and adoption","Tools that nobody opens deliver nothing.","Give technicians and engineers 2 to 4 hours of hands-on training {EX}. Make reviewing the recording a standard first step in the downtime response."],
],[1.2,2.3,3.0]))

a(("h1","10. Recommendation and pilot plan"))
a(("p","**Recommendation:** run a 16-week pilot on the single line with the most unplanned downtime hours over the last 6 to 12 months. Prefer a line that already uses a Keyence KV-8000A or KV-X controller, or one with a controller upgrade already planned. Focus the cameras on the two or three fault zones that cause most of the stops."))
a(("table",["Success metric","Baseline","Pilot target"],[
 ["MTTR for target faults","Fill in from records","30% reduction {EX}"],
 ["Repeat occurrences of target faults","Fill in from records","50% reduction {EX}"],
 ["Faults with root cause confirmed within one shift","Fill in from records","80% or more {EX}"],
 ["Unplanned downtime hours per month on the pilot line","Fill in from records","Downward trend, reported monthly"],
 ["PLC scan-time increase","Measure before install","Within the line's cycle-time margin"],
],[2.9,1.8,1.8]))
a(("table",["Weeks","Activity (owner). Weeks are planning examples and depend on lead time and planned downtime."],[
 ["0","Management approves the pilot (management)"],
 ["1 to 2","Pick the line from downtime data, set baselines, get Keyence demo and quote (controls)"],
 ["3 to 4","IT and security review, camera site survey, panel heat check, order hardware (controls, IT, maintenance)"],
 ["5 to 6","Install and configure in planned downtime, set triggers, measure scan time, train (controls, maintenance)"],
 ["7 to 15","Run the pilot, review every recorded target fault, track metrics weekly (controls, maintenance, production)"],
 ["16","Results report and scale, change or stop decision (controls, management)"],
],[0.8,5.7]))

a(("h1","11. Sources"))
SOURCES = [
 ("Keyence America, \"Programmable Logic Controller KV-8000 series\" product page.","https://www.keyence.com/products/controls/plc-building-block-type/kv-8000/"),
 ("Keyence America, \"Built-in Machine Operation Recorder, KV-8000 Series\" landing page.","https://www.keyence.com/landing/controls/lp_machine-operation-recorder_01133843.jsp"),
 ("Keyence America, \"Operation Recorder, KV-8000 Series\" landing page.","https://www.keyence.com/landing/controls/lp_operation-recorder_01100228.jsp"),
 ("Keyence America, \"Camera input unit KV-CA02\" specifications.","https://www.keyence.com/products/controls/plc-building-block-type/kv-x/models/kv-ca02/"),
 ("Keyence America, \"Compact standard camera KV-CA1H\" specifications.","https://www.keyence.com/products/controls/plc-building-block-type/kv-x/models/kv-ca1h/"),
 ("Keyence America, \"Wide-field high-resolution camera KV-CA1W\" specifications.","https://www.keyence.com/products/controls/plc-building-block-type/kv-x/models/kv-ca1w/"),
 ("Keyence Japan, \"KV-8000 series\" product page (system configuration, SD cards, KV REPLAY VIEWER, JPY price list), in Japanese.","https://www.keyence.co.jp/products/controls/plc-building/kv-8000/"),
 ("Keyence Japan, \"KV-X series\" product page (recorder processing time, cycle recording), in Japanese.","https://www.keyence.co.jp/products/controls/plc-building/kv-x/"),
 ("Keyence, KV-8000 series catalog (Keyence publication, distributor-hosted PDF).","https://codienhaiau.com/wp-content/uploads/2022/01/Catalog-plc-keyence-kv-8000.pdf"),
 ("Keyence, KV STUDIO Ver.11 User's Manual, Chapter 10 \"Operation Record/Replay\" (third-party hosted copy).","https://studylib.net/doc/27901197/kv-studio"),
 ("Denki Sekkeijin (secondary), \"How to use the KV-8000 operation recorder\", August 2024, in Japanese.","https://denkisekkeijin.com/keyence_plc/kv_8000/kv8000_drive_recorder/"),
 ("Siemens / Senseye, \"The True Cost of Downtime 2024\".","https://assets.new.siemens.com/siemens/assets/api/uuid:1b43afb5-2d07-47f7-9eb7-893fe7d0bc59/TCOD-2024_original.pdf"),
]
SOURCE_NOTE = "Product facts were checked against the pages above on December 15, 2026. Specifications, availability and prices can change, so confirm them with Keyence before ordering."
