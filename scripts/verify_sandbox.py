"""Manual verification of the Sandbox layer. No LLM involved.

Run after building the image:
    python scripts/verify_sandbox.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

# Make src/ importable when running as a script.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent.sandbox import Sandbox  # noqa: E402

IMAGE = "sandboxed-agent:latest"


def header(label: str) -> None:
    print(f"\n=== {label} " + "=" * (60 - len(label)))


def expect(label: str, ok: bool, detail: str = "") -> bool:
    status = "PASS" if ok else "FAIL"
    print(f"  [{status}] {label}" + (f" — {detail}" if detail else ""))
    return ok


def main() -> int:
    failures = 0

    with tempfile.TemporaryDirectory(prefix="sbx-") as tmp:
        ws = Path(tmp)
        with Sandbox(image=IMAGE, workspace=ws) as sbx:

            header("1. Hello world")
            r = sbx.run_python("print('hello world')")
            failures += not expect("exit_code == 0", r.exit_code == 0, str(r.exit_code))
            failures += not expect("stdout contains 'hello world'", "hello world" in r.stdout)
            failures += not expect("not timed out", not r.timed_out)

            header("2. Division by zero -> stderr captured")
            r = sbx.run_python("x = 1 / 0\n")
            failures += not expect("exit_code != 0", r.exit_code != 0, str(r.exit_code))
            failures += not expect("stderr mentions ZeroDivisionError", "ZeroDivisionError" in r.stderr)

            header("3. Timeout fires")
            r = sbx.run_python("import time; time.sleep(60)", timeout=2)
            failures += not expect("timed_out is True", r.timed_out)
            failures += not expect("duration < 8s (timeout + grace)", r.duration_s < 8, f"{r.duration_s:.2f}s")

            header("4. Workspace persistence between execs")
            r1 = sbx.run_python("open('hello.txt', 'w').write('persisted')")
            failures += not expect("file write exit 0", r1.exit_code == 0)
            r2 = sbx.run_python("print(open('hello.txt').read())")
            failures += not expect("read sees prior write", "persisted" in r2.stdout)
            failures += not expect("new_files list shows hello.txt", any(f.name == "hello.txt" for f in r1.new_files))

            header("5. Network is blocked by default")
            r = sbx.run_python(
                "import socket; socket.create_connection(('1.1.1.1', 80), timeout=3)"
            )
            failures += not expect("network call fails", r.exit_code != 0)
            failures += not expect(
                "stderr indicates network error",
                any(s in r.stderr for s in ("Network is unreachable", "Network unreachable", "OSError", "gaierror", "Errno"))
            )

            header("6. Read-only root filesystem")
            r = sbx.run_python("open('/etc/passwd_evil', 'w').write('x')")
            failures += not expect("write to / fails", r.exit_code != 0)
            failures += not expect(
                "stderr indicates read-only fs",
                "Read-only" in r.stderr or "Permission denied" in r.stderr,
            )

            header("7. Running as non-root (uid 1000)")
            r = sbx.run_python("import os; print(os.getuid())")
            failures += not expect("uid == 1000", r.stdout.strip() == "1000", r.stdout.strip())

            header("8. Cannot escalate privileges")
            r = sbx.run_python("import os; os.setuid(0)")
            failures += not expect("setuid(0) fails", r.exit_code != 0)

            header("9. Memory limit roughly enforced")
            # Try to allocate ~1GB; we limited to 512MB so this should fail.
            r = sbx.run_python("x = bytearray(1024 * 1024 * 1024)")
            failures += not expect("1GB allocation fails", r.exit_code != 0)

            header("10. Path traversal blocked at the API layer")
            try:
                sbx.write_file("../escape.txt", "nope")
                expect("write_file rejected ../escape.txt", False)
                failures += 1
            except ValueError:
                expect("write_file rejected ../escape.txt", True)

            header("11. Stdout truncation preserves tail")
            big = "print('A' * 100); " * 200 + "print('FINAL_MARKER_XYZ')"
            r = sbx.run_python(big)
            failures += not expect("FINAL_MARKER_XYZ visible after truncation", "FINAL_MARKER_XYZ" in r.stdout)

            header("12. Workspace files listed for the LLM")
            sbx.write_file("data.csv", "a,b\n1,2\n")
            files = sbx.list_workspace()
            failures += not expect("data.csv listed", any(f.name == "data.csv" for f in files))

            # --- Regression checks for the HOME=/tmp env-var category fix ---
            # Setting HOME and the XDG dirs to /tmp solved noisy library
            # warnings. These checks make sure that didn't quietly soften
            # the filesystem isolation.
            header("13. /home/agent is still NOT writable after env-var fix")
            r = sbx.run_python("open('/home/agent/.evil', 'w').write('x')")
            failures += not expect("write to /home/agent fails", r.exit_code != 0)
            failures += not expect(
                "stderr indicates read-only / permission",
                "Read-only" in r.stderr or "Permission denied" in r.stderr,
            )

            header("14. /etc is still NOT writable")
            r = sbx.run_python("open('/etc/agent_added_this', 'w').write('x')")
            failures += not expect("write to /etc fails", r.exit_code != 0)

            header("15. HOME redirected to /tmp (the writable tmpfs)")
            r = sbx.run_python("import os; print(os.environ.get('HOME', ''))")
            failures += not expect("HOME == /tmp", r.stdout.strip() == "/tmp", r.stdout.strip())

            header("16. matplotlib imports + saves a PNG without warning to stderr")
            r = sbx.run_python(
                "import matplotlib\n"
                "matplotlib.use('Agg')\n"
                "import matplotlib.pyplot as plt\n"
                "fig, ax = plt.subplots()\n"
                "ax.plot([1, 2, 3], [1, 4, 9])\n"
                "plt.savefig('mpl_test.png')\n"
                "print('ok')\n"
            )
            failures += not expect("matplotlib script exit 0", r.exit_code == 0)
            failures += not expect("matplotlib stderr is empty", r.stderr.strip() == "", r.stderr[:120])

    print()
    if failures:
        print(f"FAILED ({failures} check(s))")
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
