"""
Tiny Logisim-Evolution 3.7.2 .circ writer.

Every component is placed on a grid; each pin is connected by a short wire stub
to a *tunnel* carrying a net name.  Pin geometry comes from Logisim itself
(tools/Probe.java), so connections are exact.
"""
import json, os, subprocess, html

HERE = os.path.dirname(os.path.abspath(__file__))
import config  # locates Logisim + Java (LOGISIM_JAR env var, logisim.local file, or auto-search)


def _java_cmd(*args):
    """java command line with the Logisim jar + compiled helper tools on the classpath"""
    config.ensure_tools_compiled()
    req = config.jar_min_java(config.find_jar())
    return [config.java_tool("java", min_version=req), "-Djava.awt.headless=true", "-cp", config.classpath()] + list(args)
CACHE_FILE = os.path.join(HERE, "probe_cache.json")

LIBS = {"Wiring": "0", "Gates": "1", "Plexers": "2", "Arithmetic": "3", "Memory": "4", "IO": "5"}
LIB_DESC = {"0": "#Wiring", "1": "#Gates", "2": "#Plexers", "3": "#Arithmetic", "4": "#Memory", "5": "#I/O"}

_cache = json.load(open(CACHE_FILE)) if os.path.exists(CACHE_FILE) else {}


def _key(lib, name, attrs):
    return lib + "|" + name + "|" + ";".join(f"{k}={v}" for k, v in sorted(attrs.items()) if k not in ("label", "contents", "labelfont"))


_proc = None


def _close_probe():
    if _proc is not None:
        try:
            _proc.stdin.close()
            _proc.wait(timeout=5)
        except Exception:
            _proc.kill()


import atexit
atexit.register(_close_probe)


def _probe_proc():
    global _proc
    if _proc is None:
        _proc = subprocess.Popen(_java_cmd("Probe"), stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                 cwd=HERE, bufsize=1)
    return _proc


def probe_many(specs):
    todo = [s for s in specs if _key(*s) not in _cache]
    for s in todo:
        p = _probe_proc()
        p.stdin.write(_key(*s) + chr(10))
        p.stdin.flush()
        line = p.stdout.readline()
        o = json.loads(line)
        if "error" in o:
            raise RuntimeError(f"probe {s}: {o['error']}")
        _cache[_key(*s)] = o
    if todo:
        json.dump(_cache, open(CACHE_FILE, "w"))


def _decode(text, i):
    # JSON strings from probe can contain raw newlines (ROM contents); escape them.
    depth, j, ins, esc = 0, i, False, False
    while True:
        c = text[j]
        if ins:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                ins = False
        else:
            if c == '"':
                ins = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    break
        j += 1
    chunk = text[i:j + 1].replace("\n", "\\n")
    return json.loads(chunk), j + 1


