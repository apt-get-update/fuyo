"""run.py [Class[.test]...]: the app tests, each class with an app of its own in a namespace of its own
(ns.sh), several at once (JOBS, default a third of the cores). Fails when one fails, or did not run."""
import concurrent.futures
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

import net

HERE = pathlib.Path(__file__).parent


def classes():
    """{class: its module}, in the files' order."""
    out = {}
    for f in sorted(HERE.glob("test_*.py")):
        for name in re.findall(r"^class (\w+)\(Case\)", f.read_text(), re.M):
            assert name not in out, f"two classes named {name}"
            out[name] = f.stem
    return out


def run(name, module, certs):
    start = time.monotonic()
    env = {**os.environ, "FUYO_CERTS": str(certs), "PYTHONDONTWRITEBYTECODE": "1"}
    p = subprocess.run([HERE / "ns.sh", certs, sys.executable, "-m", "unittest", "-v", f"{module}.{name}"],
                       cwd=HERE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    ran = re.search(r"^Ran (\d+) test", p.stdout, re.M)
    count = int(ran[1]) if ran else 0
    bad = re.findall(r"^(?:FAIL|ERROR): (.+)$", p.stdout, re.M)
    if p.returncode and not bad or not count:
        bad = bad or [f"{name} did not run (exit {p.returncode})"]
    return name, count, bad, p.stdout, time.monotonic() - start


def main():
    known, asked = classes(), sys.argv[1:]
    todo = asked or list(known)
    for name in todo:
        if name.split(".")[0] not in known:
            sys.exit(f"no class {name}: " + " ".join(known))
    probe = subprocess.run(["unshare", "--user", "--map-current-user", "--keep-caps", "--net", "true"], capture_output=True, text=True)
    if probe.returncode:
        sys.exit("app tests: not run, this kernel gives no user namespaces: " + probe.stderr.strip())
    jobs = int(os.environ.get("JOBS") or max(1, (os.cpu_count() or 3) // 3))
    passed, failed, start = 0, [], time.monotonic()
    with tempfile.TemporaryDirectory(prefix="fuyo-certs-") as d, concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        certs = pathlib.Path(d)
        net.certificates(certs)
        for done in concurrent.futures.as_completed([pool.submit(run, n, known[n.split(".")[0]], certs) for n in todo]):
            name, count, bad, out, seconds = done.result()
            passed += max(0, count - len({b.split(" [")[0] for b in bad}))  # a test's parts count once
            failed += bad
            print(f"{'FAIL' if bad else 'ok  '} {name}: {count} tests, {seconds:.0f} s", flush=True)
            if bad or os.environ.get("VERBOSE"):
                print(out, flush=True)
    print(f"Totals: {passed} passed, {len(failed)} failed, {time.monotonic() - start:.0f} s")
    for f in failed:
        print("  failed:", f)
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
