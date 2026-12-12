# -*- coding: utf-8 -*-
"""Run one ai-tools hook under the first Python that can, in a single process.

hooks/hooks.json starts THIS file with `python3`, `python` and `py` in turn, so it is the
first code any of them sees, and it must parse under every Python that might answer to those
names - including 2.7. No f-strings, no annotations, no `from __future__`, no pathlib, no
print statement, ASCII only. The hook modules, which need 3.7, are imported only after the
version check below has passed.

Exit status, read by the loop in hooks.json:
  0    the hook ran; whatever it printed is the hook's answer
  97   this interpreter is older than 3.7 - try the next one
  98   the hook itself failed - reported as a non-blocking hook error (exit 1)
Any other status means this interpreter could not run at all (127 not found, 49 the
Microsoft Store alias as Git Bash sees it, 2 this file missing) - try the next one.

This replaces a separate `python -c "<version check>"` probe that started a second
interpreter for every hook call. Each hook script still runs on its own as well
(`python guard_bash.py < payload.json`), which is how the tests call them.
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

    # Nothing is written next to the sources: the plugin directory may be read-only or shared,
    # and a measured run showed no gain from cached bytecode at this size.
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
