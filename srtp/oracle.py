#!/usr/bin/env python3
"""Generate vectors.hirsel from RFC 3711/7714 and libSRTP fd08747f."""
from contextlib import redirect_stdout
import hmac
from io import StringIO
import struct

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

CM = bytes.fromhex("e1f97a0d3e018be0d64fa32c06de41390ec675ad498afeebb6960b3aabe6")
GCM = bytes(range(16)) + bytes(range(0xa0, 0xac))
GCM256 = bytes(range(32)) + bytes(range(0xa0, 0xac))
LIB_RTCP = bytes.fromhex("81c8000bcafebabe") + bytes([0xab]) * 16


def ctr(key, iv, data):
    return Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor().update(data)


def protect(profile, master, header, body, ssrc, index, *, rtcp=False, encrypt=True):
    width = 32 if profile == "gcm256" else 16
    salt_width = 14 if profile == "cm" else 12
    key, master_salt = master[:width], master[width:]
    label = 3 if rtcp else 0

    def derive(purpose, size):
        iv = bytearray(master_salt.ljust(16, b"\0"))
        iv[7] ^= label + purpose
        return ctr(key, iv, bytes(size))

    payload_key = derive(0, width)
    salt = derive(2, salt_width)
    if rtcp:
        trailer = struct.pack(">I", (int(encrypt) << 31) | index)
    else:
        trailer = struct.pack(">I", index >> 16)

    if profile == "cm":
        counter = int.from_bytes(salt + b"\0\0", "big") ^ (ssrc << 64) ^ (index << 16)
        cipher = ctr(payload_key, counter.to_bytes(16, "big"), body) if encrypt else body
        tag = hmac.digest(derive(1, 20), header + cipher + trailer, "sha1")[:10]
        return header + cipher + (trailer if rtcp else b"") + tag

    return aead(payload_key, salt, header, body, ssrc, index, rtcp, encrypt)


def aead(key, salt, header, body, ssrc, index, rtcp=False, encrypt=True):
    if rtcp:
        trailer = struct.pack(">I", (int(encrypt) << 31) | index)
        nonce = struct.pack(">HIHI", 0, ssrc, 0, index)
        aad = header + (b"" if encrypt else body) + trailer
    else:
        trailer = b""
        nonce = struct.pack(">HI", 0, ssrc) + index.to_bytes(6, "big")
        aad = header
    iv = bytes(a ^ b for a, b in zip(salt, nonce, strict=True))
    cipher = AESGCM(key).encrypt(iv, body if encrypt else b"", aad)
    return header + (body if not encrypt else b"") + cipher + trailer


def check_rfc7714():
    """RFC 7714 gives session keys, which the package's API never takes, so its
    packets check this oracle. Sections 16.1.3, 16.1.4, 16.2.3 and 16.2.4 tag RTP
    without encrypting it, which no profile here offers."""
    salt = b"Quid pro quo"
    media = bytes.fromhex("8040f17b8041f8d35501a0b2")
    text = b"Gallia est omnis divisa in partes tres"
    report = bytes.fromhex("81c8000d4d617273")
    info = bytes.fromhex("4e5450314e545032525450200000042a0000e9304c756e61") + bytes.fromhex("deadbeef") * 5
    packets = {
        "16.1.1": (16, media, text, 0x5501A0B2, 0xF17B, False, True,
                   "f24de3a3fb34de6cacba861c9d7e4bcabe633bd50d294e6f42a5f47a51c7d19b"
                   "36de3adf8833899d7f27beb16a9152cf765ee4390cce"),
        "16.2.1": (32, media, text, 0x5501A0B2, 0xF17B, False, True,
                   "32b1de78a822fe12ef9f78fa332e33aab18012389a58e2f3b50b2a0276ffae0f"
                   "1ba63799b87b7aa3db36dfffd6b0f9bb7878d7a76c13"),
        "17.1": (16, report, info, 0x4D617273, 0x5D4, True, True,
                 "63e94885dcdab67ca727d7662f6b7e997ff5c0f76c06f32dc676a5f1730d6fda"
                 "4ce09b4686303ded0bb9275bc84aa45896cf4d2fc5abf87245d9eade800005d4"),
        "17.2": (32, report, info, 0x4D617273, 0x5D4, True, True,
                 "d50ae4d1f5ce5d304ba297e47d470c282c3ece5dbffe0a50a2eaa5c1110555be"
                 "8415f658c61de0476f1b6fad1d1eb30c4446839f57ff6f6cb26ac3be800005d4"),
        "17.3": (16, report, info, 0x4D617273, 0x5D4, True, False,
                 info.hex() + "841dd9683dd78ec92ae58790125f62b3000005d4"),
    }
    for section, (width, header, body, ssrc, index, is_rtcp, encrypt, want) in packets.items():
        got = aead(bytes(range(width)), salt, header, body, ssrc, index, is_rtcp, encrypt)
        assert got == header + bytes.fromhex(want), section


