#!/usr/bin/env python3
"""TURN interop laws: interop_coturn, interop_pion and interop_algorithms (docs/spec/turn.md,
Build laws).

Builds interop/ with the given compiler, then on loopback:

- interop_coturn: the Hirsel client against coturn's `turnserver` with a long-term user,
  over UDP and over TCP. It allocates, permits and binds a Python UDP peer, and sends
  numbered payloads until one has gone as a Send indication and one as ChannelData. The
  oracle is coturn and the peer's own socket: every datagram the peer receives comes from
  the relayed address coturn granted and equals a payload sent, byte for byte; both kinds
  arrive; the peer's echoes come back to the client as data from the peer.
- interop_pion: Pion's examples/turn-client (udp and tcp) with `-ping` against the Hirsel
  relay, with credentials the relay minted. The oracle is Pion: it exits 0 and logs all
  ten ping replies, each one a datagram that went pinger -> relay -> Pion client -> relay
  -> pinger.

- interop_algorithms: RFC 8489 section 9.2's password algorithms, over UDP through a tap that
  records what each side sent. The Hirsel client meets turn-rs, which offers SHA-256 then MD5,
  the same server built with its PASSWORD_ALGORITHMS constant swapped, and coturn, which has
  only MD5 without the attributes. turn-proto's client, which takes the first offered algorithm
  it was told to support, and Pion, which knows none, meet the Hirsel relay under each offer.
  The oracle is the peer: it accepts the request or gives up, and data crosses the relay.

The peers are built from clones in /tmp at the commits pinned below.
A peer that cannot be built here (no clone, no cmake or no go) is reported SKIP, and the
script then exits 2: a skip is not a pass.

Usage: interop.py --compiler HIRSEL --scratch DIR
                  [--coturn /tmp/ref-coturn] [--libevent /tmp/ref-libevent]
                  [--pion /tmp/ref-pion-turn] [--turn-rs /tmp/ref-turn-rs]
                  [--turn-proto /tmp/ref-turn-proto] [--only coturn|pion|algorithms]
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import queue
import re
import shutil
import socket
import subprocess
import threading
import time

HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parent
COTURN_COMMIT = '04fad0c85e0c03acc16dbd56ee0134c6a57b45a3'
LIBEVENT_COMMIT = '5df3037d10556bfcb675bc73e516978b75fc7bc7'  # release-2.1.12-stable
PION_COMMIT = '7bffbda6e8137fbfe15e239f8c3655ec4024d562'
TURN_RS_COMMIT = '8cf728b7aafc045d1a5243a983ed6e85be7ed1cd'
TURN_PROTO_COMMIT = '3805e456fddf3abd370455234779dd7c68bcdbef'
DEADLINE = 40
CLIENT_DEFAULTS = 'turn.ClientSettings()'
RELAY_DEFAULTS = 'turn.RelaySettings()'
REALM = 'hirsel.test'
PINGS = 10  # examples/turn-client's doPingTest sends ten


class Skip(Exception):
    pass


def build(args):
    binary = args.scratch / 'turn-interop'
    subprocess.run([args.compiler, 'fetch', 'turn/interop', '--locked'], cwd=CHECKOUT, check=True)
    subprocess.run([args.compiler, 'build', 'turn/interop', '--frozen', '--set', 'build.root_limit=268435456',
                    '--grant', 'Clock', '--grant', 'Random', '--grant', 'Stdout',
                    '--grant', 'Net=UdpBind 127.0.0.1/32 0-65535;UdpSend 127.0.0.1/32 1-65535;'
                               'Connect 127.0.0.1/32 1-65535;Listen 127.0.0.1/32 0-65535',
                    '-o', binary], cwd=CHECKOUT, check=True)
    return binary


def pinned(clone, commit, name):
    if not (clone / '.git').exists():
        raise Skip(f'no {name} clone at {clone}')
    head = subprocess.check_output(['git', '-C', str(clone), 'rev-parse', 'HEAD'], text=True).strip()
    if head != commit:
        raise SystemExit(f'{clone} is at {head}, not {name} {commit}')


def build_coturn(args):
    binary = args.coturn / 'bin/turnserver'
    if binary.exists():
        return binary
    for tool in ('cmake', 'make', 'pkg-config'):
        if not shutil.which(tool):
            raise Skip(f'{tool} is not installed')
    pinned(args.coturn, COTURN_COMMIT, 'coturn')
    pinned(args.libevent, LIBEVENT_COMMIT, 'libevent')
    prefix = args.libevent / 'prefix'
    if not (prefix / 'lib/libevent_core.a').exists():
        build = args.libevent / 'build'
        build.mkdir(exist_ok=True)
        subprocess.run(['cmake', '..', f'-DCMAKE_INSTALL_PREFIX={prefix}', '-DEVENT__LIBRARY_TYPE=STATIC',
                        '-DEVENT__DISABLE_TESTS=ON', '-DEVENT__DISABLE_BENCHMARK=ON', '-DEVENT__DISABLE_SAMPLES=ON',
                        '-DEVENT__DISABLE_REGRESS=ON', '-DCMAKE_POSITION_INDEPENDENT_CODE=ON'],
                       cwd=build, check=True, capture_output=True)
        subprocess.run(['make', '-j4', 'install'], cwd=build, check=True, capture_output=True)
    # coturn's autotools configure leaves out what this host lacks (its cmake build requires
    # libmicrohttpd); the run needs none of the databases, Prometheus or systemd.
    without = {f'TURN_NO_{x}': '1' for x in ('PROMETHEUS', 'SYSTEMD', 'MYSQL', 'PQ', 'MONGO', 'HIREDIS', 'SQLITE')}
    env = os.environ | without | {'PKG_CONFIG_PATH': str(prefix / 'lib/pkgconfig')}
    subprocess.run(['./configure'], cwd=args.coturn, env=env, check=True, capture_output=True)
    subprocess.run(['make', '-j4', 'bin/turnserver'], cwd=args.coturn, env=env, check=True, capture_output=True)
    return binary


def build_pion(args):
    out = args.pion / 'bin'
    binaries = {t: out / f'turn-client-{t}' for t in ('udp', 'tcp')}
    if all(b.exists() for b in binaries.values()):
        return binaries
    go = shutil.which('go') or (Path.home() / '.local/go/bin/go' if (Path.home() / '.local/go/bin/go').exists() else None)
    if not go:
        raise Skip('go is not installed')
    pinned(args.pion, PION_COMMIT, 'pion/turn')
    for t, b in binaries.items():
        subprocess.run([str(go), 'build', '-o', str(b), f'./examples/turn-client/{t}'],
                       cwd=args.pion, check=True, capture_output=True)
    return binaries


def cargo_build(manifest, target, binary, *flags):
    built = target / 'release' / binary
    if not built.exists():
        if not shutil.which('cargo'):
            raise Skip('cargo is not installed')
        subprocess.run(['cargo', 'build', '--release', '--manifest-path', str(manifest), '--target-dir', str(target),
                        *flags], check=True, capture_output=True)
    return built


def build_algorithms(args):
    pinned(args.turn_rs, TURN_RS_COMMIT, 'turn-rs')
    pinned(args.turn_proto, TURN_PROTO_COMMIT, 'turn-proto')
    servers = {}
    for order in ('sha256-first', 'md5-first'):
        tree = args.scratch / f'turn-rs-{order}'
        if not tree.exists():
            shutil.copytree(args.turn_rs, tree, ignore=shutil.ignore_patterns('.git', 'target'))
            if order == 'md5-first':
                source = tree / 'src/service/routing.rs'
                text = source.read_text()
                offered = '[PasswordAlgorithm::Sha256, PasswordAlgorithm::Md5]'
                if text.count(offered) != 1:
                    raise SystemExit('turn-rs no longer has one PASSWORD_ALGORITHMS constant')
                source.write_text(text.replace(offered, '[PasswordAlgorithm::Md5, PasswordAlgorithm::Sha256]'))
        servers[order] = cargo_build(tree / 'Cargo.toml', args.scratch / f'turn-rs-{order}-target', 'turn-server',
                                     '--locked', '--no-default-features', '--features', 'udp')
    client = cargo_build(args.turn_proto / 'examples/Cargo.toml', args.scratch / 'turn-proto-target', 'turn')
    return servers, client, build_coturn(args), build_pion(args)['udp']


def free_port():
    """A port free for both UDP and TCP on 127.0.0.1."""
    while True:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
            u.bind(('127.0.0.1', 0))
            port = u.getsockname()[1]
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as t:
                try:
                    t.bind(('127.0.0.1', port))
                    return port
                except OSError:
                    continue


class Process:
    """A child whose stdout (and stderr) lines are read on a thread."""

    def __init__(self, argv):
        self.argv = [str(a) for a in argv]
        self.child = subprocess.Popen(self.argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, text=True, bufsize=1)
        self.lines, self.seen = queue.Queue(), []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.child.stdout:
            self.lines.put(line.rstrip('\n'))
        self.lines.put(None)

    def expect(self, pattern, end):
        for line in self.seen:
            if m := re.search(pattern, line):
                return m
        while True:
            try:
                line = self.lines.get(timeout=max(0.01, end - time.monotonic()))
            except queue.Empty:
                raise AssertionError(f'{Path(self.argv[0]).name}: no {pattern!r}; output:\n' + '\n'.join(self.seen[-40:]))
            if line is None:
                raise AssertionError(f'{Path(self.argv[0]).name} exited before {pattern!r}:\n' + '\n'.join(self.seen[-40:]))
            self.seen.append(line)
            if m := re.search(pattern, line):
                return m

    def drain(self):
        while True:
            try:
                line = self.lines.get_nowait()
            except queue.Empty:
                return self.seen
            if line is None:
                return self.seen
            self.seen.append(line)

    def stop(self):
        if self.child.poll() is None:
            self.child.terminate()
        try:
            self.child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.child.kill()
            self.child.wait()


class EchoPeer:
    """A UDP peer that records every datagram and its source, and echoes it back."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('127.0.0.1', 0))
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.received, self.running = [], True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while self.running:
            try:
                data, source = self.sock.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            self.received.append((source, data))
            self.sock.sendto(data, source)

    def stop(self):
        self.running = False
        self.thread.join()
        self.sock.close()


