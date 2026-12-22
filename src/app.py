#!/usr/bin/env python3

import json
import logging
import os
import shlex
import subprocess
import time

from src import CHROME_DRIVER, CONFIG_FILE, ROOT
from src import log

log.init()
logger = logging.getLogger('app')


def symlink_force(target, link_name):
    try:
        os.symlink(target, link_name)
    except OSError as e:
        import errno
        if e.errno == errno.EEXIST:
            os.remove(link_name)
            os.symlink(target, link_name)


def get_or_raise(env: str) -> str:
    """
    Check if needed environment variables are given.

    :param env: key
    :return: value
    """
    env_value = os.getenv(env)
    if not env_value:
        raise RuntimeError('The environment variable {0:s} is missing.'
                           'Please check docker image or Dockerfile!'.format(env))
    return env_value


def convert_str_to_bool(str: str) -> bool:
    """
    Convert string to boolean.

    :param str: given string
    :return: converted string
    """
    try:
        return str.lower() in ('yes', 'true', 't', '1')
    except AttributeError as err:
        logger.error(err)


def get_env_int(env_name: str, default_value: int) -> int:
    """
    Safely get integer value from environment variable.
    
    :param env_name: Environment variable name
    :param default_value: Default value if env var is not set or invalid
    :return: Integer value
    """
    try:
        value = os.getenv(env_name)
        if value is None:
            return default_value
        return int(value)
    except (ValueError, TypeError):
        logger.warning(f"Invalid integer value for {env_name}: {os.getenv(env_name)}, using default: {default_value}")
        return default_value


def get_env_port_from_udid(default_port: str = "5554") -> str:
    """
    Safely extract port from UDID environment variable.
    
    :param default_port: Default port if UDID is not set or invalid
    :return: Port string
    """
    udid = os.getenv('UDID')
    if udid is None:
        logger.warning(f"UDID environment variable not set, using default port: {default_port}")
        return default_port
    
    if 'emulator-' in udid:
        try:
            return udid.replace('emulator-', '')
        except AttributeError:
            logger.warning(f"Invalid UDID format: {udid}, using default port: {default_port}")
            return default_port
    else:
        logger.warning(f"UDID does not contain 'emulator-' prefix: {udid}, using as-is")
        return udid


def is_initialized(device_name) -> bool:
    config_path = os.path.join(ROOT, 'android_emulator', 'config.ini')

    if os.path.exists(config_path):
        logger.info('Found existing config file at {}.'.format(config_path))
        with open(config_path, 'r') as f:
            if any('hw.device.name={}'.format(device_name) in line for line in f):
                logger.info('Existing config file references {}. Assuming device was previously initialized.'.format(device_name))
                return True
            else:
                logger.info('Existing config file does not reference {}. Assuming new device.'.format(device_name))
                return False

    logger.info('No config file file was found at {}. Assuming new device.'.format(config_path))
    return False


ANDROID_HOME = '/root'
ANDROID_VERSION = get_or_raise('ANDROID_VERSION')
API_LEVEL = get_or_raise('API_LEVEL')
PROCESSOR = get_or_raise('PROCESSOR')
SYS_IMG = get_or_raise('SYS_IMG')
IMG_TYPE = get_or_raise('IMG_TYPE')

logger.info('Android version: {version} \n'
            'API level: {level} \n'
            'Processor: {processor} \n'
            'System image: {img} \n'
            'Image type: {img_type}'.format(version=ANDROID_VERSION, level=API_LEVEL, processor=PROCESSOR,
                                            img=SYS_IMG, img_type=IMG_TYPE))


def get_avd_abi():
    """
    Get the ABI for avdmanager -b parameter.
    avdmanager expects the tag exposed by the selected system image package.
    API 36 exposes 16 KB images through the page_size_16kb tag, while newer
    16 KB packages use the base Google APIs tag.
    """
    if API_LEVEL == '36' and IMG_TYPE.endswith('_ps16k'):
        img_tag = 'page_size_16kb'
    else:
        img_tag = IMG_TYPE[:-6] if IMG_TYPE.endswith('_ps16k') else IMG_TYPE
    return f'{img_tag}/{SYS_IMG}'