def rtp_header(ssrc, seq, first=0x80, extension=b""):
    return struct.pack(">BBHII", first, 96, seq & 0xffff, 1, ssrc) + extension


def rtp(profile, master, ssrc, index, body=b"abc", first=0x80, extension=b""):
    return protect(profile, master, rtp_header(ssrc, index, first, extension), body, ssrc, index)


def rtcp(profile, master, compound, index, encrypt=True):
    ssrc = int.from_bytes(compound[4:8], "big")
    return protect(profile, master, compound[:8], compound[8:], ssrc, index, rtcp=True, encrypt=encrypt)


def open_rtp(profile, master, wire, ssrc, index):
    """Open an SRTP packet with a 12-byte header, written apart from protect."""
    width = 32 if profile == "gcm256" else 16
    salt_width = 14 if profile == "cm" else 12
    key, master_salt = master[:width], master[width:]

    def derive(label, size):
        # RFC 7714 §11 pads a 96-bit master salt on the right to RFC 3711's 112 bits.
        x = int.from_bytes(master_salt.ljust(14, b"\0"), "big") ^ (label << 48)
        iv = x.to_bytes(14, "big") + b"\0\0"
        return Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor().update(bytes(size))

    session_key, session_salt = derive(0, width), derive(2, salt_width)
    if profile == "cm":
        body, tag = wire[:-10], wire[-10:]
        auth = hmac.new(derive(1, 20), body + (index >> 16).to_bytes(4, "big"), "sha1")
        if not hmac.compare_digest(auth.digest()[:10], tag):
            return None
        iv = (int.from_bytes(session_salt, "big") << 16) ^ (ssrc << 64) ^ (index << 16)
        decrypt = Cipher(algorithms.AES(session_key), modes.CTR(iv.to_bytes(16, "big"))).decryptor()
        return body[:12] + decrypt.update(body[12:])
    iv = int.from_bytes(session_salt, "big") ^ (ssrc << 48) ^ index
    try:
        return wire[:12] + AESGCM(session_key).decrypt(iv.to_bytes(12, "big"), wire[12:], wire[:12])
    except InvalidTag:
        return None


def rtx_protected():
    # rtp's rtx_layout packet: PT 97, RTX SSRC 0xBEEF, RTX sequence 5, OSN 0x1234.
    plain = bytes.fromhex("80e1000500000bb80000beef1234aabbcc")
    hirsel("rtx_plain", plain)
    for label, master in [("cm", CM), ("gcm", GCM), ("gcm256", GCM256)]:
        wire = protect(label, master, plain[:12], plain[12:], 0xBEEF, 5)
        assert open_rtp(label, master, wire, 0xBEEF, 5) == plain
        assert all(a != b for a, b in zip(wire[12:17], plain[12:17], strict=True))
        hirsel(f"rtx_wire_{label}", wire)
        # Negative control: the OSN left in the authenticated header.
        clear_osn = protect(label, master, plain[:14], plain[14:], 0xBEEF, 5)
        opened = open_rtp(label, master, clear_osn, 0xBEEF, 5)
        if label == "cm":
            assert opened is not None and opened[12:14] != plain[12:14]
        else:
            assert opened is None
        hirsel(f"rtx_clear_osn_{label}", clear_osn)


def hirsel(name, data):
    print(f"fn {name}() -> Bytes {{")
    if len(data) <= 110:
        print(f'    unhex("{data.hex()}")')
    else:
        print(f"    let mut out: Bytes = list.with_capacity({len(data)})")
        for offset in range(0, len(data), 96):
            print(f'    list.append(mut out, unhex("{data[offset:offset + 96].hex()}"))')
        print("    take out")
    print("}\n")