def attributes(message):
    """(type, value) of a STUN message's attributes, by RFC 8489 sections 5 and 14."""
    at, end = 20, 20 + int.from_bytes(message[2:4], 'big')
    while at < end:
        length = int.from_bytes(message[at + 2:at + 4], 'big')
        yield int.from_bytes(message[at:at + 2], 'big'), message[at + 4:at + 4 + length]
        at += 4 + (length + 3) // 4 * 4


class Tap:
    """Forwards one client's datagrams to server and back, and keeps the STUN Allocates."""

    def __init__(self, server):
        self.server = ('127.0.0.1', server)
        self.front, self.back = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2))
        for s in (self.front, self.back):
            s.bind(('127.0.0.1', 0))
            s.settimeout(0.2)
        # Connected, so a peer datagram sent to the client's reflexive address is not taken for the server's.
        self.back.connect(self.server)
        self.port = self.front.getsockname()[1]
        self.client, self.running, self.requests, self.challenges = None, True, [], []
        self.threads = [threading.Thread(target=f, daemon=True) for f in (self._out, self._in)]
        for t in self.threads:
            t.start()

    def _out(self):
        while self.running:
            try:
                data, self.client = self.front.recvfrom(65536)
            except socket.timeout:
                continue
            if data[:2] == b'\x00\x03':
                self.requests.append(dict(attributes(data)))
            try:
                self.back.send(data)
            except ConnectionRefusedError:  # the server is not up yet; the client sends again
                pass

    def _in(self):
        while self.running:
            try:
                data = self.back.recv(65536)
            except (socket.timeout, ConnectionRefusedError):
                continue
            if data[:2] == b'\x01\x13':
                self.challenges.append(dict(attributes(data)))
            self.front.sendto(data, self.client)

    def selected(self):
        """'none' for a signed Allocate without PASSWORD-ALGORITHM, else its number; None if never signed."""
        signed = [r for r in self.requests if 0x0008 in r or 0x001c in r]
        if not signed:
            return None
        return int.from_bytes(signed[-1][0x001d][:2], 'big') if 0x001d in signed[-1] else 'none'

    def offered(self):
        return self.challenges[0].get(0x8002, b'').hex() if self.challenges else None

    def stop(self):
        self.running = False
        for t in self.threads:
            t.join()
        self.front.close()
        self.back.close()