def get_emulator_cpu_cores(default_cores: int = 4) -> int:
    """Return a positive emulator CPU core count from CPU_CORES."""
    cores = get_env_int('CPU_CORES', default_cores)
    if cores <= 0:
        logger.warning(f"Non-positive CPU_CORES value: {cores}, using default: {default_cores}")
        return default_cores
    return cores


def update_avd_config(config_path: str, updates: dict, replacements: dict):
    """Update AVD config.ini in place without introducing duplicate keys."""
    with open(config_path, 'r') as fi:
        lines = fi.readlines()

    seen_keys = set()
    updated_lines = []
    for raw_line in lines:
        stripped = raw_line.strip()
        if '=' in stripped and not stripped.startswith('#'):
            key, val = stripped.split('=', 1)
            key = key.strip()
            val = val.strip()
            if key in updates:
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                updated_lines.append(f'{key}={updates[key]}\n')
                continue
            if key in replacements and val in replacements[key]:
                updated_lines.append(f'{key}={replacements[key][val]}\n')
                continue
        updated_lines.append(raw_line)

    if updated_lines and not updated_lines[-1].endswith('\n'):
        updated_lines[-1] += '\n'

    for key, val in updates.items():
        if key not in seen_keys:
            updated_lines.append(f'{key}={val}\n')

    with open(config_path, 'w') as fi:
        fi.writelines(updated_lines)


def prepare_avd(device: str, avd_name: str, dp_size: str):
    """
    Create and run android virtual device.

    :param device: Device name
    :param avd_name: Name of android virtual device / emulator
    """

    device_name_bash = device.replace(' ', r'\ ')
    skin_name = device.replace(' ', '_').lower()

    # For custom hardware profile
    profile_dst_path = os.path.join(ROOT, '.android', 'devices.xml')
    if 'samsung' in device.lower():
        # profile file name = skin name
        profile_src_path = os.path.join(ROOT, 'devices', 'profiles', '{profile}.xml'.format(profile=skin_name))
        logger.info('Hardware profile resource path: {rsc}'.format(rsc=profile_src_path))
        logger.info('Hardware profile destination path: {dst}'.format(dst=profile_dst_path))
        symlink_force(profile_src_path, profile_dst_path)

    avd_path = '/'.join([ANDROID_HOME, 'android_emulator'])
    avd_abi = get_avd_abi()
    
    # Build avdmanager command with proper ABI parameter
    creation_cmd = 'avdmanager create avd -f -n {name} -b {abi} -k "system-images;android-{api_lvl};' \
                   '{img_type};{sys_img}" -d {device} -p {path}'.format(
                       name=avd_name, abi=avd_abi, img_type=IMG_TYPE, sys_img=SYS_IMG,
                       api_lvl=API_LEVEL, device=device_name_bash, path=avd_path)
    logger.info('Command to create avd: {command}'.format(command=creation_cmd))
    subprocess.check_call(creation_cmd, shell=True)

    skin_path = '/'.join([ANDROID_HOME, 'devices', 'skins', skin_name])
    config_path = '/'.join([avd_path, 'config.ini'])
    ram_size = os.getenv('RAM', '8192m')
    cpu_cores = get_emulator_cpu_cores()
    updates = {
        'skin.path': skin_path,
        'disk.dataPartition.size': dp_size,
        'hw.ramSize': ram_size,
        'hw.cpu.ncore': str(cpu_cores),
        'hw.audioOutput': 'no',
        'hw.sensors.light': 'no',
        'hw.sensors.pressure': 'no',
        'hw.sensors.humidity': 'no',
        'hw.sensors.magnetic_field': 'no',
        'hw.sensors.magnetic_field_uncalibrated': 'no',
        'hw.sensors.gyroscope_uncalibrated': 'no',
        'hw.sensors.temperature': 'no',
        'hw.sensors.hinge': 'no',
    }
    replacements = {
        'hw.audioInput': {'yes': 'no'},
        'hw.battery': {'yes': 'no'},
        'hw.sdCard': {'yes': 'no'},
        'hw.sensors.orientation': {'yes': 'no'},
        'hw.sensors.proximity': {'yes': 'no'},
        'hw.lcd.density': {'480': '420'},
    }
    update_avd_config(config_path, updates, replacements)
    logger.info('Updated config.ini with skin, ram=%s, cpu_cores=%s', ram_size, cpu_cores)


