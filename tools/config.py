r"""
Locates Logisim-Evolution (3.7.2 through 5.0.0+) and Java for the build/test scripts.

Headless CLI discovery (first usable match wins):
  1. environment variable LOGISIM_PATH           (.exe, native binary, or .jar)
     (also honours legacy LOGISIM_JAR env var and git-ignored logisim.local file)
  2. installed logisim-evolution.exe / system logisim-evolution binary
  3. any logisim-evolution*.jar in lib/, ~/Downloads, ~/Desktop, Program Files, etc.,
     paired with a compatible Java runtime (JDK 21+ for Logisim 5.0+, JDK 16+ for 3.7.2+)

Java helper tools (tools/*.java) are only needed when probing uncached components or
subcircuits; they compile automatically into tools/classes when a compatible JDK is present.
"""
import glob, os, re, shutil, struct, subprocess, sys, zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
TOOLS = os.path.join(ROOT, "tools")
CLASSES = os.path.join(TOOLS, "classes")
LOCAL_FILE = os.path.join(ROOT, "logisim.local")
JAR_PATTERNS = ("logisim-evolution*-all.jar", "logisim-evolution*.jar")


class ConfigError(RuntimeError):
    pass


def _search_dirs():
    home = os.path.expanduser("~")
    dirs = [os.path.join(ROOT, "lib"), os.path.join(home, "Downloads"), os.path.join(home, "Desktop"), home]
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if os.environ.get(env):
            dirs.append(os.environ[env])
    dirs += ["/opt", "/usr/share/java", "/Applications"]
    seen, out = set(), []
    for d in dirs:
        norm = os.path.normcase(os.path.abspath(d))
        if norm not in seen and os.path.isdir(d):
            seen.add(norm)
            out.append(d)
    return out


def _binary_candidates():
    cands = []
    for name in ("logisim-evolution", "logisim-evolution.exe"):
        hit = shutil.which(name)
        if hit:
            cands.append(hit)
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            cands.append(os.path.join(base, "logisim-evolution", "logisim-evolution.exe"))
            cands.append(os.path.join(base, "Logisim-evolution", "logisim-evolution.exe"))
    cands += [
        "/Applications/Logisim-evolution.app/Contents/MacOS/Logisim-evolution",
        "/usr/bin/logisim-evolution",
        "/usr/local/bin/logisim-evolution",
        "/opt/logisim-evolution/bin/logisim-evolution",
    ]
    seen, out = set(), []
    for p in cands:
        if os.path.isfile(p):
            norm = os.path.normcase(os.path.abspath(p))
            if norm not in seen:
                seen.add(norm)
                out.append(p)
    return out


def jar_min_java(jar_path):
    """Return minimum Java major version required by a Logisim jar (e.g. 16 or 21)."""
    try:
        with zipfile.ZipFile(jar_path) as z:
            for member in ("com/cburch/logisim/Main.class", "com/cburch/logisim/Main.java"):
                if member in z.namelist() and member.endswith(".class"):
                    hdr = z.read(member)[:8]
                    _, _, major = struct.unpack(">IHH", hdr)
                    return max(8, major - 44)
    except Exception:
        pass
    return 16