def wait_listening(port, end):
    while time.monotonic() < end:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(('127.0.0.1', port)) == 0:
                return
        time.sleep(0.05)
    raise AssertionError(f'turnserver never listened on {port}')


USER, PASSWORD = 'alice', 'hirsel-interop-password'


def start_coturn(turnserver, port, scratch):
    return Process([turnserver, '-n', '--no-tls', '--listening-ip', '127.0.0.1',
                    '--relay-ip', '127.0.0.1', '--listening-port', port, '--min-port', '50000', '--max-port', '50199',
                    '--lt-cred-mech', '--user', f'{USER}:{PASSWORD}', '--realm', 'example.org',
                    '--allow-loopback-peers', '--log-file', 'stdout', '--simple-log',
                    '--pidfile', scratch / f'turnserver-{port}.pid'])


def coturn_case(hirsel, turnserver, transport, scratch):
    end = time.monotonic() + DEADLINE
    port = free_port()
    server = start_coturn(turnserver, port, scratch)
    try:
        wait_listening(port, end)
        client_exchange(hirsel, transport, port, CLIENT_DEFAULTS, end)
    finally:
        server.stop()


def client_exchange(hirsel, transport, port, settings, end):
    """The Hirsel client allocates on port and exchanges both kinds of payload with a peer."""
    peer = EchoPeer()
    ours = None
    try:
        ours = Process([hirsel, 'client', transport, port, USER, PASSWORD, peer.port, settings])
        relayed = ('127.0.0.1', int(ours.expect(r'^allocated (\d+)$', end)[1]))
        ours.expect('^done$', end)
        if ours.child.wait(timeout=max(1, end - time.monotonic())) != 0:
            raise AssertionError('Hirsel client exited nonzero')
        lines = ours.drain()
        sent = {}
        for line in lines:
            if m := re.match(r'^sent (send|channel) ([0-9a-f]+)$', line):
                sent[bytes.fromhex(m[2])] = m[1]
        time.sleep(0.2)
        peer.stop()
        kinds = set()
        for source, data in peer.received:
            if source != relayed:
                raise AssertionError(f'a datagram from {source}, not the relayed address {relayed}')
            if data not in sent:
                raise AssertionError(f'the peer received {data.hex()}, which the client never sent')
            kinds.add(sent[data])
        if kinds != {'send', 'channel'}:
            raise AssertionError(f'the peer received only {sorted(kinds)} payloads')
        echoes = [bytes.fromhex(line[5:]) for line in lines if line.startswith('echo ')]
        if not echoes or any(e not in sent for e in echoes):
            raise AssertionError('no echo, or an echo the client never sent')
    finally:
        peer.stop() if peer.running else None
        if ours:
            ours.stop()


