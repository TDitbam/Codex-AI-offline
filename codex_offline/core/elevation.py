"""Running the app with administrator rights. Windows asks the user (UAC), not us."""
import os
import subprocess
import sys
from pathlib import Path

# The new process gets this, so a start can never ask again and again.
FLAG = "--elevated"


def is_admin():
    if os.name != "nt":
        return False
    import ctypes
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def command(arguments):
    """(program, parameters) that start this app again, as the EXE or from source."""
    arguments = [argument for argument in arguments if argument != FLAG] + [FLAG]
    program = sys.executable
    if not getattr(sys, "frozen", False):
        arguments.insert(0, str(Path(__file__).resolve().parents[2] / "main.py"))
        windowed = Path(program).with_name("pythonw.exe")  # no extra console window
        if windowed.is_file():
            program = str(windowed)
    return program, subprocess.list2cmdline(arguments)


def start_as_admin(arguments):
    """Start a second, elevated copy. False if the user refused or Windows could not."""
    if os.name != "nt":
        return False
    import ctypes
    shell = ctypes.windll.shell32.ShellExecuteW
    shell.restype = ctypes.c_void_p
    shell.argtypes = [ctypes.c_void_p] + [ctypes.c_wchar_p] * 4 + [ctypes.c_int]
    program, parameters = command(arguments)
    return (shell(None, "runas", program, parameters, os.getcwd(), 1) or 0) > 32