def java_major_version(java_exe):
    """Return installed Java major version for java_exe, or None if unreadable."""
    try:
        r = subprocess.run([java_exe, "-version"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=10)
        txt = (r.stderr or "") + "\n" + (r.stdout or "")
        m = re.search(r'version\s+"(\d+)(?:\.(\d+))?', txt)
        if not m:
            return None
        major = int(m.group(1))
        if major == 1 and m.group(2):
            return int(m.group(2))
        return major
    except Exception:
        return None


def _all_jars():
    hits = []
    seen = set()
    for d in _search_dirs():
        for depth in range(0, 5):
            for pat in JAR_PATTERNS:
                for h in sorted(glob.glob(os.path.join(d, *(["*"] * depth), pat))):
                    norm = os.path.normcase(os.path.abspath(h))
                    if norm not in seen and os.path.isfile(h):
                        seen.add(norm)
                        hits.append(h)
    return hits


def _configured_path():
    for var in ("LOGISIM_PATH", "LOGISIM_JAR"):
        env = os.environ.get(var)
        if env:
            if not os.path.isfile(env):
                raise ConfigError(f"{var} points to a missing file: {env}")
            return env
    if os.path.isfile(LOCAL_FILE):
        p = open(LOCAL_FILE, encoding="utf-8").read().strip().strip('"')
        if p:
            if not os.path.isfile(p):
                raise ConfigError(f"logisim.local points to a missing file: {p}")
            return p
    return None


def java_tool(name, min_version=None):
    cands = []
    jh = os.environ.get("JAVA_HOME")
    if jh:
        for cand in (os.path.join(jh, "bin", name + ".exe"), os.path.join(jh, "bin", name)):
            if os.path.isfile(cand):
                cands.append(cand)
    p = shutil.which(name)
    if p and p not in cands:
        cands.append(p)
    if not cands:
        need = f"JDK {min_version}+" if min_version else "JDK 21+ (for Logisim 5.0+) or JDK 16+ (for Logisim 3.7.2+)"
        raise ConfigError(f"'{name}' not found. Install {need} and put it on PATH, or set JAVA_HOME.")
    exe = cands[0]
    if min_version is not None and name == "java":
        ver = java_major_version(exe)
        if ver is not None and ver < min_version:
            raise ConfigError(
                f"Found {exe} (Java {ver}), but Logisim jar requires Java {min_version}+. "
                f"Install JDK {min_version}+ or use the native logisim-evolution binary."
            )
    return exe


def find_jar():
    cfg = _configured_path()
    if cfg and cfg.lower().endswith(".jar"):
        return cfg
    if cfg and not cfg.lower().endswith(".jar"):
        # If configured path is an installed .exe, look next to it in app/
        app_dir = os.path.join(os.path.dirname(os.path.abspath(cfg)), "app")
        if os.path.isdir(app_dir):
            for pat in JAR_PATTERNS:
                hits = sorted(glob.glob(os.path.join(app_dir, pat)))
                if hits:
                    return hits[-1]
    jars = _all_jars()
    if jars:
        return jars[-1]
    raise ConfigError(
        "Logisim-Evolution jar not found.\n"
        "  Set LOGISIM_PATH (or LOGISIM_JAR), or put the path in logisim.local in the project root."
    )


def find_logisim_cmd():
    """Return argv prefix to run Logisim-Evolution headlessly (e.g. [exe] or [java, '-jar', jar])."""
    # 1. Explicit LOGISIM_PATH / LOGISIM_JAR / logisim.local
    cfg = _configured_path()
    if cfg:
        if cfg.lower().endswith(".jar"):
            req = jar_min_java(cfg)
            return [java_tool("java", min_version=req), "-jar", cfg]
        return [cfg]

    # 2. Installed native logisim-evolution binary (.exe / app / system binary)
    bins = _binary_candidates()
    if bins:
        return [bins[0]]

    # 3. Discovered .jar paired with a compatible Java runtime
    jars = _all_jars()
    if jars:
        last_err = None
        for jar in reversed(jars):
            req = jar_min_java(jar)
            try:
                return [java_tool("java", min_version=req), "-jar", jar]
            except ConfigError as e:
                last_err = e
        raise last_err

    raise ConfigError(
        "Logisim-Evolution not found.\n"
        "  Install Logisim-Evolution (3.7.2 - 5.0.0+), or tell the scripts where it is:\n"
        "    set LOGISIM_PATH=C:\\path\\to\\logisim-evolution.exe          (Windows cmd)\n"
        "    $env:LOGISIM_PATH='C:\\path\\to\\logisim-evolution.exe'       (PowerShell)\n"
        "  (a .jar path also works if a compatible JDK is installed), or save the path in logisim.local."
    )


def classpath():
    return CLASSES + os.pathsep + find_jar()


def ensure_tools_compiled():
    """Compile tools/*.java into tools/classes if missing or older than the sources."""
    srcs = glob.glob(os.path.join(TOOLS, "*.java"))
    stale = False
    for s in srcs:
        cls = os.path.join(CLASSES, os.path.splitext(os.path.basename(s))[0] + ".class")
        if not os.path.isfile(cls) or os.path.getmtime(cls) < os.path.getmtime(s):
            stale = True
    if not stale:
        return
    jar = find_jar()
    req = jar_min_java(jar)
    javac = java_tool("javac")
    # Verify javac runtime compatibility if java sits beside javac
    j_exe = java_tool("java", min_version=req)
    _ = j_exe
    os.makedirs(CLASSES, exist_ok=True)
    r = subprocess.run([javac, "-nowarn", "-cp", jar, "-d", CLASSES] + srcs,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise ConfigError("compiling tools/*.java failed:\n" + r.stdout + r.stderr)


if __name__ == "__main__":
    try:
        cmd = find_logisim_cmd()
        print("Logisim CLI :", " ".join(cmd))
        try:
            jar = find_jar()
            print(f"Logisim jar : {jar} (requires Java {jar_min_java(jar)}+)")
        except ConfigError:
            print("Logisim jar : (not needed when using native binary)")
        try:
            je = java_tool("java")
            print(f"java        : {je} (Java {java_major_version(je)})")
        except ConfigError as e:
            print("java        : (optional for cached builds)", e)
        try:
            jc = java_tool("javac")
            print("javac       :", jc)
            ensure_tools_compiled()
            print("helper tools: compiled in", CLASSES)
        except ConfigError as e:
            print("helper tools: skipped (only needed to probe uncached components) -", e)
    except ConfigError as e:
        print("error:", e)
        sys.exit(1)
