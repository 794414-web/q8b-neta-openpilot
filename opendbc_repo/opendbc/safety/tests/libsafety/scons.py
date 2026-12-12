"""Test-only adapter for ``python -m scons -B`` on case-sensitive Linux.

SCons 4.9.1 installs module ``SCons`` and has no make-style -B switch. For the
standalone opendbc-root invocation, this adapter maps -B to AlwaysBuild on BOTH
libsafety's object and shared library, then forwards all other arguments to the
standard SCons main. Only build scheduling changes; compiler flags and safety
inputs remain under the existing SConscript. Never used by vehicle firmware.
"""
import sys
from SCons.Script import AlwaysBuild, main

if __name__ == "__main__":
  if "-B" in sys.argv[1:]:
    sys.argv = [arg for arg in sys.argv if arg != "-B"]
    AlwaysBuild("opendbc/safety/tests/libsafety/safety.os", "opendbc/safety/tests/libsafety/libsafety.so")
  main()