def appium_run(avd_name: str):
    """
    Run appium server.

    :param avd_name: Name of android virtual device / emulator
    """
    appium_port = get_env_int('APPIUM_PORT', 4723)
    default_capabilities = os.getenv('DEFAULT_CAPABILITIES', '')
    default_log_path = '/var/log/supervisor/appium_logs/appium_{port}.log'.format(port=appium_port)
    appium_log_path = os.getenv('APPIUM_LOG', default_log_path)
    appium_log_dir = os.path.dirname(appium_log_path)
    if appium_log_dir:
        os.makedirs(appium_log_dir, exist_ok=True)

    cmd = 'appium --log {log} -p {appium_port} --log-timestamp --local-timezone ' \
          '--base-path /wd/hub --use-plugins=relaxed-caps,images' \
        .format(log=appium_log_path, appium_port=appium_port)

    relaxed_security = convert_str_to_bool(str(os.getenv('RELAXED_SECURITY', True)))
    logger.info('Relaxed security? {rs}'.format(rs=relaxed_security))
    if relaxed_security:
        cmd += ' --relaxed-security'
    if default_capabilities:
        cmd += " --default-capabilities '{default_capabilities}'".format(default_capabilities=default_capabilities)

    default_web_browser = os.getenv('BROWSER')
    # cmd += ' --chromedriver-executable {driver}'.format(driver=CHROME_DRIVER)
    logger.info("appium command: {command}".format(command=cmd))

    grid_connect = convert_str_to_bool(str(os.getenv('CONNECT_TO_GRID', False)))
    logger.info('Connect to selenium grid? {connect}'.format(connect=grid_connect))
    if grid_connect:
        # Ubuntu 16.04 -> local_ip = os.popen('ifconfig eth0 | grep \'inet addr:\' | cut -d: -f2 | awk \'{ print $1}\'').read().strip()
        local_ip = os.popen('ifconfig eth0 | grep \'inet\' | cut -d: -f2 | awk \'{ print $2}\'').read().strip()
        try:
            mobile_web_test = convert_str_to_bool(str(os.getenv('MOBILE_WEB_TEST', False)))
            appium_host = os.getenv('APPIUM_HOST', local_ip)
            appium_port = get_env_int('APPIUM_PORT', 4723)
            selenium_host = os.getenv('SELENIUM_HOST', '172.17.0.1')
            selenium_port = get_env_int('SELENIUM_PORT', 4444)
            selenium_timeout = get_env_int('SELENIUM_TIMEOUT', 30)
            browser_name = default_web_browser if mobile_web_test else 'android'
            create_node_config(avd_name, browser_name, appium_host, appium_port, selenium_host, selenium_port,
                               selenium_timeout)
            cmd += ' --nodeconfig {file}'.format(file=CONFIG_FILE)
        except ValueError as v_err:
            logger.error(v_err)
    subprocess.check_call(cmd, shell=True)

# Deprecated
def back_appium_run():
    """run this appium background to resolve some tasks
    """
    appium_port = get_env_int('APPIUM_PORT', 4723)
    appium_port2 = appium_port + 1
    os.environ['APPIUM_PORT2'] = str(appium_port2)
    logger.info(f"APPIUM_PORT2 set to: {os.getenv('APPIUM_PORT2')}")
    cmd = 'appium -p {appium_port} --relaxed-security --log-timestamp --local-timezone ' \
          '--base-path /wd/hub --use-plugins=relaxed-caps,images' \
        .format(appium_port=appium_port2)
    logger.info("appium2 command: {command}".format(command=cmd))
    try:
        subprocess.Popen(cmd.split())
        logger.info("Command executed successfully.")
    except Exception as e:
        logger.error(f"Error executing command: {e}")


