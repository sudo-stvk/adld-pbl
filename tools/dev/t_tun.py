import sys, time, subprocess; sys.path.insert(0,'.')
from circ import *
import os as _o; sys.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "..")); import config; LOGISIM_CMD = config.find_logisim_cmd()
def mk(mode):
    p=Project(); m=p.add(Circuit("main"),main=True); m.at(60,60)
    m.put("Wiring","Clock"); m.connect(m.comps[-1],0,"clk")
    m.const(1,16,"one"); m.reg("d","q","clk",16); m.adder("q","one","d",16)
    m.const(20000,16,"lim"); m.cmp_eq("q","lim","eq",16); m.pin_out("halt",1,net="eq")
    n=60
    if mode=="tunnel":
        m.col()
        prev="q"
        for i in range(n):
            m.not_(prev,f"n{i}",16); prev=f"n{i}"
        m.probe(prev,"END")
    else:
        # gates abutting: NOT size 30: in at -30, out at 0
        x0,y0=800,1000
        g=m.add("Gates","NOT Gate",x0,y0,width=16,facing="east",size="30"); m.connect(g,1,"q")
        for i in range(1,n):
            g=m.add("Gates","NOT Gate",x0+30*i,y0,width=16,facing="east",size="30")
        m.connect(g,0,"end"); m.probe("end","END")
    path=f"../build/t_{mode}.circ"; p.write(path)
    s=time.time(); subprocess.run(LOGISIM_CMD + ["-t","halt",path],capture_output=True,text=True,encoding="utf-8",errors="replace"); print(mode, round(time.time()-s,1))
mk("tunnel"); mk("direct")
