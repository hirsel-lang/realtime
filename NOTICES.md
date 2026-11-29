# Third-party notices

The Hirsel source in this repository is covered by the [MIT license](LICENSE).
It contains no third-party source code, and no package links a native archive.

Some laws check the implementations against test vectors published in IETF RFCs,
including RFC 3550, RFC 3711, RFC 5869, RFC 7541, RFC 8489, RFC 9000, RFC 9002, RFC 9204
and RFC 9605. Code components extracted from those documents are available under the
Revised BSD License described in the
[IETF Trust Legal Provisions](https://trustee.ietf.org/documents/trust-legal-provisions/).

The interop launchers build peers from their own upstream repositories at pinned commits:
[dimpl](dtls/interop.py) and OpenSSL for DTLS, [quinn](quic/interop.py) for QUIC, and
[coturn and Pion](turn/interop.py) for TURN. None of their code is included here.
