#!/usr/bin/env python3
"""Run as root in a disposable Linux VM with nat46 loaded.
Pass the module's add_dummy_header value (0 or 1). AF_PACKET deliberately
bypasses any earlier conntrack reassembly. Requires ip and Python 3.
Without --forward, route 64:ff9b::/96 through a device with MTU >= 3896
(e.g. ip link set dummy0 mtu 9000) for single-packet capture.
Optional --conntrack mode also requires nft, nf_tables and nft_ct, and
a disposable VM without preexisting conntrack rules. It compares the
same packets before and after activating real IPv6 defragmentation.
Optional --forward mode needs a disposable VM with IPv6 forwarding,
dummy0 up and a route for 64:ff9b::/96 via dummy0, a veth0/veth1 pair
up with loopback up and DAD disabled on veth1, and net.ipv4.ipfrag_time=1.
"""
import socket
import subprocess
import sys
import time
from struct import pack, unpack

DEV = "maptest0"
DUMMY = int(sys.argv[1])
CT = "--conntrack" in sys.argv
FORWARD = CT or "--forward" in sys.argv
SRC = socket.inet_aton("192.0.2.1")


def control(command):
    with open("/proc/net/nat46/control", "w") as f:
        f.write(command + "\n")


def checksum(data):
    data += bytes(len(data) % 2)
    total = sum(unpack(f"!{len(data)//2}H", data))
    while total >> 16:
        total = (total & 65535) + (total >> 16)
    return total ^ 65535


def forward(rx, dst, proto, segment, payload, mtu, psid, reassembled):
    # Capture actual Linux forwarding output and replay the IPv6 packets
    # into a separate receiving interface after the route decision.
    frames = []
    offset = 0
    fid = None
    while True:
        packet = rx.recv(65535)
        if packet[24:40] != socket.inet_pton(socket.AF_INET6, "64:ff9b::")[:12] + dst:
            continue
        assert len(packet) <= mtu
        assert packet[22:24] == pack("!H", psid)
        frames.append(packet)
        if packet[6] != 44:
            assert packet[6] == proto and not offset
            break
        nxt, _, off, ident = unpack("!BBHI", packet[40:48])
        assert nxt == proto, ("nested header", nxt, proto)
        assert off & 0xfff8 == offset
        assert fid is None or fid == ident
        fid = ident
        offset += len(packet) - 48
        if not off & 1:
            break

    if len(segment) + 40 <= mtu:
        atomic = DUMMY and reassembled and len(segment) + 48 <= mtu
        assert len(frames) == 1 and packet[6] == (44 if atomic else proto)
    else:
        assert len(frames) > 1
    if fid is not None:
        assert (fid >> 6) & 15 == psid and 1024 <= fid <= 65535, fid
    address = socket.inet_ntop(socket.AF_INET6, packet[24:40])
    with open("/sys/class/net/veth1/address") as f:
        mac = bytes.fromhex(f.read().strip().replace(":", ""))
    subprocess.run(["ip", "-6", "addr", "add", address + "/128", "dev", "veth1"], check=True)
    try:
        # Allow the new local route to settle before replay.
        time.sleep(0.1)
        kind = socket.SOCK_DGRAM if proto == 17 else socket.SOCK_RAW
        with socket.socket(socket.AF_INET6, kind, proto) as receiver, \
                socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM) as replay:
            receiver.bind(("::", 53 if proto == 17 else 0))
            receiver.settimeout(2)
            for frame in frames:
                replay.sendto(frame, ("veth0", 0x86dd, 0, 0, mac))
            result = receiver.recv(65535)
            if proto == 17:
                assert result == payload
            else:
                assert result[:16] == segment[:16] and result[18:] == segment[18:]
                assert checksum(packet[8:40] + pack("!II", len(result), proto) + result) == 0
    finally:
        subprocess.run(["ip", "-6", "addr", "del", address + "/128", "dev", "veth1"], check=True)
    print("delivered", DUMMY, mtu, proto, len(payload), len(frames), flush=True)