def _known_geom(lib, name, attrs):
    """Exact deterministic Logisim 3.7.2-5.0.0 geometry for common primitives (zero javac needed)."""
    if lib == "Wiring" and name == "Constant" and attrs.get("facing", "east") == "east":
        w = int(attrs.get("width", "1"))
        bw = 14 if w <= 4 else (21 if w <= 8 else (35 if w <= 16 else 49))
        return {"ends": [[0, 0, w, 2]], "tips": [""], "bounds": [-bw, -8, bw, 16], "attrs": dict(attrs)}
    if lib == "Wiring" and name == "Tunnel":
        w = int(attrs.get("width", "1"))
        f = attrs.get("facing", "east")
        bmap = {"east": [-18, -11, 19, 22], "west": [0, -11, 18, 22],
                "north": [-8, 0, 16, 24], "south": [-8, -24, 16, 25]}
        if f in bmap:
            return {"ends": [[0, 0, w, 3]], "tips": [""], "bounds": bmap[f], "attrs": dict(attrs)}
    if lib == "Wiring" and name == "Splitter" and attrs.get("facing", "east") == "east" and attrs.get("appear", "left") == "left":
        inc = int(attrs.get("incoming", "2"))
        fan = int(attrs.get("fanout", "2"))
        cnts = [0] * fan
        for b in range(inc):
            v = attrs.get(f"bit{b}", "0")
            if v != "none":
                cnts[int(v)] += 1
        ends = [[0, 0, inc, 3]] + [[20, -10 * (fan - gi), cnts[gi], 3] for gi in range(fan)]
        return {"ends": ends, "tips": [""] * (fan + 1), "bounds": [0, -10 * fan, 21, 10 * fan + 1], "attrs": dict(attrs)}
    if lib == "Wiring" and name == "Bit Extender":
        iw, ow = int(attrs.get("in_width", "8")), int(attrs.get("out_width", "16"))
        return {"ends": [[0, 0, ow, 2], [-40, 0, iw, 1]], "tips": ["", ""], "bounds": [-40, -20, 40, 40], "attrs": dict(attrs)}
    if lib == "Plexers" and name == "Decoder" and attrs.get("facing", "east") == "east" and attrs.get("enable", "true") == "true":
        s = int(attrs.get("select", "1"))
        n = 1 << s
        ends = [[20, -10 * (n - i), 1, 2] for i in range(n)] + [[0, 0, s, 1], [-10, 0, 1, 1]]
        tips = [f"Output {i}" for i in range(n)] + ["Select", "Enable"]
        return {"ends": ends, "tips": tips, "bounds": [-20, -10 * (n + 1), 40, 10 * (n + 2)], "attrs": dict(attrs)}
    if lib == "Plexers" and name == "Multiplexer" and attrs.get("facing", "east") == "east" and attrs.get("enable", "false") == "false":
        s, w = int(attrs.get("select", "1")), int(attrs.get("width", "1"))
        if s == 1:
            return {"ends": [[-30, -10, w, 1], [-30, 10, w, 1], [-20, 20, 1, 1], [0, 0, w, 2]],
                    "tips": ["Input 0", "Input 1", "Select", "Output"], "bounds": [-30, -20, 30, 40], "attrs": dict(attrs)}
        if s == 2:
            return {"ends": [[-40, -20, w, 1], [-40, -10, w, 1], [-40, 0, w, 1], [-40, 10, w, 1], [-20, 20, 2, 1], [0, 0, w, 2]],
                    "tips": ["Input 0", "Input 1", "Input 2", "Input 3", "Select", "Output"], "bounds": [-40, -30, 40, 60], "attrs": dict(attrs)}
    if lib == "Arithmetic" and name == "Comparator":
        w = int(attrs.get("width", "8"))
        return {"ends": [[-40, -10, w, 1], [-40, 10, w, 1], [0, -10, 1, 2], [0, 0, 1, 2], [0, 10, 1, 2]],
                "tips": ["A", "B", "Greater", "Equal", "Less"], "bounds": [-40, -20, 40, 40], "attrs": dict(attrs)}
    if lib == "Memory" and name == "Register":
        w = int(attrs.get("width", "8"))
        return {"ends": [[60, 30, w, 2], [0, 30, w, 1], [0, 70, 1, 1], [30, 90, 1, 1], [0, 50, 1, 1]],
                "tips": ["Output", "Data", "Clock", "Clear", "Enable"], "bounds": [0, 0, 60, 90], "attrs": dict(attrs)}
    if lib == "IO" and name == "RGB Video":
        vw, vh, sc = int(attrs.get("width", "32")), int(attrs.get("height", "32")), int(attrs.get("scale", "8"))
        bw, bh = max(vw * sc + 14, 100), max(vh * sc + 14, 20)
        xb, yb = (vw - 1).bit_length(), (vh - 1).bit_length()
        cb = 24 if "24" in attrs.get("color", "24") else 16
        return {"ends": [[0, 0, 1, 1], [10, 0, 1, 1], [20, 0, 1, 1], [40, 0, xb, 1], [50, 0, yb, 1], [60, 0, cb, 1]],
                "tips": [], "bounds": [-30, -bh, bw, bh], "attrs": dict(attrs)}
    if lib == "Gates" and name in ("AND Gate", "OR Gate", "NAND Gate") and attrs.get("facing", "east") == "east":
        ins, w = int(attrs.get("inputs", "2")), int(attrs.get("width", "1"))
        sz = int(attrs.get("size", "50"))
        if sz == 50 and ins in (2, 3, 4):
            # Logisim 50-px gate input y offsets: 2->(-20,+20), 3->(-20,0,+20), 4->(-20,-10,+10,+20)
            yoffs = {2: (-20, 20), 3: (-20, 0, 20), 4: (-20, -10, 10, 20)}[ins]
            dx = -60 if name == "NAND Gate" else -50
            ends = [[0, 0, w, 2]] + [[dx, dy, w, 1] for dy in yoffs]
            return {"ends": ends, "tips": [""] * (ins + 1), "bounds": [dx, -25, -dx, 50], "attrs": dict(attrs)}
    return None


