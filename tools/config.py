r"""
Locates Logisim-Evolution and Java for the build/test scripts.

Logisim jar (first match wins):
  1. environment variable LOGISIM_JAR            e.g.  set LOGISIM_JAR=D:\apps\logisim-evolution-3.7.2-all.jar
  2. file "logisim.local" in the project root    (one line: the jar path; this file is git-ignored)
  3. common install locations: ~/Downloads, ~/Desktop, Program Files, project lib/ folder

Java: JAVA_HOME/bin if JAVA_HOME is set, otherwise java/javac from PATH (JDK 16 or newer).
The helper tools in tools/*.java are compiled automatically into tools/classes when needed.
"""
import glob, os, shutil, subprocess, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
TOOLS = os.path.join(ROOT, "tools")
CLASSES = os.path.join(TOOLS, "classes")
LOCAL_FILE = os.path.join(ROOT, "logisim.local")
JAR_PATTERN = "logisim-evolution*-all.jar"


class ConfigError(RuntimeError):
    pass


def _search_dirs():
    home = os.path.expanduser("~")
    dirs = [os.path.join(ROOT, "lib"), os.path.join(home, "Downloads"), os.path.join(home, "Desktop"), home]
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if os.environ.get(env):
            dirs.append(os.environ[env])
    dirs += ["/opt", "/usr/share/java", "/Applications"]
    return [d for d in dirs if os.path.isdir(d)]


def find_jar():
    env = os.environ.get("LOGISIM_JAR")
    if env:
        if not os.path.isfile(env):
            raise ConfigError(f"LOGISIM_JAR points to a missing file: {env}")
        return env
    if os.path.isfile(LOCAL_FILE):
        p = open(LOCAL_FILE, encoding="utf-8").read().strip().strip('"')
        if not os.path.isfile(p):
            raise ConfigError(f"logisim.local points to a missing file: {p}")
        return p
    for d in _search_dirs():
        # shallow search (up to 4 levels) to stay fast
        for depth in range(0, 5):
            pat = os.path.join(d, *(["*"] * depth), JAR_PATTERN)
            hits = sorted(glob.glob(pat))
            if hits:
                return hits[-1]
    raise ConfigError(
        "Logisim-Evolution jar not found.\n"
        "  Tell the scripts where it is, either:\n"
        "    set LOGISIM_JAR=C:\\path\\to\\logisim-evolution-3.7.2-all.jar      (Windows cmd)\n"
        "    $env:LOGISIM_JAR='C:\\path\\to\\logisim-evolution-3.7.2-all.jar'   (PowerShell)\n"
        "  or put that path on one line in a file named logisim.local in the project root.")


def java_tool(name):
    jh = os.environ.get("JAVA_HOME")
    if jh:
        for cand in (os.path.join(jh, "bin", name + ".exe"), os.path.join(jh, "bin", name)):
            if os.path.isfile(cand):
                return cand
    p = shutil.which(name)
    if not p:
        raise ConfigError(f"'{name}' not found. Install a JDK (16 or newer) and put it on PATH, or set JAVA_HOME.")
    return p


def classpath():
    return CLASSES + os.pathsep + find_jar()


def ensure_tools_compiled():
    """compile tools/*.java into tools/classes if missing or older than the sources"""
    srcs = glob.glob(os.path.join(TOOLS, "*.java"))
    stale = False
    for s in srcs:
        cls = os.path.join(CLASSES, os.path.splitext(os.path.basename(s))[0] + ".class")
        if not os.path.isfile(cls) or os.path.getmtime(cls) < os.path.getmtime(s):
            stale = True
    if not stale:
        return
    os.makedirs(CLASSES, exist_ok=True)
    r = subprocess.run([java_tool("javac"), "-nowarn", "-cp", find_jar(), "-d", CLASSES] + srcs,
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise ConfigError("compiling tools/*.java failed:\n" + r.stdout + r.stderr)


if __name__ == "__main__":
    try:
        print("Logisim jar :", find_jar())
        print("java        :", java_tool("java"))
        print("javac       :", java_tool("javac"))
        ensure_tools_compiled()
        print("helper tools: compiled in", CLASSES)
    except ConfigError as e:
        print("error:", e)
        sys.exit(1)
