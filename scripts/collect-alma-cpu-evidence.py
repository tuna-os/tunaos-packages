#!/usr/bin/env python3
"""Collect CPU evidence inside CI, never infer publication readiness.

Run on the CI host against a mounted, clean installed consumer root. The caller
must authenticate --consumer-base-reference and the provenance of compiler
observations. This collector verifies bytes/signatures and records that remaining
producer trust boundary; it does not authenticate the caller or publish packages.
Only evtest on x86-64-v2 currently has a restricted execution profile. Other
missing-note ELF objects remain blocked. No cpio member paths are extracted.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import os
import re
import resource
import secrets
import shlex
import stat
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

ALMA_FINGERPRINT = 'EE6DB7B98F5BF5EDD9DA0DE5DEE5C11CC2A1E572'
ALMA_KEY = 'https://repo.almalinux.org/almalinux/RPM-GPG-KEY-AlmaLinux-10'
MAX_RPM = 128 * 1024 * 1024
MAX_PRIMARY = 64 * 1024 * 1024
MAX_XML = 512 * 1024 * 1024
MAX_PACKAGES = 256
FETCH_RETRY_DELAYS = (5, 10, 20)  # seconds
IDENTITY_FIELDS = ('name', 'epoch', 'version', 'release', 'architecture')
QUERY = '%{NAME}\t%{EPOCHNUM}\t%{VERSION}\t%{RELEASE}\t%{ARCH}\n'
NATIVE_DBPATH = '/usr/lib/sysimage/rpm'
# Freestanding: no libc. Ubuntu 26.04 runners install amd64v3 packages, so a
# probe linked against the host's static libc already holds AVX2 code and
# dies with SIGILL under the restricted CPU before it prints anything.
CPUID_SOURCE = r'''#include <cpuid.h>
static long sys3(long n, long a, long b, long c) {
 long r;
 __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c)
                  : "rcx", "r11", "memory");
 return r;
}
static void put(const char *s) { long n = 0; while (s[n]) n++; sys3(1, 1, (long)s, n); }
static void flag(const char *name, int value) { put(name); put(value ? "1" : "0"); }
static int probe(void) {
 unsigned a,b,c,d; __cpuid(1,a,b,c,d);
 unsigned v1=(1u<<0)|(1u<<8)|(1u<<15)|(1u<<23)|(1u<<24)|(1u<<25)|(1u<<26);
 unsigned v2=(1u<<0)|(1u<<9)|(1u<<13)|(1u<<19)|(1u<<20)|(1u<<23);
 flag("v1=",(d&v1)==v1); flag(" v2=",(c&v2)==v2); flag(" avx=",!!(c&(1u<<28))); put("\n");
 if((d&v1)!=v1 || (c&v2)!=v2 || (c&(1u<<28))) return 1;
 __cpuid(0x80000001,a,b,c,d);
 flag("lahf=",!!(c&1)); flag(" longmode=",!!(d&(1u<<29))); put("\n");
 if(!(c&1) || !(d&(1u<<29))) return 2;
 __cpuid_count(7,0,a,b,c,d); flag("avx2=",!!(b&(1u<<5))); put("\n");
 return !!(b&(1u<<5));
}
__attribute__((force_align_arg_pointer, noreturn)) void _start(void) {
 sys3(60, probe(), 0, 0);
 for (;;) {}
}
'''
CPUID_CFLAGS = ['-static', '-nostdlib', '-ffreestanding', '-fno-builtin', '-fno-stack-protector',
                '-mgeneral-regs-only', '-march=x86-64', '-O1']
AVX2_SOURCE = '.global _start\n.text\n_start:\n vpbroadcastd %xmm0, %ymm0\n mov $60,%eax\n xor %edi,%edi\n syscall\n'


class CollectionError(ValueError):
    pass


def digest(data):
    return 'sha256:' + hashlib.sha256(data).hexdigest()


def bounded_file(path, limit=MAX_RPM):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > limit:
        raise CollectionError('missing-or-oversize-input')
    return path.read_bytes()


def save_json(path, value):
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + '\n')
    return digest(path.read_bytes())


def pairs(items):
    value = {}
    for key, item in items:
        if key in value:
            raise CollectionError('duplicate-json-key')
        value[key] = item
    return value


def load_json(path):
    return json.loads(bounded_file(path, 1024 * 1024), object_pairs_hook=pairs)


def run(argv, timeout=60):
    """Bound both process time and output; never invoke a shell."""
    def limits():
        resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_RPM, MAX_RPM))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            result = subprocess.run(argv, stdout=out, stderr=err, timeout=timeout,
                                    preexec_fn=limits, env={**os.environ, 'LC_ALL': 'C'})
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CollectionError('command-unavailable-or-timeout') from exc
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(MAX_RPM + 1), err.read(MAX_RPM + 1)
        if max(len(stdout), len(stderr)) > MAX_RPM:
            raise CollectionError('command-output-exceeds-bound')
        return {'argv': list(map(str, argv)), 'exitCode': result.returncode,
                'stdout': stdout.decode('utf-8', 'strict'),
                'stderr': stderr.decode('utf-8', 'strict')}


def checked(argv):
    result = run(argv)
    if result['exitCode'] != 0:
        raise CollectionError('command-failed')
    return result


class SameOriginRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        before, after = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        if after.scheme != 'https' or after.netloc != before.netloc:
            raise CollectionError('cross-origin-redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def validate_download_url(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname not in ('repo.almalinux.org', 'vault.almalinux.org', 'kitten.repo.almalinux.org') or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise CollectionError('unapproved-native-url')


def fetch(url, destination, limit):
    validate_download_url(url)
    opener = urllib.request.build_opener(SameOriginRedirect())
    for delay in (*FETCH_RETRY_DELAYS, None):
        try:
            with opener.open(url, timeout=60) as response:
                data = response.read(limit + 1)
                modified = response.headers.get('Last-Modified')
            break
        except OSError as exc:  # includes URLError and HTTPError
            status = getattr(exc, 'code', None)
            # A 4xx is the server's answer; only an outage is worth another try.
            transient = status is None or status == 429 or status >= 500
            if delay is None or not transient:
                raise CollectionError('native-download-unavailable: ' + url + ' (HTTP ' + str(status) + ')') from exc
            time.sleep(delay)
    if len(data) > limit:
        raise CollectionError('native-download-exceeds-bound')
    destination.write_bytes(data)
    return {'url': url, 'path': str(destination), 'digest': digest(data),
            'bytes': len(data), 'lastModified': modified}


@contextmanager
def cache_directory(path):
    """Open only our CAS directory; never follow cached directory symlinks."""
    descriptors = []
    directory = None
    try:
        if path is not None:
            Path(path).mkdir(parents=True, exist_ok=True)
            root = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            descriptors.append(root)
            try:
                os.mkdir('sha256', mode=0o755, dir_fd=root)
            except FileExistsError:
                pass
            directory = os.open('sha256', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root)
            descriptors.append(directory)
    except OSError:
        pass  # An unavailable cache is a miss, not an alternative proof source.
    try:
        yield directory
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def cached_blob(directory, name, limit, expected):
    if directory is None:
        return None
    try:
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(descriptor, 'rb') as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                return None
            data = source.read(limit + 1)
        if len(data) <= limit and digest(data) == expected:
            return data
    except OSError:
        pass
    return None


def store_blob(directory, name, data):
    if directory is None:
        return
    temporary = '.partial-' + secrets.token_hex(16)
    created = False
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o644, dir_fd=directory)
        created = True
        with os.fdopen(descriptor, 'wb') as target:
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    except OSError:
        pass
    finally:
        if created:
            try:
                os.unlink(temporary, dir_fd=directory)
            except OSError:
                pass


def fetch_cached(url, destination, limit, expected, cache_dir=None):
    """Reuse raw bytes only under a SHA256 freshly read from repository metadata."""
    validate_download_url(url)
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', expected):
        raise CollectionError('unsupported-cache-checksum')
    with cache_directory(cache_dir) as directory:
        data = cached_blob(directory, expected[7:], limit, expected)
        if data is not None:
            destination.write_bytes(data)
            return {'url': url, 'path': str(destination), 'digest': expected,
                    'bytes': len(data), 'lastModified': None, 'fromCache': True}
        result = fetch(url, destination, limit)
        data = bounded_file(destination, limit)
        if digest(data) != expected or result['digest'] != expected:
            raise CollectionError('native-download-digest-mismatch')
        store_blob(directory, expected[7:], data)
        return {**result, 'fromCache': False}


def timed_call(timings, phase, operation, *args):
    started = time.monotonic()
    try:
        return operation(*args)
    finally:
        timings[phase] = timings.get(phase, 0) + time.monotonic() - started


def repository_url(url):
    # Stable AlmaLinux is accepted only by minor release (10.N). The floating
    # /10/ alias drops the previous minor's NEVRAs on every point release, so it
    # cannot bind a digest-pinned image's installed packages (issue #1027).
    # A superseded minor moves to vault.almalinux.org/10.N/ (10.2 did when
    # 10.3 shipped on 2026-12-05), so that tree binds the same minor.
    if not re.fullmatch(r'https://(?:repo\.almalinux\.org/almalinux/10\.[0-9]+|vault\.almalinux\.org/10\.[0-9]+|kitten\.repo\.almalinux\.org/10-kitten)/(?:BaseOS|AppStream|CRB)/(?:x86_64_v2|aarch64)/os/', url):
        raise CollectionError('unapproved-native-repository')
    return url


def bind_release_repository(release_root, urls):
    """Return the tree every repository URL is under: the release root, or
    the vault copy of the same minor once AlmaLinux supersedes it."""
    vault_root = re.sub(r'^https://repo\.almalinux\.org/almalinux/',
                        'https://vault.almalinux.org/', release_root)
    for candidate in dict.fromkeys((release_root, vault_root)):
        if urls and all(url.startswith(candidate) for url in urls):
            return candidate
    raise CollectionError('repository-release-mismatch')


def release_repository_root(root):
    """Select the one vendor tree that retains the measured consumer's release.

    The consumer's own system-release package names it, so the tree moves with
    the pinned image digest rather than with the vendor's floating alias.
    """
    release = native_identity(checked(native_rpm_command(
        root, ['-q', '--whatprovides', 'system-release', '--qf', QUERY]))['stdout'])
    version = release['version']
    if not re.fullmatch(r'10\.[0-9]+', version):
        raise CollectionError('unsupported-native-release')
    if release['name'] == 'almalinux-kitten-release':
        return 'https://kitten.repo.almalinux.org/10-kitten/'
    if release['name'] == 'almalinux-release':
        return 'https://repo.almalinux.org/almalinux/' + version + '/'
    raise CollectionError('unsupported-native-release')


def relative_url(base, path):
    parts = urllib.parse.urlsplit(path)
    if (parts.scheme or parts.netloc or parts.query or parts.fragment or
            path.startswith('/') or '..' in PurePosixPath(path).parts or
            '%' in path or '\\' in path):
        raise CollectionError('unsafe-native-metadata-path')
    return base + path


def native_identity(text):
    lines = text.splitlines()
    if len(lines) != 1 or len(lines[0].split('\t')) != 5:
        raise CollectionError('ambiguous-native-provider')
    fields = lines[0].split('\t')
    if any(not re.fullmatch(r'[A-Za-z0-9_.+~:-]+', value) for value in fields):
        raise CollectionError('invalid-native-identity')
    return dict(zip(IDENTITY_FIELDS, fields))


def identity_key(value):
    return tuple(value[field] for field in IDENTITY_FIELDS)


class Repository:
    def __init__(self, url, output, cache_dir=None):
        self.url = repository_url(url)
        self.directory = output
        output.mkdir(parents=True, exist_ok=False)
        self.observation = fetch(url + 'repodata/repomd.xml', output / 'repomd.xml', 1024 * 1024)
        raw = (output / 'repomd.xml').read_bytes()
        if b'<!DOCTYPE' in raw or b'<!ENTITY' in raw:
            raise CollectionError('unsafe-native-xml')
        ns = {'r': 'http://linux.duke.edu/metadata/repo'}
        try:
            entries = [item for item in ET.fromstring(raw).findall('r:data', ns) if item.get('type') == 'primary']
            if len(entries) != 1:
                raise CollectionError('ambiguous-primary-metadata')
            entry = entries[0]
            checksum = entry.find('r:checksum', ns)
            location = entry.find('r:location', ns).get('href')
            expected = checksum.text
            if checksum.get('type') != 'sha256' or not re.fullmatch('[0-9a-f]{64}', expected or ''):
                raise CollectionError('unsupported-primary-checksum')
            self.primary = fetch_cached(relative_url(url, location), output / 'primary.xml.gz',
                                        MAX_PRIMARY, 'sha256:' + expected, cache_dir)
            if self.primary['digest'] != 'sha256:' + expected:
                raise CollectionError('primary-digest-mismatch')
        except (ET.ParseError, AttributeError, TypeError) as exc:
            raise CollectionError('malformed-repository-metadata') from exc

    def find(self, identity):
        namespace = 'http://linux.duke.edu/metadata/common'
        def tag(name):
            return '{' + namespace + '}' + name
        if hasattr(self, '_index'):
            matched = self._index.get(identity_key(identity), [])
            if len(matched) > 1:
                raise CollectionError('ambiguous-native-package-metadata')
            return matched[0] if matched else None
        self._index = {}
        # Decompress once to a bounded private scratch file, never archive paths.
        xml = self.directory / 'primary.xml'
        if not xml.exists():
            total, tail = 0, b''
            with gzip.open(self.directory / 'primary.xml.gz', 'rb') as source, xml.open('wb') as target:
                while chunk := source.read(1024 * 1024):
                    total += len(chunk)
                    scan = tail + chunk
                    if total > MAX_XML or b'<!DOCTYPE' in scan or b'<!ENTITY' in scan:
                        raise CollectionError('unsafe-or-oversize-primary')
                    target.write(chunk)
                    tail = chunk[-16:]
        try:
            for _, item in ET.iterparse(xml, events=('end',)):
                if item.tag != tag('package'):
                    continue
                version = item.find(tag('version'))
                actual = {'name': item.findtext(tag('name')), 'epoch': version.get('epoch'),
                          'version': version.get('ver'), 'release': version.get('rel'),
                          'architecture': item.findtext(tag('arch'))}
                checksum = item.find(tag('checksum'))
                if checksum.get('type') != 'sha256' or not re.fullmatch('[0-9a-f]{64}', checksum.text or ''):
                    raise CollectionError('unsupported-package-checksum')
                self._index.setdefault(identity_key(actual), []).append({
                    'url': relative_url(self.url, item.find(tag('location')).get('href')),
                    'digest': 'sha256:' + checksum.text,
                    'metadataDigest': digest(ET.tostring(item))})
                item.clear()
        except (ET.ParseError, AttributeError, TypeError, OSError) as exc:
            raise CollectionError('malformed-primary-metadata') from exc
        matched = self._index.get(identity_key(identity), [])
        if len(matched) > 1:
            raise CollectionError('ambiguous-native-package-metadata')
        return matched[0] if matched else None


def key_fingerprint(key, directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    result = checked(['gpg', '--homedir', str(directory), '--batch', '--with-colons',
                      '--import-options', 'show-only', '--dry-run', '--import', str(key)])
    lines = result['stdout'].splitlines()
    primary = []
    waiting = False
    for line in lines:
        if line.startswith('pub:'):
            waiting = True
        elif line.startswith('fpr:') and waiting:
            fields = line.split(':')
            if len(fields) < 10 or not re.fullmatch('[A-F0-9]{40}', fields[9]):
                raise CollectionError('malformed-signing-key-fingerprint')
            primary.append(fields[9])
            waiting = False
    if len(primary) != 1:
        raise CollectionError('ambiguous-signing-key')
    return primary[0], result


def verify_signature(rpm, key, fingerprint, directory):
    actual, key_observation = key_fingerprint(key, directory / 'gnupg')
    if actual != fingerprint:
        raise CollectionError('signing-key-fingerprint-mismatch')
    db = directory / 'rpmdb'
    db.mkdir(parents=True, exist_ok=True)
    checked(['rpm', '--dbpath', str(db.resolve()), '--initdb'])
    checked(['rpm', '--dbpath', str(db.resolve()), '--import', str(key)])
    result = checked(['rpm', '--dbpath', str(db.resolve()), '-Kv', str(rpm)])
    text = result['stdout'] + result['stderr']
    if (re.search(r'NOT OK|NOKEY|NOTTRUSTED', text) or
            # RPM 4 prints "key ID <last 8>"; RPM 6 prints "key fingerprint: <all 40>".
            not re.search(r'Signature.*(?:key ID ' + fingerprint[-8:].lower() +
                          r'|key fingerprint: ' + fingerprint.lower() + r'): OK', text, re.I) or
            'Payload SHA256 digest: OK' not in text):
        raise CollectionError('unverified-rpm-signature')
    return {'fingerprint': actual, 'keyDigest': digest(bounded_file(key)),
            'keyObservation': key_observation, 'verification': result,
            'artifactDigest': digest(bounded_file(rpm))}


def compiler_flags(observation, baseline):
    if (not isinstance(observation, dict) or type(observation.get('schemaVersion')) is not int or observation['schemaVersion'] != 1 or
            observation.get('cpuBaseline') != baseline or not isinstance(observation.get('flags'), dict)):
        raise CollectionError('invalid-compiler-observation')
    flags = []
    for key, value in sorted(observation['flags'].items()):
        if value is not None:
            if not isinstance(value, str):
                raise CollectionError('invalid-compiler-flags')
            flags.extend([key + '=' + value] if key == 'GOAMD64' else shlex.split(value))
    if not flags:
        raise CollectionError('missing-compiler-flags')
    return flags


def native_rpm_command(root, arguments):
    database = (root / NATIVE_DBPATH.lstrip('/')).resolve()
    if not database.is_relative_to(root.resolve()) or not database.is_dir():
        raise CollectionError('missing-or-unsafe-native-rpm-database')
    return ['rpm', '--root', str(root), '--dbpath', NATIVE_DBPATH, *arguments]


def vendor_input_path(output, index):
    # Publication scripts recursively select *.rpm; vendor evidence must never
    # enter that candidate/signing namespace.
    return output / ('native-' + str(index) + '.rpm.input')


def require_installed(root, name, expected):
    actual = native_identity(checked(native_rpm_command(root, ['-q', '--qf', QUERY, name]))['stdout'])
    if actual != expected:
        raise CollectionError('installed-native-identity-mismatch')


def bind_installed_elf(root, name, data):
    relative = PurePosixPath(name)
    if relative.is_absolute() or '..' in relative.parts:
        raise CollectionError('unsafe-installed-elf-path')
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or digest(bounded_file(path)) != digest(data):
        raise CollectionError('installed-elf-byte-mismatch')


def restricted_evtest(cpu, artifacts, payloads, output):
    """Only missing-note loader is covered by this deliberately narrow profile."""
    candidates = [a for a in artifacts if a.get('_nativeIdentity', {}).get('name') == 'evtest']
    if len(candidates) != 1:
        raise CollectionError('unsupported-restricted-execution-profile')
    executable = [b for name, b in payloads[candidates[0]['digest']] if name == './usr/bin/evtest']
    loaders = [(a, b) for a in artifacts for _, b in payloads[a['digest']]
               if cpu.inspect_elf(b).get('soname') == 'ld-linux-x86-64.so.2']
    if len(executable) != 1 or len(loaders) != 1:
        raise CollectionError('ambiguous-restricted-loader-or-executable')
    directory = output / 'restricted'
    directory.mkdir(exist_ok=False)
    # Only fixed, generated paths receive authenticated selected ELF bytes.
    for artifact in artifacts:
        for _, body in payloads[artifact['digest']]:
            soname = cpu.inspect_elf(body).get('soname')
            if soname:
                if not re.fullmatch(r'[A-Za-z0-9_.+-]+', soname):
                    raise CollectionError('unsafe-soname')
                path = directory / soname
                if path.exists() and path.read_bytes() != body:
                    raise CollectionError('ambiguous-execution-library')
                path.write_bytes(body)
                path.chmod(0o755)
    (directory / 'evtest').write_bytes(executable[0])
    (directory / 'evtest').chmod(0o755)
    (directory / 'cpuid.c').write_text(CPUID_SOURCE)
    (directory / 'avx2.S').write_text(AVX2_SOURCE)
    checked(['gcc', *CPUID_CFLAGS, '-o', str(directory / 'cpuid'), str(directory / 'cpuid.c')])
    checked(['gcc', '-nostdlib', '-static', '-o', str(directory / 'avx2'), str(directory / 'avx2.S')])
    runner = qemu_x86_64_runner()
    runner_digest = digest(bounded_file(runner))
    prefix = [str(runner), '-cpu', 'Nehalem-v1']
    positive = checked(prefix + [str(directory / 'cpuid')])
    if not all(token in positive['stdout'] for token in ('v1=1', 'v2=1', 'avx=0', 'lahf=1', 'longmode=1', 'avx2=0')):
        raise CollectionError('restricted-cpuid-not-proved')
    negative = run(prefix + [str(directory / 'avx2')])
    if negative['exitCode'] != -4:
        raise CollectionError('restricted-avx2-control-did-not-sigill')
    loader = directory / 'ld-linux-x86-64.so.2'
    version = checked(prefix + [str(loader), '--version'])
    execution = checked(prefix + [str(loader), '--library-path', str(directory), str(directory / 'evtest'), '--version'])
    if not re.search(r'evtest\s+' + re.escape(candidates[0]['_nativeIdentity']['version']) + r'\b', execution['stdout']):
        raise CollectionError('unexpected-evtest-execution-output')
    evidence = {'runnerDigest': runner_digest, 'runnerVersion': checked([str(runner), '--version']),
                'cpuModel': 'Nehalem-v1', 'positive': positive, 'negative': negative,
                'loaderVersion': version, 'execution': execution,
                'inputs': [{'name': path.name, 'digest': digest(bounded_file(path))} for path in sorted(directory.iterdir())]}
    evidence_digest = save_json(output / 'restricted-execution.json', evidence)
    artifact, body = loaders[0]
    artifact['execution'] = {'artifactDigest': artifact['digest'], 'baseline': 'x86-64-v2',
                             'runnerDigest': runner_digest, 'evidenceDigest': evidence_digest,
                             'exitCode': 0, 'elfDigests': [digest(body)]}


# Ubuntu 26.04 drops the qemu-user-static package: qemu-user ships a
# static-pie /usr/bin/qemu-x86_64 instead. Older images still ship the
# -static name. The runner digest records which binary ran.
QEMU_X86_64_RUNNERS = (Path('/usr/bin/qemu-x86_64-static'), Path('/usr/bin/qemu-x86_64'))


def qemu_x86_64_runner():
    for candidate in QEMU_X86_64_RUNNERS:
        if candidate.is_file():
            return candidate
    raise CollectionError('qemu-x86_64-runner-missing')


def collect(args, cpu):
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    root = Path(args.consumer_root).resolve()
    if (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/-]*@sha256:[0-9a-f]{64}', args.consumer_base_reference) or
            '://' in args.consumer_base_reference or '..' in PurePosixPath(args.consumer_base_reference.split('@')[0]).parts):
        raise CollectionError('consumer-base-not-immutable')
    if not re.fullmatch('[0-9a-f]{40}', args.source_revision) or not re.fullmatch(r'[A-Za-z0-9._:-]{1,160}', args.attempt_identity):
        raise CollectionError('invalid-ci-source-or-attempt-identity')
    observation = {'schemaVersion': 1, 'kind': 'alma-cpu-collection', 'scope': args.scope,
                   'measuredAt': datetime.now(UTC).isoformat(),
                   'sourceRevision': args.source_revision, 'attemptIdentity': args.attempt_identity,
                   'consumerBaseReference': args.consumer_base_reference,
                   'requiredTrust': ['authenticated-ci-producer', 'authenticated-consumer-base'],
                   'readiness': False, 'signatures': [], 'transformations': [], 'blockers': []}
    document = {'schemaVersion': 1, 'baseline': args.baseline, 'artifacts': []}
    payloads = {}
    timings = observation['phaseSeconds'] = {}
    started = time.monotonic()
    cache_dir = getattr(args, 'cache_dir', None)
    try:
        if args.baseline != 'x86-64-v2':
            raise CollectionError('unsupported-native-arm-execution-profile')
        installed = checked(native_rpm_command(root, ['-qa', '--qf', QUERY]))
        installed['stdout'] = '\n'.join(sorted(installed['stdout'].splitlines())) + '\n'
        observation['installedInventoryDigest'] = save_json(output / 'installed-inventory.json', installed)
        compiler = load_json(args.compiler_observation)
        flags = compiler_flags(compiler, args.baseline)
        compiler_digest = digest(bounded_file(args.compiler_observation))
        (output / 'compiler-observation.json').write_bytes(bounded_file(args.compiler_observation))
        unsigned = args.unsigned_artifact or []
        if args.scope != 'unsigned' and len(unsigned) != len(args.artifact):
            raise CollectionError('missing-pre-sign-artifact-binding')
        if args.scope != 'unsigned' and (not args.candidate_key or not re.fullmatch('[A-F0-9]{40}', args.candidate_fingerprint or '')):
            raise CollectionError('missing-candidate-signing-identity')
        for index, source in enumerate(args.artifact):
            source = Path(source).resolve()
            original = Path(unsigned[index]).resolve() if unsigned else source
            identity = cpu.rpm_identity(source)
            if identity['name'] != 'evtest':
                raise CollectionError('unsupported-candidate-execution-profile')
            if (identity != cpu.rpm_identity(original) or
                    cpu.command_bytes(['rpm2cpio', str(source)]) != cpu.command_bytes(['rpm2cpio', str(original)])):
                raise CollectionError('signing-transformation-changed-native-payload')
            require_installed(root, identity['name'] + '.' + identity['architecture'], identity)
            bodies = cpu.rpm_elfs(source)
            for name, body in bodies:
                timed_call(timings, 'byte-binding', bind_installed_elf, root, name, body)
            artifact_digest = digest(bounded_file(source))
            if args.scope != 'unsigned':
                observation['signatures'].append(timed_call(
                    timings, 'signature-verification', verify_signature,
                    source, Path(args.candidate_key), args.candidate_fingerprint,
                    output / ('candidate-signature-' + str(index))))
            transformation = {'unsignedArtifactDigest': digest(bounded_file(original)),
                              'signedArtifactDigest': artifact_digest, 'nativeIdentity': identity,
                              'compilerObservationDigest': compiler_digest, 'nativePayloadUnchanged': True}
            observation['transformations'].append(transformation)
            evidence_digest = save_json(output / ('compiler-binding-' + str(index) + '.json'), transformation)
            record = {'path': str(source), 'digest': artifact_digest, '_nativeIdentity': identity,
                      'compiler': {'artifactDigest': artifact_digest, 'flags': flags, 'evidenceDigest': evidence_digest},
                      'dependencyDigests': [], 'libraryProviders': {}}
            document['artifacts'].append(record)
            payloads[artifact_digest] = bodies
        key = output / 'alma10.asc'
        observation['nativeKey'] = timed_call(timings, 'input-acquisition', fetch, ALMA_KEY, key, 100000)
        native_arch = 'x86_64_v2' if args.baseline == 'x86-64-v2' else 'aarch64'
        if any('/' + native_arch + '/os/' not in repository_url(url) for url in args.repository):
            raise CollectionError('repository-architecture-baseline-mismatch')
        observation['nativeReleaseRepository'] = bind_release_repository(
            release_repository_root(root), args.repository)
        repositories = [timed_call(timings, 'input-acquisition', Repository, url,
                                   output / ('repository-' + str(i)), cache_dir)
                        for i, url in enumerate(args.repository)]
        observation['repositories'] = [{'repomd': repo.observation, 'primary': repo.primary} for repo in repositories]
        by_identity = {identity_key(a['_nativeIdentity']): a for a in document['artifacts']}
        cursor = 0
        while cursor < len(document['artifacts']):
            artifact = document['artifacts'][cursor]
            cursor += 1
            for _, body in payloads[artifact['digest']]:
                for soname in cpu.inspect_elf(body)['needed']:
                    if not re.fullmatch(r'[A-Za-z0-9_.+-]+', soname):
                        raise CollectionError('unsupported-native-soname')
                    query = soname + ('()(64bit)' if args.baseline in ('x86-64-v2', 'armv8-a') else '')
                    identity = native_identity(checked(native_rpm_command(root, ['-q', '--whatprovides', query, '--qf', QUERY]))['stdout'])
                    record = by_identity.get(identity_key(identity))
                    if record is None:
                        if len(by_identity) >= MAX_PACKAGES:
                            raise CollectionError('native-closure-exceeds-bound')
                        matches = [(repo, match) for repo in repositories
                                   if (match := timed_call(timings, 'primary-index', repo.find, identity))]
                        if len(matches) != 1:
                            raise CollectionError('missing-or-ambiguous-native-metadata-provider')
                        repo, match = matches[0]
                        native = vendor_input_path(output, len(by_identity))
                        download = timed_call(timings, 'input-acquisition', fetch_cached, match['url'],
                                              native, MAX_RPM, match['digest'], cache_dir)
                        if download['digest'] != match['digest'] or cpu.rpm_identity(native) != identity:
                            raise CollectionError('native-rpm-identity-or-digest-mismatch')
                        signature = timed_call(
                            timings, 'signature-verification', verify_signature, native,
                            key, ALMA_FINGERPRINT,
                            output / ('native-signature-' + str(len(by_identity))))
                        signature_digest = save_json(output / ('native-signature-' + str(len(by_identity)) + '.json'), signature)
                        bodies = cpu.rpm_elfs(native)
                        for name, value in bodies:
                            timed_call(timings, 'byte-binding', bind_installed_elf, root, name, value)
                        elf_evidence = [{'path': name, **cpu.inspect_elf(value)} for name, value in bodies]
                        baseline_digest = save_json(output / ('native-elf-' + str(len(by_identity)) + '.json'), elf_evidence)
                        record = {'path': str(native), 'digest': download['digest'], '_nativeIdentity': identity,
                                  'dependencyDigests': [], 'libraryProviders': {},
                                  'vendorProof': {'artifactDigest': download['digest'], 'nativeIdentity': identity,
                                                  'repositorySnapshotDigest': repo.observation['digest'],
                                                  'signingIdentity': ALMA_FINGERPRINT,
                                                  'signatureEvidenceDigest': signature_digest,
                                                  'baselineEvidenceDigest': baseline_digest, 'baseline': args.baseline}}
                        document['artifacts'].append(record)
                        by_identity[identity_key(identity)] = record
                        payloads[record['digest']] = bodies
                        observation['signatures'].append(signature)
                    if not any(cpu.inspect_elf(value).get('soname') == soname for _, value in payloads[record['digest']]):
                        raise CollectionError('installed-provider-does-not-supply-soname')
                    artifact['libraryProviders'][soname] = record['digest']
                    if record['digest'] not in artifact['dependencyDigests']:
                        artifact['dependencyDigests'].append(record['digest'])
        missing = any(cpu.inspect_elf(body)['isaNeeded'] is None for artifact in document['artifacts'] for _, body in payloads[artifact['digest']])
        final_inventory = checked(native_rpm_command(root, ['-qa', '--qf', QUERY]))['stdout']
        if '\n'.join(sorted(final_inventory.splitlines())) + '\n' != installed['stdout']:
            raise CollectionError('consumer-inventory-changed-during-collection')
        if missing:
            if args.baseline != 'x86-64-v2':
                observation['blockers'].append('unsupported-native-arm-execution-profile')
            else:
                try:
                    timed_call(timings, 'restricted-execution', restricted_evtest, cpu,
                               document['artifacts'], payloads, output)
                except CollectionError as exc:
                    observation['blockers'].append(str(exc))
    except (CollectionError, cpu.BaselineError, OSError, ValueError) as exc:
        observation['blockers'].append(str(exc))
    for artifact in document['artifacts']:
        artifact.pop('_nativeIdentity', None)
    save_json(output / 'verifier-input.json', document)
    try:
        result = cpu.verify(document)
    except cpu.BaselineError as exc:
        result = {'status': 'blocked', 'readiness': False, 'blockers': [{'code': str(exc)}]}
    save_json(output / 'verifier-result.json', result)
    observation['status'] = 'blocked' if observation['blockers'] or result['status'] != 'evidence-bound' else 'evidence-bound'
    observation['verifierInputDigest'] = digest((output / 'verifier-input.json').read_bytes())
    observation['verifierResultDigest'] = digest((output / 'verifier-result.json').read_bytes())
    timings['collection-total'] = time.monotonic() - started
    observation['phaseSeconds'] = {phase: round(seconds, 3) for phase, seconds in timings.items()}
    save_json(output / 'collection.json', observation)
    return observation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', action='append', required=True)
    parser.add_argument('--unsigned-artifact', action='append')
    parser.add_argument('--compiler-observation', required=True)
    parser.add_argument('--consumer-root', required=True)
    parser.add_argument('--consumer-base-reference', required=True)
    parser.add_argument('--source-revision', required=True)
    parser.add_argument('--attempt-identity', required=True)
    parser.add_argument('--baseline', choices=['x86-64-v2', 'armv8-a'], required=True)
    parser.add_argument('--repository', action='append', required=True)
    parser.add_argument('--candidate-key')
    parser.add_argument('--candidate-fingerprint')
    parser.add_argument('--scope', choices=['unsigned', 'candidate', 'public'], required=True)
    parser.add_argument('--cache-dir', type=Path,
                        help='Optional raw SHA256 input cache; never caches proof or keys')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('alma_cpu_verifier', Path(__file__).with_name('verify-cpu-baseline.py'))
    cpu = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cpu)
    try:
        result = collect(args, cpu)
    except (CollectionError, OSError, ValueError) as exc:
        parser.exit(2, 'CPU collection blocked: ' + str(exc) + '\n')
    print(json.dumps({key: result.get(key) for key in
                      ('status', 'readiness', 'blockers', 'phaseSeconds')}, sort_keys=True))
    if result['status'] != 'evidence-bound':
        verifier_result = json.loads((Path(args.output) / 'verifier-result.json').read_text())
        print(json.dumps({'verifierBlockers': verifier_result.get('blockers', [])}, sort_keys=True))
    raise SystemExit(0 if result['status'] == 'evidence-bound' else 1)


if __name__ == '__main__':
    main()
