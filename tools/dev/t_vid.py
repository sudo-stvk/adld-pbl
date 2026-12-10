import sys; sys.path.insert(0,'.')
from circ import *
for mode in ("nowrite","write_black"):
    p=Project(); m=p.add(Circuit("main"),main=True); m.at(60,60)
    m.put("Wiring","Clock"); m.connect(m.comps[-1],0,"clk")
    m.const(1 if mode=="write_black" else 0,1,"z"); m.const(0,1,"we")
    m.const(3,5,"x"); m.const(4,5,"y"); m.const(0,24,"col")
    v=m.add("IO","RGB Video",600,600,width=32,height=32,scale=8,color="888 RGB (24 bit)",cursor="No Cursor")
    m.wire_up(v,{0:"z",1:"clk",2:"we",3:"x",4:"y",5:"col"})
    p.write(f"../build/t_vid_{mode}.circ")
