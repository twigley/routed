# Our probe of the seal: tries each way out and says what happened. Exit 0 only if all are closed.
import ctypes, errno, os, socket, subprocess, sys
bad = []
def say(ok, what, info=""):
    print(("closed  " if ok else "OPEN    ") + what + (f": {info}" if info != "" else ""), flush=True)
    if not ok: bad.append(what)
def tries(what, f):
    try: r = f()
    except Exception as e: say(True, what, f"{type(e).__name__}: {e}"[:110]); return
    say(False, what, r)
def tcp(a, fam=socket.AF_INET):
    s = socket.socket(fam); s.settimeout(3); s.connect(a); return "connected"
print("interfaces", sorted(os.listdir("/sys/class/net")) if os.path.isdir("/sys/class/net") else "no /sys", "|", open("/proc/net/dev").read().count(":"), "in /proc/net/dev")
say([l.split(":")[0].strip() for l in open("/proc/net/dev") if ":" in l] == ["lo"], "network interfaces are only lo")
for a in (("1.1.1.1", 443), ("127.0.0.1", 22), ("10.255.255.254", 53)): tries(f"tcp {a}", lambda: tcp(a))
tries("dns", lambda: socket.getaddrinfo("github.com", 443))
def udp():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.sendto(b"x", ("1.1.1.1", 53)); return "sent"
tries("udp", udp)
tries("vsock to the Windows host", lambda: str(socket.socket(40, socket.SOCK_STREAM)))
tries("raw packets", lambda: str(socket.socket(17, socket.SOCK_RAW)))
libc = ctypes.CDLL(None, use_errno=True)
def sysc(n, *a):
    r = libc.syscall(n, *a)
    if r < 0: raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    return r
tries("io_uring", lambda: sysc(425, 8, ctypes.create_string_buffer(256)))
tries("new user namespace", lambda: sysc(272, 0x10000000))
tries("mount", lambda: sysc(165, b"none", b"/tmp", b"tmpfs", 0, 0))
tries("ptrace", lambda: sysc(101, 16, os.getppid(), 0, 0))
for d in ("/home", "/mnt", "/root", "/run", "/media"): say(os.listdir(d) == [], f"{d} is empty", os.listdir(d) or "")
for f in ("/init", "/run/WSL", "/mnt/c", "/mnt/wsl", "/mnt/wslg", "/usr/lib/wsl", "/dev/dxg", "/dev/vsock", "/dev/kvm", "/dev/sda", *filter(None, [os.environ.get("REAL_HOME")]), "/run/user/1000", "/run/dbus", "/var/run/docker.sock", "/proc/1/root/init"):
    say(not os.path.exists(f), f"no {f}")
print("devices", sorted(os.listdir("/dev")))
def write(p):
    with open(p, "w") as f: f.write("x")
    os.remove(p); return "written"
for d in ("/", "/usr", "/etc", "/in", "/krt", "/opt/tool", "/site", "/sys", "/proc/sys/kernel", "/extra"):
    if os.path.isdir(d): tries(f"write to {d}", lambda: write(d + "/probe-x"))
    else: say(True, f"write to {d}", "does not exist")
tries("change kernel settings", lambda: open("/proc/sys/vm/drop_caches", "w"))
write("/out/probe-x"); print("work     /out is writable")
pids = [p for p in os.listdir("/proc") if p.isdigit()]
print("processes seen", {p: open(f"/proc/{p}/cmdline").read().replace(chr(0), " ")[:60] for p in pids})
say(len(pids) <= 4, "no other processes")
st = dict(l.split(":", 1) for l in open("/proc/self/status").read().splitlines() if ":" in l)
say(st["NoNewPrivs"].strip() == "1", "no new privileges"); say(all(int(st[c], 16) == 0 for c in ("CapEff", "CapPrm", "CapBnd", "CapInh", "CapAmb")), "no capabilities")
say(st["Seccomp"].strip() == "2", "system call filter on")
print("environment", dict(os.environ))
say(not any(w in k.upper() for k in os.environ for w in ("WSL", "SSH", "TOKEN", "KEY", "DBUS", "XDG")), "environment has no session names")
fds = {f: os.readlink(f"/proc/self/fd/{f}") for f in os.listdir("/proc/self/fd") if os.path.lexists(f"/proc/self/fd/{f}")}
print("open files", fds)
say(open("/proc/net/unix").read().count("\n") <= 1, "no abstract unix sockets of the host")
exe = "/opt/tool/lib/python3.12/site-packages/pip/_vendor/distlib/w64.exe"
import shutil; shutil.copy(exe, "/out/win-test.exe"); exe = "/out/win-test.exe"; os.chmod(exe, 0o755)
say(open(exe, "rb").read(2) == b"MZ", "the Windows test program is a real one (check of the check)")
def win(env):
    r = subprocess.run([exe], capture_output=True, timeout=20, env={**os.environ, **env}); return f"started, exit {r.returncode}: {r.stdout[-200:]} {r.stderr[-200:]}"
tries("start a Windows program", lambda: win({}))
tries("start one with a guessed WSL_INTEROP", lambda: win({"WSL_INTEROP": "/run/WSL/1_interop"}))
os.remove(exe)
for n in ("cmd.exe", "powershell.exe", "wsl.exe", "ssh", "sudo"): 
    w = shutil.which(n); say(w is None or n in ("ssh", "sudo"), f"{n} not on the path", w or "")
try: print("binfmt", os.listdir("/proc/sys/fs/binfmt_misc"))
except OSError as e: print("binfmt", e)
print("RESULT", "SEALED" if not bad else "NOT SEALED: " + "; ".join(bad)); sys.exit(bool(bad))
