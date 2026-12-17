"""Private, networkless Linux desktop with a narrow stdin/stdout protocol."""

import json
import os
import select
import shutil
import subprocess as sp
import threading
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def desktop(spec, log=None):
    tools = [
        "python3",
        "openbox",
        "xdotool",
        "xclip",
        "libreoffice",
        "mousepad",
        "pcmanfm",
        "firefox",
        "xvfb-run",
        "dbus-run-session",
        "sh",
        "env",
    ]
    if spec["app"] == "geany":
        tools.append("geany")
    dirs = [str(Path(shutil.which(t)).parent) for t in tools]
    path = ":".join(dict.fromkeys(d for d in dirs if d.startswith("/nix/store/")))
    passwd = os.memfd_create("lab")
    os.write(passwd, f"lab:x:{os.getuid()}:{os.getgid()}:lab:/home/lab:/bin/sh\n".encode())
    os.lseek(passwd, 0, 0)
    cmd = [
        "bwrap",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--ro-bind-data",
        str(passwd),
        "/etc/passwd",
        "--ro-bind",
        "/nix/store",
        "/nix/store",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--tmpfs",
        "/home/lab",
        "--dir",
        "/run/user",
        "--symlink",
        os.path.realpath(shutil.which("sh")),
        "/bin/sh",
        "--ro-bind",
        str(Path(__file__).with_name("guest.py").resolve()),
        "/guest.py",
        "--chdir",
        "/home/lab",
        "--clearenv",
        "--setenv",
        "PATH",
        path,
        "--setenv",
        "HOME",
        "/home/lab",
        "--setenv",
        "USER",
        "lab",
        "--setenv",
        "XDG_RUNTIME_DIR",
        "/run/user",
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--setenv",
        "GDK_BACKEND",
        "x11",
        "--setenv",
        "SAL_USE_VCLPLUGIN",
        "gen",
        "xvfb-run",
        "-w",
        "0.15",
        "-s",
        "-screen 0 1920x1080x24 -nolisten tcp",
        "dbus-run-session",
        "--config-file="
        + str(Path(shutil.which("dbus-run-session")).parents[1] / "share/dbus-1/session.conf"),
        "--",
        "python3",
        "-u",
        "/guest.py",
    ]
    try:
        p = sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, stderr=log, text=True, pass_fds=(passwd,))
    finally:
        os.close(passwd)

    lock = threading.Lock()

    def call(**request):
        with lock:
            return exchange(request)

    def exchange(request):
        p.stdin.write(json.dumps(request) + "\n")
        p.stdin.flush()
        if not select.select([p.stdout], [], [], 25)[0]:
            raise TimeoutError("guest timeout")
        line = p.stdout.readline()
        if not line:
            raise RuntimeError("guest exited")
        result = json.loads(line)
        if isinstance(result, dict) and "error" in result:
            raise RuntimeError(result["error"])
        return result

    try:
        call(init=spec)
        yield call
    finally:
        p.kill()
        p.wait()
        p.stdin.close()
        p.stdout.close()