def start_relay(hirsel, settings, end):
    """The Hirsel relay, its port, and the username and password it minted."""
    ours = Process([hirsel, 'relay', REALM, settings])
    return ours, *(ours.expect(rf'^{k} (\S+)$', end)[1] for k in ('listening', 'user', 'password'))


def turn_rs_config(port, path):
    path.write_text(f"""[server]
port-range = "50200..50399"
realm = "example.org"
[[server.interfaces]]
transport = "udp"
listen = "127.0.0.1:{port}"
external = "127.0.0.1:{port}"
[log]
level = "info"
stdout = true
[auth.static-credentials]
{USER} = "{PASSWORD}"
""")
    return path


def client_algorithm_case(hirsel, server, settings, want, scratch):
    """want: the PASSWORD-ALGORITHM the client selects, or None when it must give up. turn-rs relays
    only between its own allocations, so against it a verified allocation is the whole check."""
    end = time.monotonic() + DEADLINE
    port = free_port()
    if server.name == 'turnserver':
        child = start_coturn(server, port, scratch)
        wait_listening(port, end)
    else:
        child = Process([server, '--config', turn_rs_config(port, scratch / f'turn-rs-{port}.toml')])
        child.expect(rf'127\.0\.0\.1:{port}', end)
    tap = Tap(port)
    try:
        if want is None or server.name != 'turnserver':
            ours = Process([hirsel, 'client', 'udp', tap.port, USER, PASSWORD, port, settings])
            try:
                ours.expect('^closed$' if want is None else r'^allocated \d+$', end)
            finally:
                ours.stop()
        else:
            client_exchange(hirsel, 'udp', tap.port, settings, end)
        if not tap.challenges or tap.selected() != want:
            raise AssertionError(f'offered {tap.offered()!r}, selected {tap.selected()}, not {want}')
    finally:
        tap.stop()
        child.stop()