def exercise(tx, rx, ident, proto, order, sport, specific, zero=False, *, mtu=0, blocks=1, incomplete=False, length=None):
    dst = socket.inet_aton("198.51.100.4" if specific else "203.0.113.9")
    payload = bytes(range(48)) * blocks
    if length:
        payload = (bytes(range(48)) * 32)[:length - (8 if proto == 17 else 20)]
    if proto == 17:
        segment = pack("!HHHH", sport, 53, len(payload) + 8, 0) + payload
        pos = 6
    else:
        segment = pack("!HHIIHHHH", sport, 443, 1, 0, 0x5002, 4096, 0, 0) + payload
        pos = 16
    if not zero:
        check = checksum(SRC + dst + pack("!HH", proto, len(segment)) + segment)
        segment = segment[:pos] + pack("!H", check) + segment[pos+2:]

    stride = {1: 24, 28: 480, 80: 1400}[blocks]
    if length:
        stride = 512
    if len(order) == 1:
        stride = len(segment)
    for index in order:
        start = index * stride
        block = segment[start:start+stride]
        flags = (0x2000 if start + stride < len(segment) else 0) | (start // 8)
        ip = pack("!BBHHHBBH", 0x45, 0, 20 + len(block), ident, flags, 64, proto, 0) + SRC + dst
        tx.sendto(ip[:10] + pack("!H", checksum(ip)) + ip[12:] + block, (DEV, 0x0800))

    if incomplete:
        def queues():
            with open("/proc/net/sockstat") as f:
                return int(next(line for line in f if line.startswith("FRAG:")).split()[2])
        assert queues() == 1
        time.sleep(2)
        assert queues() == 0
        return
    if mtu:
        return forward(rx, dst, proto, segment, payload, mtu, (sport >> 6) & 15, len(order) > 1)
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
    seq = 200
    ethertype = 3 if FORWARD else 0x86dd
    with socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(ethertype)) as rx, \
            socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM) as tx:
        rx.bind(("dummy0" if FORWARD else DEV, ethertype))
        rx.settimeout(2)
        if CT:
            subprocess.run(["ip", "link", "set", "dummy0", "mtu", "1280"], check=True)
            for tracking in (False, True):
                if tracking:
                    subprocess.run(["nft", "create", "table", "inet", "nat46_test"], check=True)
                try:
                    if tracking:
                        subprocess.run(["nft", "-f", "-"], check=True, input=(
                            b"add chain inet nat46_test f { type filter hook forward priority filter; }\n"
                            b'add rule inet nat46_test f iifname "maptest0" ct state new counter\n'))
                    for sport in (4096, 4416):
                        for order in ([0], [2, 0, 1]):
                            seq += 1
                            exercise(tx, rx, seq, 17, order, sport, True, mtu=1280, blocks=80)
                    if tracking:
                        rules = subprocess.check_output(["nft", "list", "table", "inet", "nat46_test"])
                        assert b"counter packets 4 bytes 15552" in rules, rules
                finally:
                    if tracking:
                        subprocess.run(["nft", "delete", "table", "inet", "nat46_test"], check=True)
            print("PASS conntrack", DUMMY)
        elif FORWARD:
            for mtu in (1280, 1492, 1500):
                subprocess.run(["ip", "link", "set", "dummy0", "mtu", str(mtu)], check=True)
                for proto in (17, 6):
                    for length in (1232, 1233, 1452, 1453, 1460, 1461):
                        for order in ([0], [2, 0, 1]):
                            seq += 1
                            exercise(tx, rx, seq, proto, order, 4416, True, mtu=mtu, length=length)
                    for blocks in (1, 28, 80):
                        for order in ([0, 1, 2], [2, 0, 1]):
                            seq += 1
                            exercise(tx, rx, seq, proto, order, 4416, True, mtu=mtu, blocks=blocks)
            # No first fragment. Confirm that the kernel releases the queue.
            exercise(tx, rx, 500, 17, [2, 1], 4416, True, incomplete=True)
            print("PASS forwarding", DUMMY)
        else:
            exercise(tx, rx, 101, 17, [2, 0, 1], 4416, True, True)
            exercise(tx, rx, 102, 6, [0, 1, 2], 4608, True)
            exercise(tx, rx, 103, 17, [1, 2, 0], 4416, False)
            exercise(tx, rx, 104, 17, [1, 0, 2], 4416, True, blocks=80)
            exercise(tx, rx, 105, 6, [0], 4608, True)
            print("PASS add_dummy_header =", DUMMY)
finally:
    control(f"del {DEV}")