def main():
    check_rfc7714()
    print("// Generated by python3 oracle.py. Oracles use Python cryptography and hmac.")
    for label, master in [("cm", CM), ("gcm", GCM), ("gcm256", GCM256)]:
        hirsel(f"master_{label}", master)

    one_byte = bytes.fromhex("01020304bede000110aa0000")
    two_byte = bytes(range(60)) + bytes.fromhex("010000010102aabb")
    header_cases = [
        ("cm", CM, 0x80, b"", b"abc"),
        ("gcm", GCM, 0x91, one_byte, b"abc"),
        ("gcm256", GCM256, 0xbf, two_byte, b"abc\x00\x02"),
    ]
    for case, (profile, master, first, extension, body) in enumerate(header_cases):
        hirsel(f"header_plain_{case}", rtp_header(1, 10, first, extension) + body)
        hirsel(f"header_wire_{case}", rtp(profile, master, 1, 10, body, first, extension))

    hirsel("rollover_packets", b"".join(rtp("cm", CM, 1, i) for i in range(65534, 65538)))
    hirsel("roc_five_packet", rtp("cm", CM, 1, (5 << 16) + 7))
    hirsel("replay_rtp", b"".join(rtp("gcm", GCM, 1, i)[12:] for i in range(202)))
    hirsel("replay_rtp_far", rtp("gcm", GCM, 1, 10000))
    hirsel("replay_rtp_second", b"".join(rtp("gcm", GCM, 2, i) for i in range(8)))
    hirsel("replay_rtp_third", rtp("gcm", GCM, 3, 0))
    compound = bytes.fromhex("80c9000200000002") + b"abcd"
    hirsel("replay_rtcp", b"".join(rtcp("gcm", GCM, compound, i) for i in range(7)))
    hirsel("replay_rtcp_far", rtcp("gcm", GCM, compound, 10000))

    lib_media = bytes.fromhex("800f1234decafbadcafebabe")
    lib_rtp = {
        "cm": "4e55dc4ce79978d88ca4d215949d2402b78d6acc99ea179b8dbb",
        "gcm": "c5002ede04cfdd2eb91159e0880aa06ed2976826f796b201df3131a127e8a392",
    }
    hirsel("lib_rtp_plain", lib_media + bytes([0xab]) * 16)
    for label, master in [("cm", CM), ("gcm", GCM)]:
        wire = lib_media + bytes.fromhex(lib_rtp[label])
        assert protect(label, master, lib_media, bytes([0xab]) * 16, 0xCAFEBABE, 0x1234) == wire
        hirsel(f"lib_rtp_{label}", wire)

    hirsel("rtcp_plain", LIB_RTCP)
    lib_cm = bytes.fromhex(
        "81c8000bcafebabe7128035be487b9bdbef89041f977a5a880000001993e08cd54d6c1230798"
    )
    lib_gcm = bytes.fromhex(
        "81c8000bcafebabec98b8b5df0392a55852b6c21ac8e7025c52c6fbea2b3b446ea31123ba88ce61e80000001"
    )
    # The libSRTP fixtures start SRTCP at 1. The session default starts at 0.
    assert rtcp("cm", CM, LIB_RTCP, 1) == lib_cm
    assert rtcp("gcm", GCM, LIB_RTCP, 1) == lib_gcm
    for label, master, expected in [("cm", CM, lib_cm), ("gcm", GCM, lib_gcm)]:
        hirsel(f"lib_rtcp_{label}", expected)
        hirsel(f"clear_rtcp_{label}", rtcp(label, master, LIB_RTCP, 2, encrypt=False))
    hirsel("last_rtcp", rtcp("gcm", GCM, LIB_RTCP, (1 << 31) - 1))
    hirsel("first_rtcp", rtcp("gcm", GCM, LIB_RTCP, 0))
    hirsel("last_rtp", rtp("gcm", GCM, 3, (1 << 48) - 1))

    payload = bytes(i % 251 for i in range(1000))
    for i in range(3):
        key = bytes(range(i, 16 + i)) + GCM[16:]
        hirsel(f"fan_key_{i}", key)
        hirsel(f"fan_wire_{i}", rtp("gcm", key, 20 + i, 100 + i, payload))

    rtx_protected()


if __name__ == "__main__":
    output = StringIO()
    with redirect_stdout(output):
        main()
    print(output.getvalue().rstrip())
