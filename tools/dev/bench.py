import sys, os, time, subprocess
sys.path.insert(0,'.'); sys.path.insert(0,'..')
import build_circuit as B
from circ import Circuit, Project
import os as _o; sys.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "..")); import config; LOGISIM_CMD = config.find_logisim_cmd()
full = B.build([0xF000])
N=20000
T0=float(os.environ.get("T0","2"))
names = sys.argv[1:] or ["ALU16","TMR_ALU","ECC_ENC","ECC_DEC","ECC_RAM","REGFILE","CONTROL"]
for nm in names:
    P = Project()
    for c in full.circuits:
        if c.name == "main": continue
        P.add(c)
        if c.name == nm: break
    sub = [c for c in P.circuits if c.name == nm][0]
    m = P.add(Circuit("main"), main=True)
    m.at(60,60)
    m.put("Wiring","Clock"); m.connect(m.comps[-1],0,"clk")
    m.const(1,16,"one"); m.reg("d","q","clk",16); m.adder("q","one","d",16)
    m.const(N,16,"lim"); m.cmp_eq("q","lim","eq",16); m.pin_out("halt",1,net="eq")
    m.col()
    u = m.putsub(sub)
    m.col()
    for i,(dx,dy,w,t) in enumerate(sub._geom["ends"]):
        tip = sub._geom["tips"][i]
        if t == 1 or t == 3:  # input
            if tip == "clk": m.connect(u,i,"clk"); continue
            b = m.put("Wiring","Bit Extender", in_width=16, out_width=w, type="zero") if w != 16 else None
            if b: m.wire_up(b,{1:"q",0:f"in{i}"}); m.connect(u,i,f"in{i}")
            else: m.connect(u,i,"q")
        else:
            m.connect(u,i,f"out{i}")
            m.probe(f"out{i}", f"P{i}")
    path = f"../build/bench_{nm}.circ"; P.write(path)
    s=time.time(); subprocess.run(LOGISIM_CMD + ["-t","halt",path],capture_output=True,text=True,encoding="utf-8",errors="replace"); e=time.time()-s
    print(f"{nm:10s} {e:5.1f}s for {N} cycles  (~{N/max(e-T0,0.1):.0f} Hz)", flush=True)