def geom(lib, name, attrs):
    k = _key(lib, name, attrs)
    if k not in _cache:
        kg = _known_geom(lib, name, attrs)
        if kg is not None:
            _cache[k] = kg
            json.dump(_cache, open(CACHE_FILE, "w", encoding="utf-8"))
        else:
            probe_many([(lib, name, attrs)])
    return _cache[k]


class Comp:
    def __init__(self, circ, lib, name, x, y, attrs, sub=None):
        self.circ, self.lib, self.name, self.x, self.y = circ, lib, name, x, y
        self.attrs = {k: str(v) for k, v in attrs.items()}
        self.sub = sub
        if sub is not None:
            self.g = sub.geometry()
        else:
            self.g = geom(lib, name, self.attrs)

    def end(self, i):
        dx, dy, w, t = self.g["ends"][i]
        return self.x + dx, self.y + dy, w

    def port(self, key):
        """index by int or by tooltip/label prefix"""
        if isinstance(key, int):
            return key
        tips = self.g.get("tips", [])
        for i, t in enumerate(tips):
            if t == key:
                return i
        for i, t in enumerate(tips):
            if t.split(":")[0].strip() == key:
                return i
        raise KeyError(f"{self.name}: no port {key!r}; ports={tips}")


def comp_side(comp, i):
    if comp.sub is not None:
        return comp.g["sides"][i]
    if comp.name == "Splitter":
        f = comp.attrs.get("facing", "east")
        back = {"east": "W", "west": "E", "north": "S", "south": "N"}[f]
        fwd = {"east": "E", "west": "W", "north": "N", "south": "S"}[f]
        return back if i == 0 else fwd
    dx, dy, w, t = comp.g["ends"][i]
    bx, by, bw, bh = comp.g["bounds"]
    d = {"W": abs(dx - bx), "E": abs(dx - (bx + bw)), "N": abs(dy - by), "S": abs(dy - (by + bh))}
    return min(d, key=d.get)