def relay_algorithm_case(hirsel, client, settings, offered, want, reach):
    """client is the peer's argv for (port, user, password, peer port). want: the PASSWORD-ALGORITHM
    its last signed Allocate selects, 'none' without the attribute, or None when it never signs.
    reach: 'data' when payloads must cross, 'allocated' when the relay must admit the Allocate,
    'refused' when it must not."""
    end = time.monotonic() + DEADLINE
    ours, port, user, password = start_relay(hirsel, settings, end)
    tap, peer, theirs = Tap(int(port)), EchoPeer(), None
    try:
        theirs = Process(client(tap.port, user, password, peer.port))
        if reach == 'refused':
            try:
                theirs.child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        else:
            ours.expect('^allocated 1$', end)
        if reach == 'data':
            theirs.child.wait(timeout=max(1, end - time.monotonic()))
            if not any(d.startswith(b'Hello from turn') for _, d in peer.received) \
                    and sum('bytes from from' in line for line in theirs.drain()) != PINGS:
                raise AssertionError('no data crossed:\n' + '\n'.join(theirs.seen[-20:]))
        if reach == 'refused' and 'allocated 1' in ours.drain():
            raise AssertionError('the relay allocated')
        if tap.offered() != offered or tap.selected() != want:
            raise AssertionError(f'offered {tap.offered()}, selected {tap.selected()}, not {offered}, {want}')
    finally:
        peer.stop()
        tap.stop()
        for child in (theirs, ours):
            if child:
                child.stop()


def algorithm_cells(hirsel, built, scratch):
    """(name, run) for each peer, setting and expected choice. SHA-256 is 2 and MD5 is 1."""
    servers, turn_proto, coturn, pion = built
    # A short schedule, so a client that must give up does so within the deadline.
    required = 'turn.ClientSettings(require_sha256: Some(true), rto_ms: Some(200), rc: Some(3), rm: Some(2))'
    sha256_first, md5_first = '0002000000010000', '0001000000020000'

    def proto(*integrity):
        return lambda port, user, password, peer: [
            turn_proto, '--server', f'127.0.0.1:{port}', '--user', user, '--password', password,
            '--peer', f'127.0.0.1:{peer}', *(x for i in integrity for x in ('--integrity', i))]

    def pinger(port, user, password, peer):
        return [pion, '-host', '127.0.0.1', '-port', port, '-user', f'{user}={password}', '-realm', REALM, '-ping']

    both, old = proto('sha1', 'sha256'), proto('sha1')
    client = [
        ('turn-rs sha256-first', servers['sha256-first'], CLIENT_DEFAULTS, 2),
        ('turn-rs md5-first', servers['md5-first'], CLIENT_DEFAULTS, 1),
        ('turn-rs md5-first, require_sha256', servers['md5-first'], required, 2),
        ('coturn', coturn, CLIENT_DEFAULTS, 'none'),
        ('coturn, require_sha256', coturn, required, None),
    ]
    order = 'turn.RelaySettings(password_algorithms: Some({}))'.format
    only = 'turn.RelaySettings(require_sha256: Some(true))'
    # turn-proto signs with SHA-1 whenever it selects MD5 and refuses the MESSAGE-INTEGRITY-SHA256 that
    # RFC 8489 section 9.2.4 requires in the answer, so its MD5 rows end at the admitted Allocate.
    relay = [
        ('Sha256First, turn-proto', both, RELAY_DEFAULTS, sha256_first, 2, 'data'),
        ('Md5First, turn-proto', both, order('Md5First'), md5_first, 1, 'allocated'),
        ('Md5Only, turn-proto', both, order('Md5Only'), '00010000', 1, 'allocated'),
        ('require_sha256, turn-proto', both, only, '00020000', 2, 'data'),
        ('Sha256First, turn-proto with MD5 only', old, RELAY_DEFAULTS, sha256_first, 1, 'allocated'),
        ('require_sha256, turn-proto with MD5 only', old, only, '00020000', None, 'refused'),
        ('Md5First, Pion', pinger, order('Md5First'), md5_first, 'none', 'data'),
        ('require_sha256, Pion', pinger, only, '00020000', 'none', 'refused'),
    ]
    return [(f'client: {name}', lambda a=a: client_algorithm_case(hirsel, *a, scratch)) for name, *a in client] \
        + [(f'relay: {name}', lambda a=a: relay_algorithm_case(hirsel, *a)) for name, *a in relay]