def create_node_config(avd_name: str, browser_name: str, appium_host: str, appium_port: int, selenium_host: str,
                       selenium_port: int, selenium_timeout: int):
    """
    Create custom node config file in json format to be able to connect with selenium server.

    :param avd_name: Name of android virtual device / emulator
    :param appium_host: Host where appium server is running
    :param appium_port: Port number where where appium server is running
    :param selenium_host: Host where selenium server is running
    :param selenium_port: Port number where selenium server is running
    :param selenium_timeout: Selenium session timeout in seconds
    """
    config = {
        'capabilities': [
            {
                'platform': 'Android',
                'platformName': 'Android',
                'version': ANDROID_VERSION,
                'browserName': browser_name,
                'deviceName': avd_name,
                'maxInstances': 1,
            }
        ],
        'configuration': {
            'cleanUpCycle': 2000,
            'timeout': selenium_timeout,
            'proxy': 'org.openqa.grid.selenium.proxy.DefaultRemoteProxy',
            'url': 'http://{host}:{port}/wd/hub'.format(host=appium_host, port=appium_port),
            'host': appium_host,
            'port': appium_port,
            'maxSession': 6,
            'register': True,
            'registerCycle': 5000,
            'hubHost': selenium_host,
            'hubPort': selenium_port,
            'unregisterIfStillDownAfter': 120000
        }
    }
    logger.info('Appium node config: {config}'.format(config=config))
    with open(CONFIG_FILE, 'w') as cf:
        cf.write(json.dumps(config))


def build_emulator_command(avd_name: str, port: str, memory: str, dp_size: str,
                           is_first_run: bool, custom_args: str = '') -> list:
    """Build emulator argv without duplicating -gpu/-cores/-verbose from EMULATOR_ARGS."""
    custom_tokens = shlex.split(custom_args) if custom_args else []
    gpu_mode = os.getenv('GPU_MODE', 'auto')
    cpu_cores = get_emulator_cpu_cores()
    verbose = convert_str_to_bool(str(os.getenv('EMULATOR_VERBOSE', False)))

    cmd_args = [
        'emulator/emulator',
        f'@{avd_name}',
        '-port', str(port),
        '-timezone', 'Asia/Shanghai',
        '-no-boot-anim',
        '-accel', 'on',
    ]
    if '-gpu' not in custom_tokens:
        cmd_args.extend(['-gpu', gpu_mode])
    if '-cores' not in custom_tokens:
        cmd_args.extend(['-cores', str(cpu_cores)])
    if is_first_run:
        cmd_args.append('-wipe-data')
    cmd_args.extend([
        '-writable-system',
        '-memory', str(memory),
        '-partition-size', str(dp_size),
        '-dns-server', '10.32.51.10,10.32.51.12',
    ])
    if verbose and '-verbose' not in custom_tokens:
        cmd_args.append('-verbose')
    cmd_args.extend(custom_tokens)
    return cmd_args


def run():
    """Run app."""
    device = os.getenv('DEVICE', 'Nexus 5')
    logger.info('Device: {device}'.format(device=device))
    custom_args = os.getenv('EMULATOR_ARGS', '')
    logger.info('Custom Args: {custom_args}'.format(custom_args=custom_args))

    avd_name = os.getenv('AVD_NAME', '{device}_{version}'.format(device=device.replace(' ', '_').lower(), version=ANDROID_VERSION))
    logger.info('AVD name: {avd}'.format(avd=avd_name))
    is_first_run = not is_initialized(device)

    dp_size = os.getenv('DATAPARTITION', '16384')
    memory = os.getenv('RAM', '8192')

    if is_first_run:
        logger.info('Preparing emulator...')
        prepare_avd(device, avd_name, dp_size)

    logger.info('Run emulator...')
    if is_first_run:
        logger.info('Emulator was not previously initialized. Preparing a new one...')
    else:
        logger.info('Using previously initialized AVD...')

    port = get_env_port_from_udid()
    cmd_args = build_emulator_command(avd_name, port, memory, dp_size, is_first_run, custom_args)
    logger.info('command: {cmd}'.format(cmd=' '.join(shlex.quote(arg) for arg in cmd_args)))

    appium = convert_str_to_bool(str(os.getenv('APPIUM', False)))
    if appium:
        subprocess.Popen(cmd_args)
        logger.info('Run appium server...')
        appium_run(avd_name)
    else:
        subprocess.Popen(cmd_args, stdout=subprocess.PIPE).communicate()


if __name__ == '__main__':
    run()
