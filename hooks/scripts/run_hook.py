# -*- coding: utf-8 -*-
"""Run one ai-tools hook under the first Python that can, in a single process.

hooks/hooks.json starts this file with `python3`, `python` and `py` in turn, so it must parse
under any Python that answers to those names, 2.7 included: ASCII only, no f-strings, annotations
or `from __future__`. The hook modules (3.7+) are imported only after the version check.

Exit status, read by the loop in hooks.json:
  0    the hook ran; what it printed is its answer
  97   this interpreter is older than 3.7 - try the next one
  98   the hook itself failed - a non-blocking hook error
Any other status means this interpreter could not run (not found, Store alias, file missing).
"""
import sys

if sys.version_info < (3, 7):
    sys.exit(97)

HOOK_FAILED = 98
# The hook modules this launcher may start. A name, not a path, so a payload can never pick
# the code that runs.
HOOKS = ("pre_bash", "guard_bash", "guard_secrets", "quiet_run_hook", "format_after_edit")


def main():
    import traceback

    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name not in HOOKS:
        sys.stderr.write("ai-tools run_hook.py: unknown hook %r\n" % (name,))
        return HOOK_FAILED

    # The plugin directory may be read-only or shared: write no bytecode there.
    sys.dont_write_bytecode = True
    # sys.path[0] is already this directory, because this file is run as a script.
    try:
        __import__(name).main()
    except SystemExit as exc:
        return 0 if exc.code in (None, 0) else HOOK_FAILED
    except Exception:
        traceback.print_exc()
        return HOOK_FAILED
    return 0


if __name__ == "__main__":
    sys.exit(main())
