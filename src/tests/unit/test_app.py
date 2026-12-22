"""Unit test to test app."""
import os
from unittest import TestCase

import mock

from src import app


# https://bugs.python.org/issue21258
def mock_open(*args, **kargs):
    f_open = mock.mock_open(*args, **kargs)
    f_open.return_value.__iter__ = lambda self : iter(self.readline, '')
    return f_open


class TestApp(TestCase):
    """Unit test class to test other methods in the app."""
    
    def setUp(self):
        """Set up test environment variables."""
        # Set required environment variables for testing
        os.environ['UDID'] = 'emulator-5554'
        os.environ['ANDROID_VERSION'] = '7.1.1'
        os.environ['API_LEVEL'] = '25'
        os.environ['PROCESSOR'] = 'x86'
        os.environ['SYS_IMG'] = 'x86'
        os.environ['IMG_TYPE'] = 'google_apis'
        
    def tearDown(self):
        """Clean up test environment variables."""
        # Clean up environment variables
        test_env_vars = [
            'UDID', 'APPIUM', 'RELAXED_SECURITY',
            'CPU_CORES', 'GPU_MODE', 'EMULATOR_VERBOSE', 'EMULATOR_ARGS',
        ]
        for var in test_env_vars:
            if var in os.environ:
                del os.environ[var]

    @classmethod
    def test_symlink(self):
        res = os.path.join('testFile1.txt')
        dest = os.path.join('link_testFile1.txt')
        open(res, 'a').close()
        app.symlink_force(res, dest)
        os.remove(res)
        os.remove(dest)

    @classmethod
    def test_symlink_already_exist(self):
        res = os.path.join('testFile1.txt')
        dest = os.path.join('link_testFile1.txt')
        open(res, 'a').close()
        open(dest, 'a').close()
        app.symlink_force(res, dest)
        os.remove(res)
        os.remove(dest)

    def test_valid_env(self):
        key = 'ENV_1'
        os.environ[key] = 'test'
        app.get_or_raise(key)
        del os.environ[key]

    def test_invalid_env(self):
        with self.assertRaises(RuntimeError):
            app.get_or_raise('ENV_2')

    def test_valid_bool(self):
        self.assertEqual(app.convert_str_to_bool('True'), True)
        self.assertEqual(app.convert_str_to_bool('t'), True)
        self.assertEqual(app.convert_str_to_bool('1'), True)
        self.assertEqual(app.convert_str_to_bool('YES'), True)

    def test_invalid_bool(self):
        self.assertEqual(app.convert_str_to_bool(''), False)
        self.assertEqual(app.convert_str_to_bool('test'), False)

    def test_invalid_format(self):
        self.assertEqual(app.convert_str_to_bool(True), None)

    def test_get_avd_abi_for_standard_image(self):
        original_android_version = app.ANDROID_VERSION
        original_sys_img = app.SYS_IMG
        original_img_type = app.IMG_TYPE

        try:
            app.ANDROID_VERSION = '16.0'
            app.SYS_IMG = 'x86_64'
            app.IMG_TYPE = 'google_apis'
            self.assertEqual(app.get_avd_abi(), 'google_apis/x86_64')
        finally:
            app.ANDROID_VERSION = original_android_version
            app.SYS_IMG = original_sys_img
            app.IMG_TYPE = original_img_type

    def test_get_avd_abi_for_16k_image(self):
        original_android_version = app.ANDROID_VERSION
        original_api_level = app.API_LEVEL
        original_sys_img = app.SYS_IMG
        original_img_type = app.IMG_TYPE

        try:
            app.ANDROID_VERSION = '17.0_16k'
            app.API_LEVEL = '37'
            app.SYS_IMG = 'x86_64'
            app.IMG_TYPE = 'google_apis_ps16k'
            self.assertEqual(app.get_avd_abi(), 'google_apis/x86_64')
        finally:
            app.ANDROID_VERSION = original_android_version
            app.API_LEVEL = original_api_level
            app.SYS_IMG = original_sys_img
            app.IMG_TYPE = original_img_type

    @mock.patch('src.app.prepare_avd')
    @mock.patch('builtins.open')
    @mock.patch('subprocess.Popen')
    def test_run_with_appium(self, mocked_avd, mocked_open, mocked_subprocess):
        with mock.patch('src.app.appium_run') as mocked_appium:
            os.environ['APPIUM'] = str(True)
            app.run()
            self.assertTrue(mocked_avd.called)
            self.assertTrue(mocked_subprocess.called)
            self.assertTrue(mocked_appium.called)

    @mock.patch('src.app.prepare_avd')
    @mock.patch('builtins.open')
    @mock.patch('subprocess.Popen')
    def test_run_with_appium_and_relaxed_security(self, mocked_avd, mocked_open, mocked_subprocess):
        with mock.patch('src.app.appium_run') as mocked_appium:
            os.environ['APPIUM'] = str(True)
            os.environ['RELAXED_SECURITY'] = str(True)
            app.run()
            self.assertTrue(mocked_avd.called)
            self.assertTrue(mocked_subprocess.called)
            self.assertTrue(mocked_appium.called)

    @mock.patch('src.app.prepare_avd')
    @mock.patch('builtins.open')
    @mock.patch('subprocess.Popen')
    def test_run_without_appium(self, mocked_avd, mocked_open, mocked_subprocess):
        with mock.patch('src.app.appium_run') as mocked_appium:
            os.environ['APPIUM'] = str(False)
            app.run()
            self.assertTrue(mocked_avd.called)
            self.assertTrue(mocked_subprocess.called)
            self.assertFalse(mocked_appium.called)

    @mock.patch('builtins.open')
    @mock.patch('subprocess.Popen')
    @mock.patch('os.path.exists', mock.MagicMock(return_value=False))
    def test_it_prepares_avd_on_first_run(self, mocked_open, mocked_subprocess):
        with mock.patch('src.app.prepare_avd') as mocked_prepare_avd:
            app.run()
            self.assertFalse(app.is_initialized('Nexus 5'))
            self.assertTrue(mocked_prepare_avd.called)

    @mock.patch('subprocess.Popen')
    @mock.patch('os.path.exists', mock.MagicMock(return_value=True))
    @mock.patch('builtins.open', mock_open(read_data="\nhw.device.name=Nexus 5\n"))
    def test_it_doesnt_prepare_avd_if_config_exists(self, mocked_subprocess):
        with mock.patch('src.app.prepare_avd') as mocked_prepare_avd:
            app.run()
            self.assertTrue(app.is_initialized('Nexus 5'))
            self.assertFalse(mocked_prepare_avd.called)

    @mock.patch('subprocess.Popen')
    @mock.patch('os.path.exists', mock.MagicMock(return_value=True))
    @mock.patch('builtins.open', mock_open(read_data="\nhw.device.name=Samsung S7\n"))
    def test_it_prepares_avd_if_config_is_for_another_device(self, mocked_subprocess):
        with mock.patch('src.app.prepare_avd') as mocked_prepare_avd:
            app.run()
            self.assertFalse(app.is_initialized('Nexus 5'))
            self.assertTrue(mocked_prepare_avd.called)

    def test_build_emulator_command_defaults(self):
        cmd = app.build_emulator_command('Pixel-4730', '5554', '8192', '16384', is_first_run=True)
        self.assertIn('-gpu', cmd)
        self.assertEqual(cmd[cmd.index('-gpu') + 1], 'auto')
        self.assertIn('-cores', cmd)
        self.assertEqual(cmd[cmd.index('-cores') + 1], '4')
        self.assertIn('-wipe-data', cmd)
        self.assertNotIn('-verbose', cmd)

    def test_build_emulator_command_respects_custom_args_without_duplicates(self):
        os.environ['CPU_CORES'] = '6'
        os.environ['EMULATOR_VERBOSE'] = 'true'
        cmd = app.build_emulator_command(
            'Pixel-4730', '5554', '8192', '16384', is_first_run=False,
            custom_args='-gpu swiftshader -cores 3',
        )
        self.assertEqual(cmd.count('-gpu'), 1)
        self.assertEqual(cmd[cmd.index('-gpu') + 1], 'swiftshader')
        self.assertEqual(cmd.count('-cores'), 1)
        self.assertEqual(cmd[cmd.index('-cores') + 1], '3')
        self.assertNotIn('-wipe-data', cmd)
        self.assertIn('-verbose', cmd)

    def test_get_emulator_cpu_cores_falls_back_on_non_positive(self):
        os.environ['CPU_CORES'] = '0'
        self.assertEqual(app.get_emulator_cpu_cores(), 4)