def pion_case(hirsel, client, transport):
    end = time.monotonic() + DEADLINE
    ours, port, user, password = start_relay(hirsel, RELAY_DEFAULTS, end)
    pion = None
    try:
        pion = Process([client, '-host', '127.0.0.1', '-port', port, '-user', f'{user}={password}',
                        '-realm', REALM, '-ping'])
        code = pion.child.wait(timeout=max(1, end - time.monotonic()))
        lines = pion.drain()
        if code != 0:
            raise AssertionError(f'Pion exited {code}:\n' + '\n'.join(lines[-30:]))
        if not any('relayed-address=127.0.0.1:' in line for line in lines):
            raise AssertionError('Pion logged no relayed address:\n' + '\n'.join(lines[-30:]))
        pongs = [line for line in lines if re.search(r'\d+ bytes from from 127\.0\.0\.1:\d+ time=', line)]
        if len(pongs) != PINGS:
            raise AssertionError(f'{len(pongs)} of {PINGS} ping replies came back:\n' + '\n'.join(lines[-30:]))
        ours.expect(r'^allocated 1$', end)
    finally:
        for child in (pion, ours):
            if child:
                child.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--compiler', type=Path, required=True)
    parser.add_argument('--scratch', type=Path, required=True)
    parser.add_argument('--coturn', type=Path, default=Path('/tmp/ref-coturn'))
    parser.add_argument('--libevent', type=Path, default=Path('/tmp/ref-libevent'))
    parser.add_argument('--pion', type=Path, default=Path('/tmp/ref-pion-turn'))
    parser.add_argument('--turn-rs', type=Path, default=Path('/tmp/ref-turn-rs'))
    parser.add_argument('--turn-proto', type=Path, default=Path('/tmp/ref-turn-proto'))
    parser.add_argument('--only', choices=['coturn', 'pion', 'algorithms'])
    args = parser.parse_args()
    args.compiler = args.compiler.resolve()
    args.scratch = args.scratch.resolve()
    args.scratch.mkdir(parents=True, exist_ok=True)
    hirsel = build(args)
    suites = {
        'coturn': (build_coturn, lambda server: [
            (t, lambda t=t: coturn_case(hirsel, server, t, args.scratch)) for t in ('udp', 'tcp')]),
        'pion': (build_pion, lambda clients: [
            (t, lambda t=t: pion_case(hirsel, clients[t], t)) for t in ('udp', 'tcp')]),
        'algorithms': (build_algorithms, lambda built: algorithm_cells(hirsel, built, args.scratch)),
    }
    failed = skipped = 0
    for name, (prepare, cells) in suites.items():
        if args.only not in (None, name):
            continue
        try:
            peers = prepare(args)
        except Skip as e:
            skipped += 1
            print(f'SKIP interop_{name}', e, flush=True)
            continue
        # Every cell has its own processes and ports, so four run at a time.
        with ThreadPoolExecutor(4) as pool:
            for cell, running in [(cell, pool.submit(run)) for cell, run in cells(peers)]:
                try:
                    running.result()
                    print(f'PASS interop_{name}', cell, flush=True)
                except Exception as e:  # one failing cell must not hide the others
                    failed += 1
                    print(f'FAIL interop_{name}', cell, e, flush=True)
    return 1 if failed else 2 if skipped else 0


if __name__ == '__main__':
    raise SystemExit(main())