class Circuit:
    def __init__(self, name):
        self.name = name
        self.comps, self.wires, self.texts = [], [], []
        self.used_points = {}
        self.nets = {}  # label -> width

    # ---- auto layout: columns ----------------------------------------------------------------
    def at(self, x, y):
        self.cx = (x + 9) // 10 * 10
        self.cy = (y + 9) // 10 * 10
        self.y0 = self.cy
        self.colw = 0

    def col(self, gap=360):
        self.cx = (self.cx + self.colw + gap + 9) // 10 * 10
        self.cy = self.y0
        self.colw = 0

    def _put(self, g, gap):
        bx, by, bw, bh = g["bounds"]
        x = self.cx - bx
        y = self.cy - by
        x = (x + 9) // 10 * 10
        y = (y + 9) // 10 * 10
        self.cy = y + by + bh + gap
        self.cy = (self.cy + 9) // 10 * 10
        self.colw = max(self.colw, bw)
        return x, y

    def put(self, lib, name, gap=90, **attrs):
        g = geom(lib, name, {k: str(v) for k, v in attrs.items()})
        x, y = self._put(g, gap)
        return self.add(lib, name, x, y, **attrs)

    def putsub(self, sub, gap=90, label=""):
        x, y = self._put(sub.geometry(), gap)
        return self.addsub(sub, x, y, label)

    # ---- placement -------------------------------------------------------------------------
    def add(self, lib, name, x, y, **attrs):
        c = Comp(self, lib, name, x, y, attrs)
        self.comps.append(c)
        return c

    def addsub(self, sub, x, y, label=""):
        c = Comp(self, None, sub.name, x, y, {"label": label} if label else {}, sub=sub)
        self.comps.append(c)
        return c

    def text(self, x, y, s, size=16, bold=True):
        self.texts.append(((x + 9) // 10 * 10, (y + 9) // 10 * 10, s, size, bold))

    def wire(self, a, b):
        if a != b:
            self.wires.append((a, b))

    # ---- connect a pin to a named net through a tunnel -------------------------------------
    def connect(self, comp, port, net, stub=None, side=None, labelfont="SansSerif plain 10", before_comp=False):
        i = comp.port(port)
        x, y, w = comp.end(i)
        if w == 0:  # width-agnostic (probe)
            w = self.nets[net]
        if net in self.nets and self.nets[net] != w:
            raise ValueError(f"[{self.name}] net {net} width {self.nets[net]} vs {comp.name}.{port} width {w}")
        self.nets[net] = w
        if side is None:
            side = comp_side(comp, i)
        if stub is None:
            # alternate stub length when neighbouring pins on the same side are close together
            same = []
            for j in range(len(comp.g["ends"])):
                if comp_side(comp, j) == side:
                    ex, ey, _ = comp.end(j)
                    same.append(ey if side in "WE" else ex)
            same = sorted(set(same))
            me = y if side in "WE" else x
            k = same.index(me)
            close = any(abs(same[t + 1] - same[t]) < 20 for t in range(len(same) - 1))
            stub = 20 if (not close or k % 2 == 0) else 80
        if os.environ.get("SSX_NOSTUB"):
            stub = 0
        dx, dy = {"W": (-stub, 0), "E": (stub, 0), "N": (0, -stub), "S": (0, stub)}[side]
        tx, ty = x + dx, y + dy
        self.wire((x, y), (tx, ty))
        facing = {"W": "east", "E": "west", "N": "south", "S": "north"}[side]
        tun = Comp(self, "Wiring", "Tunnel", tx, ty,
                   {"facing": facing, "width": w, "label": net, "labelfont": labelfont})
        if before_comp and comp in self.comps:
            self.comps.insert(self.comps.index(comp), tun)
        else:
            self.comps.append(tun)
        return (tx, ty)

    def wire_up(self, comp, mapping):
        for port, net in mapping.items():
            self.connect(comp, port, net)
        return comp

    def mk(self, lib, name, gap=90, xy=None, **attrs):
        """place at explicit xy, else with the column cursor"""
        if xy is not None:
            return self.add(lib, name, xy[0], xy[1], **attrs)
        return self.put(lib, name, gap=gap, **attrs)

    # ---- helpers for common parts (all auto-placed unless xy=...) -------------------------------
    def pin_in(self, label, width=1, net=None, xy=None, gap=50):
        c = self.mk("Wiring", "Pin", xy=xy, gap=gap, width=width, label=label, facing="east", appearance="classic")
        self.connect(c, 0, net or label)
        return c

    def pin_out(self, label, width=1, net=None, xy=None, gap=50):
        c = self.mk("Wiring", "Pin", xy=xy, gap=gap, width=width, label=label, facing="west", output="true",
                    appearance="classic")
        self.connect(c, 0, net or label)
        return c

    def const(self, value, width, net, xy=None, gap=40):
        c = self.mk("Wiring", "Constant", xy=xy, gap=gap, width=width, value=hex(value), facing="east")
        self.connect(c, 0, net)
        return c

    def split(self, bus, width, bits, xy=None):
        """Splitter: bus <-> one net per bit. bits[i] = net for bit i (None = unused)."""
        attrs = {"facing": "east", "fanout": width, "incoming": width, "appear": "left"}
        for b in range(width):
            attrs[f"bit{b}"] = b
        c = self.mk("Wiring", "Splitter", xy=xy, **attrs)
        self.connect(c, 0, bus, stub=20)
        for b, n in enumerate(bits):
            if n is not None:
                self.connect(c, 1 + b, n)
        return c

    def splitg(self, bus, width, groups, xy=None):
        """groups = [(lo,hi,net), ...] inclusive bit ranges in ascending order."""
        attrs = {"facing": "east", "fanout": len(groups), "incoming": width, "appear": "left"}
        for b in range(width):
            attrs[f"bit{b}"] = "none"
        for gi, (lo, hi, _) in enumerate(groups):
            for b in range(lo, hi + 1):
                attrs[f"bit{b}"] = gi
        c = self.mk("Wiring", "Splitter", xy=xy, **attrs)
        self.connect(c, 0, bus, stub=20)
        for gi, (lo, hi, n) in enumerate(groups):
            if n is not None:
                self.connect(c, 1 + gi, n)
        return c

    def gate(self, kind, ins, out, width=1, xy=None, **kw):
        attrs = {"width": width, "inputs": len(ins), "facing": "east"}
        if kind in ("XOR Gate", "XNOR Gate"):
            attrs["xor"] = "odd"
        attrs["size"] = "70" if len(ins) > 5 else "50"
        attrs.update(kw)
        c = self.mk("Gates", kind, xy=xy, gap=60, **attrs)
        self.connect(c, 0, out)
        for k, n in enumerate(ins):
            self.connect(c, 1 + k, n)
        return c

    def and_(self, ins, out, width=1, **kw): return self.gate("AND Gate", ins, out, width, **kw)
    def or_(self, ins, out, width=1, **kw): return self.gate("OR Gate", ins, out, width, **kw)
    def xor_(self, ins, out, width=1, **kw): return self.gate("XOR Gate", ins, out, width, **kw)
    def nand_(self, ins, out, width=1, **kw): return self.gate("NAND Gate", ins, out, width, **kw)

    def not_(self, a, out, width=1, xy=None):
        c = self.mk("Gates", "NOT Gate", xy=xy, gap=50, width=width, facing="east", size="30")
        self.connect(c, 1, a)
        self.connect(c, 0, out)
        return c

    def mux(self, ins, sel, out, width, xy=None):
        import math
        s = max(1, math.ceil(math.log2(len(ins))))
        assert len(ins) == 2 ** s, "give all mux inputs"
        c = self.mk("Plexers", "Multiplexer", xy=xy, select=s, width=width, facing="east", enable="false")
        for k, n in enumerate(ins):
            self.connect(c, k, n)
        self.connect(c, "Select", sel)
        self.connect(c, "Output", out)
        return c

    def adder(self, a, b, out, width, cin=None, cout=None, xy=None):
        c = self.mk("Arithmetic", "Adder", xy=xy, width=width)
        self.wire_up(c, {0: a, 1: b, 2: out})
        if cin: self.connect(c, 3, cin)
        if cout: self.connect(c, 4, cout)
        return c

    def cmp_eq(self, a, b, eq, width, xy=None):
        c = self.mk("Arithmetic", "Comparator", xy=xy, width=width, mode="unsigned")
        self.wire_up(c, {0: a, 1: b, 3: eq})
        return c

    def reg(self, d, q, clk, width, en=None, label="", xy=None):
        attrs = dict(width=width, label=label)
        c = self.mk("Memory", "Register", xy=xy, **attrs)
        self.wire_up(c, {"Data": d, "Output": q, "Clock": clk})
        if en: self.connect(c, "Enable", en)
        return c

    def probe(self, net, label, xy=None, radix="16"):
        c = self.mk("Wiring", "Probe", xy=xy, gap=30, facing="west", radix=radix, label=label)
        self.connect(c, 0, net)
        return c

    # ---- XML ------------------------------------------------------------------------------
    def xml(self):
        out = [f'  <circuit name="{html.escape(self.name)}">',
               f'    <a name="appearance" val="logisim_evolution"/>',
               f'    <a name="circuit" val="{html.escape(self.name)}"/>']
        for c in self.comps:
            libattr = f' lib="{LIBS[c.lib]}"' if c.lib else ""
            out.append(f'    <comp{libattr} loc="({c.x},{c.y})" name="{html.escape(c.name)}">')
            for k, v in c.attrs.items():
                if k == "contents":
                    out.append(f'      <a name="contents">{html.escape(v, quote=False)}</a>')
                else:
                    out.append(f'      <a name="{k}" val="{html.escape(v)}"/>')
            out.append('    </comp>')
        for x, y, s, size, bold in self.texts:
            out.append(f'    <comp lib="6" loc="({x},{y})" name="Text">')
            out.append(f'      <a name="text" val="{html.escape(s)}"/>')
            out.append(f'      <a name="font" val="SansSerif {"bold" if bold else "plain"} {size}"/>')
            out.append('    </comp>')
        for (a, b) in self.wires:
            out.append(f'    <wire from="({a[0]},{a[1]})" to="({b[0]},{b[1]})"/>')
        out.append('  </circuit>')
        return "\n".join(out)

    # ---- geometry of this circuit as a subcircuit (filled by Project.probe_subs) --------------
    def geometry(self):
        return self._geom


def _sub_key(circ):
    """Deterministic signature of a subcircuit's external Pin declarations."""
    pins = []
    for comp in circ.comps:
        if comp.name == "Pin":
            direction = "out" if comp.attrs.get("output") == "true" else "in"
            pins.append(f"{direction}:{comp.attrs.get('label', '')}:{comp.attrs.get('width', '1')}")
    return "SUB|" + circ.name + "|" + ";".join(pins)


class Project:
    def __init__(self):
        self.circuits = []
        self.main = None

    def add(self, c, main=False):
        self.circuits.append(c)
        if main:
            self.main = c.name
        return c

    def xml(self, upto=None):
        circs = self.circuits if upto is None else upto
        main = self.main or circs[0].name
        if upto is not None:
            main = circs[0].name
        head = ['<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
                '<project source="3.7.2" version="1.0">',
                '  This file is intended to be loaded by Logisim-evolution v3.7.2(https://github.com/logisim-evolution/).',
                '']
        for n, d in LIB_DESC.items():
            head.append(f'  <lib desc="{d}" name="{n}"/>')
        head.append('  <lib desc="#Base" name="6"/>')
        head.append(f'  <main name="{html.escape(main)}"/>')
        head.append('  <options>\n    <a name="gateUndefined" val="ignore"/>\n    <a name="simlimit" val="1000"/>\n    <a name="simrand" val="0"/>\n  </options>')
        head.append(
            '  <mappings>\n'
            '    <tool lib="6" map="Button2" name="Poke Tool"/>\n'
            '    <tool lib="6" map="Button3" name="Menu Tool"/>\n'
            '    <tool lib="6" map="Ctrl Button1" name="Menu Tool"/>\n'
            '  </mappings>\n'
            '  <toolbar>\n'
            '    <tool lib="6" name="Poke Tool"/>\n'
            '    <tool lib="6" name="Edit Tool"/>\n'
            '    <tool lib="6" name="Wiring Tool"/>\n'
            '    <tool lib="6" name="Text Tool"/>\n'
            '    <sep/>\n'
            '    <tool lib="0" name="Pin"/>\n'
            '    <tool lib="0" name="Pin">\n'
            '      <a name="facing" val="west"/>\n'
            '      <a name="output" val="true"/>\n'
            '    </tool>\n'
            '    <sep/>\n'
            '    <tool lib="1" name="NOT Gate"/>\n'
            '    <tool lib="1" name="AND Gate"/>\n'
            '    <tool lib="1" name="OR Gate"/>\n'
            '    <tool lib="1" name="XOR Gate"/>\n'
            '    <tool lib="1" name="NAND Gate"/>\n'
            '    <tool lib="1" name="NOR Gate"/>\n'
            '    <sep/>\n'
            '    <tool lib="4" name="D Flip-Flop"/>\n'
            '    <tool lib="4" name="Register"/>\n'
            '  </toolbar>'
        )
        body = [c.xml() for c in circs]
        return "\n".join(head + body + ["</project>", ""])

    def probe_sub(self, circ, tmpdir):
        """Return subcircuit instance pin geometry from probe_cache.json, or probe via Logisim."""
        key = _sub_key(circ)
        if key in _cache:
            circ._geom = _cache[key]
            return
        idx = self.circuits.index(circ)
        path = os.path.join(tmpdir, f"_sub_{circ.name}.circ")
        open(path, "w", encoding="utf-8").write(self.xml(upto=self.circuits[:idx + 1]))
        out = subprocess.run(_java_cmd("SubProbe", path, circ.name),
                             capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=HERE)
        line = [l for l in out.stdout.splitlines() if l.startswith("{")]
        if not line:
            raise RuntimeError(out.stdout + out.stderr)
        g = json.loads(line[-1])
        # sides
        bx, by, bw, bh = g["bounds"]
        sides = []
        for dx, dy, w, t in g["ends"]:
            d = {"W": abs(dx - bx), "E": abs(dx - (bx + bw)), "N": abs(dy - by), "S": abs(dy - (by + bh))}
            sides.append(min(d, key=d.get))
        g["sides"] = sides
        _cache[key] = g
        json.dump(_cache, open(CACHE_FILE, "w", encoding="utf-8"))
        circ._geom = g

    def write(self, path):
        open(path, "w", encoding="utf-8").write(self.xml())


def lint(project):
    """every net (tunnel label) must be used by >= 2 tunnels in its circuit"""
    problems = []
    for c in project.circuits:
        cnt = {}
        for comp in c.comps:
            if comp.name == "Tunnel":
                cnt[comp.attrs["label"]] = cnt.get(comp.attrs["label"], 0) + 1
        for n, k in cnt.items():
            if k < 2:
                problems.append(f"{c.name}: net '{n}' has only one connection")
    return problems
