#!/usr/bin/env python3
"""Run as root in a disposable Linux VM with nat46 loaded.
Pass the module's add_dummy_header value (0 or 1). AF_PACKET deliberately
bypasses any earlier conntrack reassembly. Requires ip and Python 3.
"""
import socket
import subprocess
import sys
from struct import pack, unpack

DEV = "maptest0"
DUMMY = int(sys.argv[1])
SRC = socket.inet_aton("192.0.2.1")


def control(command):
    with open("/proc/net/nat46/control", "w") as f:
        f.write(command + "\n")


def checksum(data):
    total = sum(unpack(f"!{len(data)//2}H", data))
    while total >> 16:
        total = (total & 65535) + (total >> 16)
    return total ^ 65535


def exercise(tx, rx, ident, proto, order, sport, specific, zero=False):
    dst = socket.inet_aton("198.51.100.4" if specific else "203.0.113.9")
    payload = bytes(range(48)) * (80 if ident == 104 else 1)
    if proto == 17:
        segment = pack("!HHHH", sport, 53, len(payload) + 8, 0) + payload
        pos = 6
    else:
        segment = pack("!HHIIHHHH", sport, 443, 1, 0, 0x5002, 4096, 0, 0) + payload
        pos = 16
    if not zero:
        check = checksum(SRC + dst + pack("!HH", proto, len(segment)) + segment)
        segment = segment[:pos] + pack("!H", check) + segment[pos+2:]

    stride = 1400 if len(segment) > 1400 else 24
    if len(order) == 1:
        stride = len(segment)
    for index in order:
        start = index * stride
        block = segment[start:start+stride]
        flags = (0x2000 if start + stride < len(segment) else 0) | (start // 8)
        ip = pack("!BBHHHBBH", 0x45, 0, 20 + len(block), ident, flags, 64, proto, 0) + SRC + dst
        tx.sendto(ip[:10] + pack("!H", checksum(ip)) + ip[12:] + block, (DEV, 0x0800))

    packet = rx.recv(65535)
    while packet[24:36] != socket.inet_pton(socket.AF_INET6, "64:ff9b::")[:12]:
        packet = rx.recv(65535)
    print("case", ident, "next", packet[6], "length", len(packet),
          "PSID", packet[22:24].hex(), "fragment", packet[40:48].hex(), flush=True)
    psid = (sport >> 6) & 15 if specific else 0
    assert packet[22:24] == pack("!H", psid)
    assert packet[36:40] == dst
    dummy = DUMMY and len(order) > 1
    assert packet[6] == (44 if dummy else proto)
    if dummy:
        nxt, _, off, fid = unpack("!BBHI", packet[40:48])
        assert nxt == proto and off == 0
        if specific:
            assert (fid >> 6) & 15 == psid
        else:
            assert fid == ident
    result = packet[40 + 8 * dummy:]
    assert result[:pos] == segment[:pos] and result[pos+2:] == segment[pos+2:]
    assert checksum(packet[8:40] + pack("!II", len(result), proto) + result) == 0


if DEV in dict(socket.if_nameindex()).values():
    raise SystemExit(f"{DEV} already exists")
control(f"add {DEV}")
try:
    # insert prepends a default without PSID. The /24 must still win.
    for cmd, net, ea in [("config", "198.51.100.0/24", 4), ("insert", "0.0.0.0/0", 0)]:
        control(f"{cmd} {DEV} local.style MAP local.v4 192.0.2.1/32 "
                f"local.v6 2001:db8::/48 local.ea-len {ea} local.psid-offset 6 "
                f"remote.style RFC6052 remote.v4 {net} remote.v6 64:ff9b::/96")
    subprocess.run(["ip", "link", "set", DEV, "up"], check=True)
    with socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(0x86dd)) as rx, \
            socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM) as tx:
        rx.bind((DEV, 0x86dd))
        rx.settimeout(2)
        exercise(tx, rx, 101, 17, [2, 0, 1], 4416, True, True)
        exercise(tx, rx, 102, 6, [0, 1, 2], 4608, True)
        exercise(tx, rx, 103, 17, [1, 2, 0], 4416, False)
        exercise(tx, rx, 104, 17, [1, 0, 2], 4416, True)
        exercise(tx, rx, 105, 6, [0], 4608, True)
    print("PASS add_dummy_header =", DUMMY)
finally:
    control(f"del {DEV}")
