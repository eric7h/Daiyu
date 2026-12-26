"""Offline fixtures. Never start an SDK tool, emulator or subprocess."""
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import bench as b

HOST = dict(GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='github-hosted', RUNNER_OS='Linux',
            RUNNER_ARCH='X64', GITHUB_EVENT_NAME='push', GITHUB_REPOSITORY='eric7h/Daiyu',
            GITHUB_REF='refs/heads/lab/isolated-dev', GITHUB_RUN_ID='42', GITHUB_RUN_ATTEMPT='1')
DEVICES = 'List of devices attached\nemulator-5554  device product:test transport_id:3\n'
LAUNCH = f'Status: ok\nLaunchState: COLD\nActivity: {b.COMPONENT}\nTotalTime: 375\nWaitTime: 401\nComplete'
MEM = f'** MEMINFO in pid 123 [{b.LAB}] **\n   TOTAL PSS:   102400   TOTAL RSS: 201000   TOTAL SWAP PSS: 0'


class Offline(unittest.TestCase):
    def setUp(self):
        block = patch('bench.subprocess.run', side_effect=AssertionError('external command'))
        block.start()
        self.addCleanup(block.stop)

    def test_ci(self):
        self.assertEqual(b.hosted(HOST), 'labperf_42_1')
        for key in HOST:
            with self.assertRaises(ValueError):
                b.hosted({**HOST, key: ''})
        for key in ('ANDROID_SERIAL', 'ADB_SERVER_SOCKET', 'ANDROID_ADB_SERVER_ADDRESS'):
            with self.assertRaises(ValueError):
                b.hosted({**HOST, key: 'other'})

    def test_main_apk_rejected_before_install(self):
        with patch('bench.run', return_value=f"package: name='{b.MAIN}'") as run:
            with self.assertRaisesRegex(ValueError, 'not Lab package'):
                b.apk_info(Path('main.apk'), Path('sdk'), Path('check_manifest.py'))
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0].name, 'aapt')

    def test_same_conditions(self):
        with self.assertRaises(ValueError):
            b.check_pair(dict(baseline=dict(sha256='a', signer='x'), candidate=dict(sha256='b', signer='y')))

    def test_target(self):
        self.assertEqual(b.transport(DEVICES), '3')
        for value in ('', DEVICES + 'phone device transport_id:5', DEVICES.replace('emulator-5554', 'phone'),
                      DEVICES.replace('  device ', '  offline ')):
            with self.assertRaises(ValueError):
                b.transport(value)
        for replies in ([DEVICES, 'emulator-5554', 'persistent\nOK'],
                        [DEVICES, 'emulator-5554', 'labperf_42_1\nOK', '0', '0'],
                        [DEVICES, 'emulator-5554', 'labperf_42_1\nOK', '', '1', '33'],
                        [DEVICES, 'emulator-5554', 'labperf_42_1\nOK', '1', '33']):
            with patch('bench.run', side_effect=replies), self.assertRaises(ValueError):
                b.Emulator(Path('sdk'), b.hosted(HOST))

    def test_avd_image(self):
        with patch.dict(os.environ, ANDROID_AVD_HOME='/fixture'), patch.object(Path, 'read_text') as read:
            read.return_value = 'image.sysdir.1 = system-images/android-34/google_apis/x86_64/\n'
            b.check_avd('labperf_42_1')
            read.return_value = read.return_value.replace('34', '35')
            with self.assertRaises(ValueError):
                b.check_avd('labperf_42_1')

    def test_metrics(self):
        self.assertEqual(b.cold_ms(LAUNCH), 375)
        self.assertEqual(b.pss_kib(MEM, '123'), 102400)
        for old, new in [('COLD', 'WARM'), ('ok', 'timeout'), ('375', '0'), (b.COMPONENT, 'other'),
                         ('TotalTime', 'WaitTime'), ('Complete', 'TotalTime: 10')]:
            with self.assertRaises(ValueError):
                b.cold_ms(LAUNCH.replace(old, new))
        for data in (MEM.replace('123', '124'), MEM.replace('TOTAL PSS', 'TOTAL RSS'), MEM + '\nTOTAL PSS: 5'):
            with self.assertRaises(ValueError):
                b.pss_kib(data, '123')

    def test_sample(self):
        device = object.__new__(b.Emulator)
        device.adb, device.tid, device.boot = 'fixture', '3', 'boot'
        outputs = [DEVICES, 'boot', 'package:android', 'Success', '', 'Success', '[status=verify]', '',
                   'exit=1', LAUNCH, '123', '123', MEM, '123', 'topResumedActivity=' + b.COMPONENT,
                   DEVICES, 'boot', 'Success', DEVICES, 'boot', 'package:android']
        with patch('bench.run', side_effect=outputs) as run, patch('bench.time.sleep'):
            row = {}
            device.sample('lab.apk', row)
            self.assertEqual(row['pss_kib'], 102400)
            self.assertEqual(run.call_count, len(outputs))
            for call in run.call_args_list:
                self.assertIn(call.args[1:3], [('devices', '-l'), ('-t', '3')])
        with patch('bench.run', side_effect=outputs[:11] + ['789']), patch('bench.time.sleep'):
            with self.assertRaisesRegex(ValueError, 'process changed'):
                device.sample('lab.apk', {})

    def test_stats(self):
        rows = [dict(pair=i, side=s, cold_ms=9999 if not i else (100 if s == 'baseline' else 125),
                     pss_kib=1000+i) for i, s in b.schedule()]
        self.assertEqual([r['side'] for r in rows[2::2]], list(b.SIDES) * 5)
        stats = b.summary(rows)
        self.assertEqual(stats['cold_ms']['median_delta_pct'], 25)
        self.assertEqual(stats['cold_ms']['baseline_over_candidate'], 0.8)
        self.assertEqual(stats['cold_ms']['candidate']['max'], 125)
        self.assertEqual(stats['pss_kib']['baseline']['p90'], 1009)
        self.assertEqual(stats['pss_kib']['paired_delta']['median'], 0)
        with self.assertRaises(ValueError):
            b.summary(rows[:-1])


if __name__ == '__main__':
    unittest.main()
