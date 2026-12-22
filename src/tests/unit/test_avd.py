"""Unit test for android virtual device creation.py."""
import os
import tempfile
from unittest import TestCase

import mock

from src import app


@mock.patch('subprocess.check_call')
class TestAvd(TestCase):
    """Unit test class to test method create_avd."""

    def setUp(self):
        self.avd_name = 'test_avd'

    @mock.patch("builtins.open", create=True)
    def test_nexus_avd_as_default(self, mocked_suprocess, mocked_open):
        self.assertFalse(mocked_suprocess.called)
        self.assertFalse(mocked_open.called)
        app.prepare_avd('Nexus 5', self.avd_name, '550m')
        self.assertTrue(mocked_suprocess.called)
        self.assertTrue(mocked_open.called)

    @mock.patch('os.symlink')
    @mock.patch("builtins.open", create=True)
    def test_samsung_avd(self, mocked_suprocess, mocked_sys_link, mocked_open):
        self.assertFalse(mocked_sys_link.called)
        self.assertFalse(mocked_suprocess.called)
        self.assertFalse(mocked_open.called)
        app.prepare_avd('Samsung Galaxy S6', self.avd_name, '550m')
        self.assertTrue(mocked_sys_link.called)
        self.assertTrue(mocked_suprocess.called)
        self.assertTrue(mocked_open.called)

    def test_api_36_16k_uses_page_size_tag(self, mocked_suprocess):
        with mock.patch.object(app, 'API_LEVEL', '36'), \
                mock.patch.object(app, 'IMG_TYPE', 'google_apis_ps16k'), \
                mock.patch.object(app, 'SYS_IMG', 'x86_64'):
            self.assertEqual('page_size_16kb/x86_64', app.get_avd_abi())

    def test_update_avd_config_deduplicates_and_replaces_keys(self, mocked_suprocess):
        with tempfile.NamedTemporaryFile('w+', delete=False) as tf:
            tf.write(
                'disk.dataPartition.size=10G\n'
                'disk.dataPartition.size=32768\n'
                'hw.ramSize = 2G\n'
                'hw.audioOutput=yes\n'
                'hw.audioInput=yes\n'
                'hw.lcd.density=480\n'
                'hw.cpu.ncore=2\n'
            )
            config_path = tf.name
        try:
            app.update_avd_config(
                config_path,
                updates={
                    'disk.dataPartition.size': '32768',
                    'hw.ramSize': '10240',
                    'hw.cpu.ncore': '4',
                    'hw.audioOutput': 'no',
                    'skin.path': '/root/devices/skins/pixel',
                },
                replacements={
                    'hw.audioInput': {'yes': 'no'},
                    'hw.lcd.density': {'480': '420'},
                },
            )
            with open(config_path, 'r') as fi:
                content = fi.read()
            lines = [line.strip() for line in content.splitlines() if line.strip()]
            self.assertEqual(lines.count('disk.dataPartition.size=32768'), 1)
            self.assertNotIn('disk.dataPartition.size=10G', lines)
            self.assertIn('hw.ramSize=10240', lines)
            self.assertIn('hw.cpu.ncore=4', lines)
            self.assertIn('hw.audioOutput=no', lines)
            self.assertIn('hw.audioInput=no', lines)
            self.assertIn('hw.lcd.density=420', lines)
            self.assertIn('skin.path=/root/devices/skins/pixel', lines)
        finally:
            os.remove(config_path)

    def tearDown(self):
        if os.getenv('DEVICE'):
            del os.environ['DEVICE']
