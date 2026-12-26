#!/usr/bin/env python3
"""Compare two trusted Lab Debug APKs on one disposable GitHub-hosted AVD."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

LAB = 'app.daiyu.android.lab'
MAIN = 'app.daiyu.android'
COMPONENT = LAB + '/app.daiyu.android.MainActivity'
SIDES = ('baseline', 'candidate')
PAIRS = 10
SETTLE = 5
FILTER = 'verify'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def hosted(env):
    expected = dict(GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='github-hosted',
                    RUNNER_OS='Linux', RUNNER_ARCH='X64', GITHUB_EVENT_NAME='push',
                    GITHUB_REPOSITORY='eric7h/Daiyu', GITHUB_REF='refs/heads/lab/isolated-dev')
    for key, value in expected.items():
        require(env.get(key) == value, 'refused: ' + key)
    for key in ('GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT'):
        require(re.fullmatch('[1-9][0-9]*', env.get(key, '')), 'invalid ' + key)
    for key in ('ADB_SERVER_SOCKET', 'ANDROID_ADB_SERVER_ADDRESS', 'ANDROID_ADB_SERVER_PORT',
                'ADB_SERVER_PORT', 'ADB_VENDOR_KEYS', 'ANDROID_ADB_SERVER_SOCKET'):
        require(not env.get(key), 'refused: ' + key)
    require(env.get('ANDROID_SERIAL', 'emulator-5554') == 'emulator-5554', 'unexpected serial')
    return f"labperf_{env['GITHUB_RUN_ID']}_{env['GITHUB_RUN_ATTEMPT']}"


def run(*argv, timeout=90):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    if result.returncode:
        raise RuntimeError(f'{Path(argv[0]).name} {argv[1]} failed ({result.returncode}): '
                           + (result.stderr or result.stdout).strip()[-500:])
    return result.stdout.strip()


def one(text, pattern, label):
    values = re.findall(pattern, text, re.MULTILINE)
    require(len(values) == 1, f'missing or ambiguous {label}')
    return values[0]


def apk_info(path, sdk, checker):
    tools = sdk / 'build-tools/37.0.0'
    badging = run(tools / 'aapt', 'dump', 'badging', path)
    require(one(badging, r"^package: name='([^']+)'", 'package') == LAB, 'not Lab package')
    require("application-label:'代鱼实验室'" in badging.splitlines(), 'not Lab label')
    signature = run(tools / 'apksigner', 'verify', '--min-sdk-version', '26', '--print-certs', path)
    cert = one(signature, r'^Signer #\d+ certificate SHA-256 digest: ([a-fA-F0-9]{64})$', 'signer')
    xml = path.with_suffix('.xml')
    xml.write_text(run(sdk / 'cmdline-tools/16111833/bin/apkanalyzer', 'manifest', 'print', path))
    require(run(sys.executable, '-I', '-B', checker, xml) == LAB, 'manifest rejected')
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    return dict(sha256=digest, signer_sha256=cert, package=LAB,
                min_sdk=one(badging, r"^sdkVersion:'([^']+)'", 'minSdk'),
                target_sdk=one(badging, r"^targetSdkVersion:'([^']+)'", 'targetSdk'),
                compile_sdk=one(badging, r"^package: .* compileSdkVersion='([^']+)'", 'compileSdk'),
                native_code=[line for line in badging.splitlines() if line.startswith('native-code:')])


def check_pair(apks):
    a, b = (dict(apks[side]) for side in SIDES)
    a.pop('sha256')
    b.pop('sha256')
    require(a == b, 'APK signer, SDK or ABI mismatch')


def check_avd(avd):
    home = Path(os.environ.get('ANDROID_AVD_HOME') or Path.home() / '.android/avd')
    config = (home / (avd + '.avd') / 'config.ini').read_text()
    image = one(config, r'^image\.sysdir\.1\s*=\s*(.+)$', 'system image').strip().rstrip('/')
    require(image == 'system-images/android-34/google_apis/x86_64' or
            image.endswith('/system-images/android-34/google_apis/x86_64'), 'wrong AVD image')
    return image


def transport(devices):
    lines = [s.strip() for s in devices.splitlines() if s.strip()]
    require(len(lines) == 2 and lines[0] == 'List of devices attached', 'expected exactly one device')
    match = re.fullmatch(r'emulator-5554\s+device\s+.*\btransport_id:([1-9]\d*)', lines[1])
    require(match, 'not the online local emulator')
    return match[1]


class Emulator:
    def __init__(self, sdk, avd):
        self.adb = sdk / 'platform-tools/adb'
        self.avd = avd
        self.tid = transport(run(self.adb, 'devices', '-l'))
        require(run(self.adb, '-e', 'get-serialno') == 'emulator-5554', 'wrong emulator')
        name = run(self.adb, '-s', 'emulator-5554', 'emu', 'avd', 'name').splitlines()
        require(name in ([avd], [avd, 'OK']), 'not this run’s disposable AVD')
        require(any(self.shell('getprop', key) == '1' for key in ('ro.kernel.qemu','ro.boot.qemu')), 'not QEMU')
        props = {'ro.build.version.sdk': '34',
                 'ro.product.cpu.abi': 'x86_64', 'sys.boot_completed': '1'}
        for key, value in props.items():
            require(self.shell('getprop', key) == value, 'unexpected ' + key)
        self.boot = self.boot_id()
        require(re.fullmatch(r'[0-9a-f-]{36}', self.boot), 'invalid boot ID')
        require(self.shell('am', 'get-current-user') == '0', 'expected user 0')
        self.clean()
        self.info = dict(avd=avd, boot_id=self.boot, transport_id=self.tid, properties=props,
                         fingerprint=self.shell('getprop', 'ro.build.fingerprint'))

    def command(self, *args):
        return run(self.adb, '-t', self.tid, *args)

    def shell(self, *args):
        return self.command('shell', *args)

    def boot_id(self):
        return self.shell('cat', '/proc/sys/kernel/random/boot_id')

    def same(self):
        require(transport(run(self.adb, 'devices', '-l')) == self.tid, 'transport changed')
        require(self.boot_id() == self.boot, 'emulator rebooted')

    def clean(self):
        self.same()
        installed = self.shell('pm', 'list', 'packages', '-u').splitlines()
        require('package:android' in installed, 'package inventory failed')
        for pkg in (MAIN, LAB):
            require('package:' + pkg not in installed, 'unexpected preinstalled ' + pkg)

    def pid(self):
        pid = self.shell('pidof', LAB)
        require(re.fullmatch('[1-9][0-9]*', pid), 'missing or ambiguous Lab PID')
        return pid

    def sample(self, apk, row):
        self.clean()
        require(self.command('install', '-t', str(apk)).splitlines()[-1:] == ['Success'], 'install failed')
        self.shell('am', 'force-stop', LAB)
        require('Success' in self.shell('cmd', 'package', 'compile', '-f', '-m', FILTER, LAB).splitlines(),
                'ART compilation failed')
        art = self.shell('pm', 'art', 'dump', LAB)
        states = re.findall(r'\[status=([^\]]+)\]', art)
        require(states and set(states) == {FILTER}, 'unexpected ART state: ' + str(states))
        row['art_status'] = states
        self.shell('am', 'force-stop', LAB)
        time.sleep(1)
        require(self.shell(f'pidof {LAB} || echo exit=$?') == 'exit=1', 'process still running')
        row['launch'] = self.shell('am', 'start', '-W', '-n', COMPONENT)
        print(row['launch'], file=sys.stderr, flush=True)
        row['cold_ms'] = cold_ms(row['launch'])
        pid = row['pid'] = self.pid()
        time.sleep(SETTLE)
        require(self.pid() == pid, 'process changed during settle')
        mem = self.shell('dumpsys', 'meminfo', pid)
        row['pss_kib'] = pss_kib(mem, pid)
        require(self.pid() == pid, 'process changed during meminfo')
        activities = self.shell('dumpsys', 'activity', 'activities')
        require(any(COMPONENT in line and re.search(r'\b(?:topResumedActivity|mResumedActivity)[:=]', line)
                    for line in activities.splitlines()),
                'Lab activity no longer foreground')
        self.same()
        require(self.command('uninstall', LAB) == 'Success', 'uninstall failed')
        self.clean()


def cold_ms(text):
    for key, value in [('Status', 'ok'), ('LaunchState', 'COLD'), ('Activity', COMPONENT)]:
        require(one(text, '^' + key + r':[ \t]*(.*)$', key).strip() == value, 'unexpected ' + key)
    require(not re.search(r'^(?:Warning|Error):', text, re.M), 'launch warning/error')
    return int(one(text, r'^TotalTime:[ \t]*([1-9]\d*)[ \t]*$', 'TotalTime'))


def pss_kib(mem, pid):
    require(f'MEMINFO in pid {pid} [{LAB}]' in mem, 'unexpected memory report')
    return int(one(mem, r'^[ \t]*TOTAL PSS:[ \t]*([1-9]\d*)\b', 'TOTAL PSS'))


def schedule():
    for pair in range(PAIRS + 1):
        for side in (SIDES if pair % 2 else SIDES[::-1]):
            yield pair, side


def describe(values):
    ordered = sorted(values)
    return dict(n=len(values), median=statistics.median(values),
                p90=ordered[(9 * len(values) - 1) // 10], min=min(values), max=max(values))


def summary(rows):
    require([(r['pair'], r['side']) for r in rows] == list(schedule()), 'incomplete schedule')
    result = {}
    for key in ('cold_ms', 'pss_kib'):
        a, b = ([r[key] for r in rows if r['pair'] and r['side'] == side] for side in SIDES)
        ma, mb = statistics.median(a), statistics.median(b)
        result[key] = dict(baseline=describe(a), candidate=describe(b),
                           median_delta_pct=100 * (mb - ma) / ma, baseline_over_candidate=ma / mb,
                           paired_delta=describe([y - x for x, y in zip(a, b)]))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for side in SIDES:
        parser.add_argument(side, type=Path)
    args = parser.parse_args()
    report = dict(schema=1, status='failed', pairs=PAIRS, warmup_pair=0, settle_seconds=SETTLE,
                  compiler_filter=FILTER, samples=[], apks={})
    try:
        avd = hosted(os.environ)
        sdk = Path(os.environ['ANDROID_HOME'])
        checker = Path(os.environ['GITHUB_WORKSPACE']) / 'scripts/lab/check_manifest.py'
        report['ci'] = {k: os.environ[k] for k in ('GITHUB_SHA', 'GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT')}
        with tempfile.TemporaryDirectory(dir=os.environ['RUNNER_TEMP']) as tmp:
            paths = {}
            for side in SIDES:
                src = getattr(args, side)
                require(src.is_file(), 'missing ' + side)
                paths[side] = Path(tmp) / (side + '.apk')
                shutil.copyfile(src, paths[side])
                report['apks'][side] = apk_info(paths[side], sdk, checker)
            check_pair(report['apks'])
            report['image'] = check_avd(avd)
            emulator = Emulator(sdk, avd)
            report['device'] = emulator.info
            for pair, side in schedule():
                row = dict(pair=pair, side=side, warmup=pair == 0)
                report['samples'].append(row)
                print(f'pair {pair}/{PAIRS} {side}', file=sys.stderr, flush=True)
                emulator.sample(paths[side], row)
        report['summary'] = summary(report['samples'])
        report['status'] = 'complete'
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.TimeoutExpired) as error:
        report['error'] = str(error)
        print('Lab comparison failed:', error, file=sys.stderr)
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if report['status'] == 'complete' else 2


if __name__ == '__main__':
    sys.exit(main())
