#!/usr/bin/env python3
"""check.py STAGE SYSROOT [BINARY...]: is the engine in STAGE (build.sh stage) whole, and does the phone have
all it needs? SYSROOT holds the phone's libraries. BINARY: a program that uses this engine (Fuyō): every
symbol it takes from the libraries must be there, as the phone's loader asks at its start.
One line per check; exit 1 when one fails. Needs readelf (binutils or LLVM's)."""
import collections, os, re, shutil, subprocess, sys

V = "6.140.1"
QT = (6, 8)  # the phone's Qt
stage, sysroot, binaries = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3:]
E = stage + "/usr/lib64/fuyo"
READELF = shutil.which("readelf") or shutil.which("llvm-readelf")
bad = 0


def say(ok, what, more=()):
    global bad
    bad += not ok
    print("%s  %s" % ("ok" if ok else "KO", what))
    for m in list(more)[:20]:
        print("      " + m)


Elf = collections.namedtuple("Elf", "machine soname needed runpath defined undefined sections stackx relro textrel")
cache = {}


def elf(path):
    path = os.path.realpath(path)
    if path in cache:
        return cache[path]
    env = dict(os.environ, LC_ALL="C")
    out = subprocess.run([READELF, "-W", "-h", "-l", "-S", "-d", "--dyn-syms", path], capture_output=True, text=True, env=env).stdout
    tag = lambda t: re.findall(r"\(%s\).*\[(.*)\]" % t, out)
    defined, undefined = set(), set()
    for line in out.split("Symbol table '.dynsym'")[-1].splitlines():
        f = line.split()
        if len(f) < 8 or not f[0][:-1].isdigit():
            continue
        name = f[7]
        if f[6] == "UND":
            if f[4] != "WEAK":
                undefined.add(name)
        elif f[4] != "LOCAL":
            defined.add(name.replace("@@", "@"))
            defined.add(name.split("@")[0])  # a user built without versions
    stack = re.search(r"GNU_STACK.*", out)
    cache[path] = Elf(re.search(r"Machine: *(.*)", out).group(1) if "Machine:" in out else "",
                      (tag("SONAME") or [""])[0], tag("NEEDED"), (tag("RUNPATH") + tag("RPATH") + [""])[0], defined, undefined,
                      set(re.findall(r"\] (\.\S+)", out)), bool(stack and "RWE" in stack.group()), "GNU_RELRO" in out, "TEXTREL" in out)
    return cache[path]


def is_elf(p):
    with open(p, "rb") as f:
        return f.read(4) == b"\x7fELF"


# The files.
libs = ["libQt6WebEngine%s.so.%s" % (m, V) for m in ("Core", "Quick", "QuickDelegatesQml")]
want = libs + ["libexec/QtWebEngineProcess", "qml/QtWebEngine/qmldir", "qml/QtWebEngine/libqtwebenginequickplugin.so",
               "qml/QtWebEngine/ControlsDelegates/qmldir", "qml/QtWebEngine/ControlsDelegates/libqtwebenginequickdelegatesplugin.so",
               "resources/icudtl.dat", "resources/qtwebengine_resources.pak",  # (V8's snapshot is in the library)
               "resources/qtwebengine_resources_100p.pak", "resources/qtwebengine_resources_200p.pak",
               "resources/qtwebengine_devtools_resources.pak", "locales/en-US.pak", "locales/fr.pak", "locales/ja.pak"]
missing = [w for w in want if not os.path.isfile(E + "/" + w) or os.path.getsize(E + "/" + w) == 0]
say(not missing, "%d files a private engine needs" % len(want), missing)
links = [l for l in libs if os.path.realpath("%s/%s" % (E, l[:-len(V) + 1])) != "%s/%s" % (os.path.realpath(E), l)]
say(not links, "libQt6WebEngine*.so.6 -> .%s" % V, links)
every = [os.path.join(d, f) for d, _, fs in os.walk(stage) for f in fs]
out = [p[len(stage):] for p in every if not p.startswith(E + "/")]
say(not out, "nothing outside /usr/lib64/fuyo", out)
abs_links = [p for p in every if os.path.islink(p) and os.path.isabs(os.readlink(p))]
say(not abs_links, "no absolute links", abs_links)

# The programs and libraries.
elves = [p for p in every if not os.path.islink(p) and is_elf(p)]
rel = lambda p: p[len(E) + 1:]
say(bool(elves) and all(elf(p).machine == "AArch64" for p in elves), "%d programs and libraries, all aarch64" % len(elves))
fat = [rel(p) for p in elves if {".symtab", ".debug_info"} & elf(p).sections]
say(not fat, "stripped", fat)
# RUNPATH is not handed down: each file finds our libraries by itself, or it could take Chum's.
wrong = ["%s: '%s', not '%s'" % (rel(p), elf(p).runpath, r) for p in elves
         for r in ["/".join(["$ORIGIN"] + [".."] * rel(p).count("/"))] if elf(p).runpath != r]
say(not wrong, "RUNPATH: each file looks in our folder", wrong)
soft = [rel(p) for p in elves if elf(p).stackx or not elf(p).relro or elf(p).textrel]
say(not soft, "hardening: RELRO, no executable stack, no text relocations", soft)

# What they need: ours, else the phone's.
dirs = [E] + [sysroot + d for d in ("/usr/lib64", "/lib64", "/usr/lib64/pulseaudio", "/lib", "/usr/lib")]


def find(so):
    return next((d + "/" + so for d in dirs if os.path.exists(d + "/" + so)), None)


def closure(p):
    seen, todo = {}, list(elf(p).needed)
    while todo:
        so = todo.pop()
        if so not in seen:
            seen[so] = find(so)
            if seen[so]:
                todo += elf(seen[so]).needed
    return seen


for p in elves + [os.path.abspath(b) for b in binaries]:
    name = rel(p) if p.startswith(E + "/") else os.path.basename(p)
    deps = closure(p)
    absent = sorted(so for so, f in deps.items() if not f)
    ours = [so for so in deps if so.startswith("libQt6WebEngine") and not (deps[so] or "").startswith(E + "/")]
    have = set().union(*(elf(f).defined for f in deps.values() if f), elf(p).defined)
    undef = sorted(s for s in elf(p).undefined if s not in have)
    say(not absent and not ours and not undef, "%s: %d libraries, %d symbols, all found" % (name, len(deps), len(elf(p).undefined)),
        ["library not on the phone: " + a for a in absent] + ["the engine's, but not ours: " + o for o in ours] + ["no symbol " + u for u in undef])

# Newer Qt than the phone's: the loader would refuse it.
new = sorted({s.split("@")[1] for p in elves for s in elf(p).undefined
              for m in [re.search(r"@Qt_6\.(\d+)", s)] if m and (6, int(m.group(1))) > QT and "WebEngine" not in s and
              not any(s in elf(l).defined for l in elves)})
say(not new, "Qt no newer than the phone's %d.%d" % QT, new)
sys.exit(bad != 0)
