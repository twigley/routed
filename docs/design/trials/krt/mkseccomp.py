# The system call filter of the seal: writes a BPF program for bwrap --seccomp. Default allow; refuse (EPERM):
# sockets other than unix, inet, inet6 and netlink (so no AF_VSOCK, which could reach the Windows host past the network
# namespace), io_uring (it can open sockets past this filter), keyrings, bpf, perf events, ptrace of others, kernel modules.
import struct, sys
LD, JEQ, JGE, RET = 0x20, 0x15, 0x35, 0x06
OK, KILL, EPERM = 0x7fff0000, 0x80000000, 0x00050000 | 1
deny = [425, 426, 427, 248, 249, 250, 321, 298, 101, 310, 311, 175, 313, 176, 246, 320, 165, 166, 155, 272, 308, 428, 429, 430, 431, 432, 433, 442, 323, 304]
p = [(LD, 0, 0, 4), (JEQ, 1, 0, 0xC000003E), (RET, 0, 0, KILL), (LD, 0, 0, 0), (JGE, 0, 1, 0x40000000), (RET, 0, 0, KILL)]
for n in deny:
    p += [(JEQ, 0, 1, n), (RET, 0, 0, EPERM)]
fam = [1, 2, 10, 16]
for call in (41, 53):  # socket, socketpair
    p += [(JEQ, 0, 2 + len(fam) + 1, call), (LD, 0, 0, 16)]
    p += [(JEQ, len(fam) - i, 0, f) for i, f in enumerate(fam)]
    p += [(RET, 0, 0, EPERM), (RET, 0, 0, OK)]
p += [(RET, 0, 0, OK)]
sys.stdout.buffer.write(b"".join(struct.pack("<HBBI", *i) for i in p))
