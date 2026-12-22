"""install.py without a player: the catalogs' packages and the server's apps on a card folder,
the dry run, the confirmation, and what the card step refuses."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'scripts'))
import package  # noqa: E402
from firmware_profile import load_profile  # noqa: E402
from installer import card as cards  # noqa: E402
PROFILE = load_profile()['version']


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class InstallerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.local = self.root/'local'
        self.local.mkdir()
        self.app_zip = self.app(self.local/'player.zip', 'Disc Player', 'p1')
        app_entry = dict(name='Disc Player', version='p1', api=1, license='MIT', default=True,
                         source=dict(url=None, sha256=digest(self.app_zip), size=self.app_zip.stat().st_size),
                         verified=dict(date='2026-10-03', acceptance='test'))
        server = self.folder('disc-server', 'service', 'bin/run', catalog=dict(schema=1, kind='apps', entries=[app_entry]))
        menu = self.folder('disc-menu', 'menu', 'bin/mq_ui')
        entries = []
        for name, role, folder in (('disc-server', 'service', server), ('disc-menu', 'menu', menu)):
            archive = self.local/f'{name}.zip'
            package.zip_package(folder, archive)
            entries.append(dict(name=name, role=role, version='9', profiles=[PROFILE], bootApi=1, license='MIT', default=True,
                                source=dict(url=None, sha256=digest(archive), size=archive.stat().st_size),
                                verified=dict(date='2026-10-03', acceptance='test')))
        self.catalog = self.root/'packages.json'
        self.catalog.write_text(json.dumps(dict(schema=1, kind='packages', entries=entries)))
        self.image = self.root/'disc-boot-v257-review-only.bin'
        self.image.write_bytes(b'an image built before')

    def folder(self, name, role, entry, catalog=None):
        folder = self.root/'src'/name
        (folder/entry).parent.mkdir(parents=True)
        (folder/entry).write_text('#!/bin/sh\nexit 0\n')
        (folder/entry).chmod(0o755)
        if catalog:
            (folder/'catalog').mkdir()
            (folder/'catalog/apps.json').write_text(json.dumps(catalog))
        # As the catalog names them today: the server of boot API 1 (role service, the controller).
        package.describe(folder, name, '9', role, entry, profiles=[PROFILE], boot_api=1)
        return folder

    def app(self, path, name, version, extra=None):
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr(f'{name}/app.json', json.dumps(dict(schema=1, name=name, version=version)))
            z.writestr(f'{name}/index.html', '<!doctype html><title>player</title>')
            for entry, data in (extra or {}).items():
                z.writestr(entry, data)
        return path

    def install(self, *args):
        result = subprocess.run([sys.executable, str(ROOT/'install.py'), '--plain', '--image', str(self.image), '--catalog', str(self.catalog),
                                 '--from', str(self.local), '--work', str(self.root/'run'), *args],
                                capture_output=True, text=True, timeout=120, env=dict(os.environ, DISC_INSTALL_ANY_CARD='1'))
        report = json.loads((self.root/'run/report.json').read_text())
        return result, report

    def test_one_program_at_a_time_on_the_player(self):
        """The run-lock diskOS's installer and discfw's flasher take: a held lock stops a run that drives the
        player before anything, the guest's and a dry run take none, and the lock goes with the run."""
        import argparse
        import fcntl
        import io
        from unittest import mock
        from installer import flow, runlock, tui
        path = str(self.root/'installer.lock')
        args = argparse.Namespace(dry_run=False, yes=True, plain=True, ota=None, image=str(self.image), emulator=None, card=None,
                                  package=None, app=None, packages_from=[str(self.local)], download=False, work=str(self.root/'run'),
                                  catalog=str(self.catalog), simulate=None, simulate_small=False, fault=None, restore=False, guest=False,
                                  diskos=None, libusb=None)
        with mock.patch.object(runlock, 'PATH', path):
            held = os.open(path, os.O_CREAT | os.O_RDONLY, 0o644)
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                installer = flow.Installer(args, tui.Screen(look='plain', stream=io.StringIO()))
                with mock.patch.object(installer, 'check', side_effect=AssertionError('checked while another installer runs')):
                    self.assertEqual(installer.run(), 1)
                self.assertIn('Another installer is using the player', installer.report['status'])
                dry = argparse.Namespace(**dict(vars(args), dry_run=True))
                installer = flow.Installer(dry, tui.Screen(look='plain', stream=io.StringIO()))
                with mock.patch.object(installer, 'check', side_effect=flow.Stop('checked')):
                    installer.run()
                self.assertEqual(installer.report['status'], 'stopped: checked', 'a dry run drives no player and takes no lock')
            finally:
                os.close(held)
            installer = flow.Installer(args, tui.Screen(look='plain', stream=io.StringIO()))
            def check():
                with self.assertRaises(runlock.Busy):
                    runlock.RunLock().__enter__()
                raise flow.Stop('checked')
            with mock.patch.object(installer, 'check', side_effect=check):
                installer.run()
            self.assertEqual(installer.report['status'], 'stopped: checked', 'held for the run')
            with runlock.RunLock():
                pass            # released when the run ended
            os.symlink(path, str(self.root/'link.lock'))
            with self.assertRaises(runlock.Busy):
                runlock.RunLock(str(self.root/'link.lock')).__enter__()

    def test_a_dry_run_stages_into_its_own_folder(self):
        result, report = self.install('--dry-run', '--yes')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(report['status'], 'prepared')
        card = self.root/'run/card'
        self.assertTrue((card/'.disc/boot/install/controller/package.json').exists())
        self.assertTrue((card/'.disc/boot/install/menu/package.json').exists())
        self.assertEqual(json.loads((card/'Apps/Disc Player/app.json').read_text())['version'], 'p1')
        self.assertEqual((card/'.disc/dev/usb-console').read_text(), 'DISC_WEB_LOCAL_ROOT_CONSOLE\n')
        self.assertEqual([s['step'] for s in report['steps']], ['check', 'firmware', 'packages', 'card', 'player', 'first boot'])
        self.assertFalse(report['steps'][4]['written'], 'the player is not written in this part')

    def test_packages_only_stage_the_card_without_an_image_or_the_player(self):
        """install.py --packages (owner, 2026-10-10): the chosen packages and apps on the card for the player's
        boot menu; FiiO's update, the image's tools and libusb are not needed (none on this PATH)."""
        card = self.root/'card'
        card.mkdir()
        result = subprocess.run([sys.executable, str(ROOT/'install.py'), '--plain', '--packages', '--yes', '--card', str(card),
                                 '--catalog', str(self.catalog), '--from', str(self.local), '--work', str(self.root/'run')],
                                capture_output=True, text=True, timeout=120,
                                env=dict(os.environ, DISC_INSTALL_ANY_CARD='1', PATH='/nonexistent'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads((self.root/'run/report.json').read_text())
        self.assertEqual((report['status'], report['packagesOnly']), ('prepared', True))
        self.assertEqual([s['step'] for s in report['steps']], ['check', 'packages', 'card', 'on the player'])
        self.assertIsNone(report['steps'][2]['expected'], 'no image for the first start to check')
        self.assertTrue((card/'.disc/boot/install/controller/package.json').exists())
        self.assertTrue((card/'.disc/boot/install/menu/package.json').exists())
        self.assertTrue((card/'Apps/Disc Player/app.json').exists())
        self.assertIn('the boot menu offers the packages on the card', ' '.join(result.stdout.split()))
        self.assertNotIn('Firmware and image', result.stdout)

    def test_packages_only_take_no_option_of_the_player(self):
        for extra in (['--ota', str(self.root)], ['--image', str(self.image)], ['--guest'], ['--restore'], ['--simulate']):
            result = subprocess.run([sys.executable, str(ROOT/'install.py'), '--plain', '--packages', *extra],
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 2, extra)
            self.assertIn('--packages only stages packages on the card', result.stderr)

    def test_the_card_is_written_only_when_confirmed(self):
        card = self.root/'card'
        card.mkdir()
        result, report = self.install('--card', str(card))
        self.assertEqual(result.returncode, 1)
        self.assertIn('confirm with --yes', report['status'])
        self.assertEqual(list(card.iterdir()), [], 'nothing written without the confirmation')
        result, report = self.install('--card', str(card), '--yes')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue((card/'.disc/boot/install/controller').is_dir() and (card/'Apps/Disc Player').is_dir())

    def test_a_package_without_a_local_file_stops_the_run(self):
        (self.local/'disc-menu.zip').unlink()
        result, report = self.install('--dry-run', '--yes')
        self.assertEqual(result.returncode, 1)
        self.assertIn('disc-menu 9: no local file with sha256', report['status'])

    def test_an_archive_not_found_is_asked_for(self):
        """Asked where a missing archive is: a wrong answer asks again, a dropped folder (escaped
        spaces) is looked in, and the run goes on; without questions it stops as before."""
        import argparse
        import builtins
        import io
        from unittest import mock
        from installer import flow, tui
        elsewhere = self.root/'my archives'
        elsewhere.mkdir()
        (self.local/'disc-menu.zip').rename(elsewhere/'disc-menu.zip')
        args = argparse.Namespace(dry_run=True, yes=False, plain=True, ota=None, image=str(self.image), emulator=None, card=None,
                                  package=None, app=None, packages_from=[str(self.local)], download=False, work=str(self.root/'run'),
                                  catalog=str(self.catalog), simulate=None, simulate_small=False, fault=None, restore=False, guest=False,
                                  diskos=None, libusb=None)
        screen = io.StringIO()
        installer = flow.Installer(args, tui.Screen(look='plain', stream=screen))
        installer.interactive = True
        answers = [str(self.root/'nowhere'), str(elsewhere).replace(' ', '\\ ') + ' ']
        with mock.patch.object(tui, 'read_key', return_value='enter'), mock.patch.object(builtins, 'input', side_effect=answers):
            self.assertEqual(installer.run(), 0, installer.report['status'])
        self.assertIn('nowhere does not exist.', ' '.join(screen.getvalue().split()))
        self.assertIn(elsewhere, installer.places, 'the next archives are looked for there too')
        self.assertTrue((self.root/'run/card/.disc/boot/install/menu/package.json').is_file())
        installer = flow.Installer(args, tui.Screen(look='plain', stream=io.StringIO()))
        installer.interactive = True
        with mock.patch.object(tui, 'read_key', return_value='enter'), mock.patch.object(builtins, 'input', side_effect=['']):
            installer.places = [self.local]
            self.assertEqual(installer.run(), 1)
        self.assertIn('disc-menu 9: no local file with sha256', installer.report['status'])

    def release_catalog(self, dist, v='2.57.9'):
        """The test's catalog as a release names its own packages: this release's menu, disc-health and disc-network, by default."""
        import release
        catalog = json.loads(self.catalog.read_text())
        for entry in catalog['entries']:
            if entry['name'] == 'disc-menu':
                menu = dist/f'disc-menu-{v}.zip'
                entry.update(version=v, source=dict(url=release.url(v, menu.name), sha256=digest(menu), size=menu.stat().st_size))
        for name in ('disc-health', 'disc-network'):
            zipped = dist/f'{name}-{v}.zip'
            catalog['entries'].append(dict(name=name, role='service', version=v, profiles=[PROFILE], bootApi=2, license='MIT',
                                           default=True, source=dict(url=release.url(v, zipped.name), sha256=digest(zipped),
                                                                       size=zipped.stat().st_size),
                                           verified=dict(date='2026-10-09', acceptance='test')))
        return catalog

    def test_the_installers_archive_runs_without_the_repository(self):
        """Plan, stage 6: the installer for users is one archive (release.py installer): install.py with what
        it reads, this release's files and the default server and apps; run from where it was unpacked, its
        own packages come first (offline here) and the run is kept in the user's folder, not in the archive."""
        import release
        # The archive's own release is its newest record: a number after every record of the repository.
        v = '2.57.%d' % (max(int(p.stem.split('.')[2]) for p in (ROOT/'releases').glob('2.57.*.json')) + 1)
        mips = self.root/'mips'
        mips.mkdir()
        for name in ('disc-boot', 'disc-usb-console', 'disc-menu', 'disc-health', 'disc-network'):
            (mips/name).write_bytes(b'\x7fELF' + name.encode() * 100)
        (mips/'build-id').write_text('b43034ba1e27\n')

        def payloads(firmware, diskos, output):
            for name, source in release.payload_members(output, release.firmware_chips(firmware)):
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_bytes(f'{firmware} {name}'.encode())
        dist = self.root/'dist'
        release.build(v, dist, mips, diskos=self.root/'diskos', payloads=payloads)
        catalog = self.release_catalog(dist, v)
        offered = self.root/'release-catalog.json'
        offered.write_text(json.dumps(catalog))
        built = release.installer(v, dist, [self.local], False, catalog_path=offered, committed=False)
        self.assertEqual(sorted(built['packages']), ['Disc Player-p1.zip', f'disc-boot-{v}-mips.tar.gz', f'disc-health-{v}.zip',
                                                     f'disc-menu-{v}.zip', f'disc-network-{v}.zip', 'disc-server-9.zip',
                                                     f'disc-usb-payloads-{v}.tar.gz'])
        unpacked = self.root/'unpacked'
        with tarfile.open(dist/f'disc-installer-{v}.tar.gz') as tar:
            names = tar.getnames()
            tar.extractall(unpacked, filter='data')
        top = unpacked/f'disc-installer-{v}'
        self.assertEqual(json.loads((top/'catalog/packages.json').read_text()), catalog)
        self.assertEqual((top/'firmware/active-version').read_text(), '2.57\n', 'the archive installs its release\'s firmware')
        self.assertFalse([n for n in names if '/tests/' in n or '/docs/dev/' in n or n.endswith(('/AGENTS.md', '/scripts/test.sh'))])
        self.assertIn(f'disc-installer-{v}/docs/install.md', names, 'the users\' guide, as the README links it')
        self.assertIn(f'disc-installer-{v}/device/usbboot/staging.c', names, 'the payloads are checked by their sources')
        # Its own release is installer.json: the boot programs the image takes are this release's.
        found = subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, "scripts"); import release; '
                                'print(release.boot_release("2.57")["version"])'], cwd=top, capture_output=True, text=True)
        self.assertEqual(found.stdout.strip(), v, found.stderr)
        home = self.root/'home'
        env = {k: v for k, v in os.environ.items() if k not in ('XDG_DATA_HOME', 'DISC_EMULATOR')}
        env['HOME'] = str(home)
        result = subprocess.run([sys.executable, 'install.py', '--dry-run', '--yes', '--plain', '--offline', '--image', str(self.image)],
                                cwd=top, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout[-3000:] + result.stderr)
        data = home/'Library/Application Support/SNOWSKY DISC' if sys.platform == 'darwin' else home/'.local/share/snowsky-disc'
        report = next((data/'runs').glob('install-*/report.json'))
        self.assertEqual(json.loads(report.read_text())['status'], 'prepared')
        card = report.parent/'card'
        self.assertEqual(json.loads((card/'.disc/boot/install/menu/package.json').read_text())['version'], v)
        self.assertTrue((card/'.disc/boot/install/controller/package.json').is_file() and (card/'Apps/Disc Player/app.json').is_file())
        self.assertEqual(json.loads((card/'.disc/boot/install/service/disc-health/package.json').read_text())['bootApi'], 2)
        self.assertEqual(json.loads((card/'.disc/boot/install/service/disc-network/package.json').read_text())['memory'], 32)
        self.assertFalse((top/'work').exists(), 'nothing of the run in the archive')

    def test_the_archive_downloads_what_it_was_not_given(self):
        """The tag v2.57.5 (2026-10-09): the release workflow builds the archive with no local server, so it is
        downloaded by its catalog digest; there was no folder to download into. The download here comes from a
        stand-in for GitHub, the whole path otherwise as in the workflow."""
        import io
        import release
        from unittest import mock
        mips = self.root/'mips'
        mips.mkdir()
        for name in ('disc-boot', 'disc-usb-console', 'disc-menu', 'disc-health', 'disc-network'):
            (mips/name).write_bytes(b'\x7fELF' + name.encode() * 100)
        (mips/'build-id').write_text('b43034ba1e27\n')

        def payloads(firmware, diskos, output):
            for name, source in release.payload_members(output, release.firmware_chips(firmware)):
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_bytes(f'{firmware} {name}'.encode())
        dist = self.root/'dist'
        release.build('2.57.9', dist, mips, diskos=self.root/'diskos', payloads=payloads)
        catalog = self.release_catalog(dist)
        server_url = 'https://github.com/eudj1n/snowsky-disc-server/releases/download/v9/disc-server-9.zip'
        for entry in catalog['entries']:
            if entry['name'] == 'disc-server':
                entry['source']['url'] = server_url
        offered = self.root/'release-catalog.json'
        offered.write_text(json.dumps(catalog))
        published = {server_url: (self.local/'disc-server.zip').read_bytes()}
        fetched = []

        def urlopen(url, timeout=None, context=None):
            fetched.append(url)
            return io.BytesIO(published[url])
        with mock.patch('catalog.urllib.request.urlopen', side_effect=urlopen):
            built = release.installer('2.57.9', dist, [self.app_zip], True, catalog_path=offered, committed=False)
        self.assertEqual(fetched, [server_url])
        self.assertIn('disc-server-9.zip', built['packages'])
        self.assertEqual(built['packages']['disc-server-9.zip']['sha256'], digest(self.local/'disc-server.zip'))

    def test_the_image_is_built_here_without_docker(self):
        """Plan, stage 6: the guest and the player ran the image built on the computer (2026-10-08), so the
        build in the emulator's Docker image went: without squashfs-tools and openssl the check says what to
        install, and Docker is asked about only for the guest."""
        import argparse
        import io
        from unittest import mock
        from installer import flow, tui
        args = argparse.Namespace(dry_run=True, yes=True, plain=True, ota=None, image=None, emulator=None, card=None,
                                  package=None, app=None, packages_from=[], download=False, work=str(self.root/'run'),
                                  catalog=str(self.catalog), simulate=None, simulate_small=False, fault=None, restore=False,
                                  guest=False, diskos=None, libusb=None, boot_build=False)
        calls = []
        installer = flow.Installer(args, tui.Screen(look='plain', stream=io.StringIO()),
                                   runner=lambda command, **kw: calls.append(command))
        with mock.patch.object(flow.Installer, 'host_builder', return_value=None):
            with self.assertRaises(flow.Stop) as stopped:
                installer.check()
        self.assertIn('squashfs-tools 4.6 or later and openssl', str(stopped.exception))
        self.assertNotIn('Docker', str(stopped.exception))
        with mock.patch.object(flow.Installer, 'host_builder', return_value='4.7.5'):
            installer.check()
        self.assertEqual(calls, [], 'no Docker asked about without a guest')
        self.assertEqual(installer.report['steps'][-1]['squashfs'], '4.7.5')

    def test_libusb_is_found_where_its_packages_put_it_or_named(self):
        """Plan, stage 6: no --libusb to give; a missing libusb is said with the command that installs it."""
        import argparse
        from unittest import mock
        from installer import flow
        # Homebrew's lib holds a link to the Cellar's file: the file itself is named, the review pins only regular files.
        library = self.root/'Cellar/libusb/1.0.30/lib/libusb-1.0.0.dylib'
        library.parent.mkdir(parents=True)
        library.write_bytes(b'lib')
        (self.root/'lib').mkdir()
        (self.root/'lib/libusb-1.0.0.dylib').symlink_to('../Cellar/libusb/1.0.30/lib/libusb-1.0.0.dylib')
        installer = flow.Installer.__new__(flow.Installer)
        installer.args = argparse.Namespace(libusb=None)
        with mock.patch.object(flow, 'LIBUSB_PLACES', (str(self.root/'nowhere.dylib'), str(self.root/'lib/libusb-*.dylib'))):
            self.assertEqual(installer.libusb(), str(library.resolve()))
            self.assertFalse(Path(installer.libusb()).is_symlink())
        with mock.patch.object(flow, 'LIBUSB_PLACES', (str(self.root/'nowhere.dylib'),)):
            self.assertIsNone(installer.libusb())
        installer.args = argparse.Namespace(libusb='/given/libusb.dylib')
        self.assertEqual(installer.libusb(), '/given/libusb.dylib')
        installer.args = argparse.Namespace(libusb=str(self.root/'lib/libusb-1.0.0.dylib'))
        self.assertEqual(installer.libusb(), str(library.resolve()), 'a link given is followed too')
        self.assertIn('brew install libusb', flow.LIBUSB_HINT)
        self.assertIn('apt install libusb-1.0-0', flow.LIBUSB_HINT)

    def test_the_charging_screen_is_named_where_the_cable_stays_connected(self):
        """FiiO's 2.73 shows its charging screen at a start with the cable connected after its own power-off,
        and goes there instead of off when switched off with the cable connected (2026-12-22)."""
        from installer import flow
        restarted, unplugged = flow.Installer.leaving('the new system', True), flow.Installer.leaving('stock', False)
        self.assertIn('charging screen', restarted)
        self.assertIn('power key there for about two seconds', restarted)
        self.assertNotIn('charging screen', unplugged)
        self.assertTrue(flow.Installer.ENTER.startswith('With the cable unplugged, power the player off'))
        self.assertIn('charging screen', flow.Installer.ENTER)
        self.assertIn('charging screen', flow.Installer.LOOK)

    def test_the_first_boot_says_how_usb_boot_is_left_and_done_once_the_start_was_checked(self):
        """2026-10-08 (owner): leaving USB Boot restarts the player into the new system by itself, so a
        start with Play comes after it; once the first start's check was fetched, the run says it is done
        rather than repeating the first boot's instructions."""
        import argparse
        import io
        from installer import flow, tui
        args = argparse.Namespace(dry_run=False, yes=True, plain=True, ota=None, image=str(self.image), emulator=None, card=None,
                                  package=None, app=None, packages_from=[str(self.local)], download=False, work=str(self.root/'run'),
                                  catalog=str(self.catalog), simulate=None, simulate_small=False, fault=None, restore=False, guest=False,
                                  diskos=None, libusb=None)
        for proven, expected, absent in ((False, ('restarts into the new system by itself',), 'Done:'),
                                         (True, ('Done: the image is written', 'switch the player off, then on holding Play'),
                                          'Disconnect the cable')):
            screen = io.StringIO()
            installer = flow.Installer(args, tui.Screen(look='plain', stream=screen))
            installer.proven_start = proven
            installer.first_boot()
            text = ' '.join(screen.getvalue().split())
            with self.subTest(proven=proven):
                for words in expected:
                    self.assertIn(words, text)
                self.assertNotIn(absent, text)
                self.assertEqual(installer.report['steps'][-1],
                                 dict(step='first boot', **({'proven': True, 'packages': 'not attempted'} if proven else {})))

    def flow_installer(self):
        """An installer without a player, its screen captured: (installer, screen)."""
        import argparse
        import io
        from installer import flow, tui
        args = argparse.Namespace(dry_run=False, yes=True, plain=True, ota=None, image=str(self.image), emulator=None, card=None,
                                  package=None, app=None, packages_from=[str(self.local)], download=False, work=str(self.root/'run'),
                                  catalog=str(self.catalog), simulate=None, simulate_small=False, fault=None, restore=False, guest=False,
                                  diskos=None, libusb=None)
        screen = io.StringIO()
        return flow.Installer(args, tui.Screen(look='plain', stream=screen)), screen

    class Link:
        """A USB console that answers as the player's: the boot program's answers, the card's result, the
        line that removes the marker and restarts."""
        port = '/dev/cu.usbmodem-test'

        def __init__(self, refuse=(), lose_at=None):
            self.commands, self.closed, self.refuse, self.lose_at = [], False, refuse, lose_at

        def run(self, command, timeout=30):
            self.commands.append(command)
            if self.lose_at is not None and len(self.commands) >= self.lose_at:
                raise OSError('the port went away')
            if command.startswith('/opt/disc-boot/disc-boot install '):
                name = command.split()[-1]
                if name in self.refuse:
                    return 'the menu\'s installation\n{"ok":false,"note":"refused: the package does not fit"}', 1
                return '{"ok":true,"note":"installed"}', 0
            if command.startswith('cat '):
                return '{"schema":1,"roles":{"controller":{"installed":true,"note":"installed"}}}', 0
            return '', 0

        def write(self, text):
            self.commands.append(text)

        def close(self):
            self.closed = True

    def test_the_packages_are_installed_over_the_console_after_the_proven_start(self):
        """Owner, 2026-10-19: what the user chose on this computer needs no Play at power-on. After the first
        start's check the installer asks the new system to install each staged folder (the menu's command, in
        the recovery's order), removes the console's marker from the card and restarts the player."""
        import types
        installer, screen = self.flow_installer()
        link = self.Link()
        installer.open_console, installer.port_gone = lambda wait: link, lambda port, seconds: True
        installer.staged_folders = ['controller', 'menu', 'service/disc-health', 'ui/diskos']
        reviewed = types.SimpleNamespace(work=self.root/'run/usb')
        outcome = installer.install_over_console(reviewed, 'The player')
        self.assertEqual(link.commands[:4], [f'/opt/disc-boot/disc-boot install {f}' for f in installer.staged_folders])
        self.assertTrue(link.commands[4].startswith('cat /tmp/sdcard/.disc/boot/result.json'))
        self.assertEqual(link.commands[5], '\x15sync; rm -f /tmp/sdcard/.disc/dev/usb-console; reboot\n', 'one line: the console '
                         'revokes its session once the marker is gone')
        self.assertTrue(link.closed)
        self.assertEqual((outcome['outcome'], outcome['marker'], outcome['restart']), ('installed', 'removed', 'player-restarted'))
        self.assertEqual([i['folder'] for i in outcome['installed'] if i['ok']], installer.staged_folders)
        self.assertEqual(json.loads((self.root/'run/usb/packages/answers.json').read_text())['outcome'], 'installed')
        self.assertIn('"controller"', (self.root/'run/usb/packages/result.json').read_text())
        step = installer.report['steps'][-1]
        self.assertEqual((step['step'], step['outcome'], step['marker']), ('packages', 'installed', 'removed'))
        installer.proven_start = True
        installer.first_boot()
        text = ' '.join(screen.getvalue().split())
        self.assertIn('installed from the card over the cable: controller, menu, service/disc-health, ui/diskos.', text)
        self.assertIn('marker was removed from the card. The player is restarting with them.', text)
        self.assertNotIn('holding Play', text)
        self.assertEqual(installer.report['steps'][-1], dict(step='first boot', proven=True, packages='installed'))

    def test_a_package_the_player_refuses_is_named_and_the_rest_go_in(self):
        import types
        installer, screen = self.flow_installer()
        link = self.Link(refuse=('ui/diskos',))
        installer.open_console, installer.port_gone = lambda wait: link, lambda port, seconds: False
        installer.staged_folders = ['controller', 'ui/diskos']
        outcome = installer.install_over_console(types.SimpleNamespace(work=self.root/'run/usb'), 'The player')
        self.assertEqual((outcome['outcome'], outcome['marker'], outcome['restart']), ('partly installed', 'removed', 'restart-not-observed'))
        self.assertEqual(outcome['installed'][1], dict(folder='ui/diskos', ok=False, note='refused: the package does not fit'))
        installer.proven_start = True
        installer.first_boot()
        text = ' '.join(screen.getvalue().split())
        self.assertIn('over the cable: controller.', text)
        self.assertIn('Not installed: ui/diskos (refused: the package does not fit). The boot menu offers', text)
        self.assertIn('Switch the player off and on: it starts with them.', text)

    def test_without_the_console_or_with_it_lost_the_first_boot_keeps_play(self):
        """The write stands: when the console does not answer, or goes away midway, the run says so and
        the packages are installed as before, by the menu or a start with Play."""
        import types
        for link, outcome, why in ((None, 'no console', 'the USB console did not answer'),
                                   (self.Link(lose_at=2), 'console lost', 'the USB console was lost: the port went away')):
            with self.subTest(outcome):
                installer, screen = self.flow_installer()
                installer.open_console, installer.port_gone = lambda wait, link=link: link, lambda port, seconds: True
                installer.staged_folders = ['controller', 'menu']
                shutil.rmtree(self.root/'run/usb', ignore_errors=True)
                result = installer.install_over_console(types.SimpleNamespace(work=self.root/'run/usb'), 'The player')
                self.assertEqual((result['outcome'], result['marker'], result['restart']), (outcome, 'kept', 'not attempted'))
                if link:
                    self.assertTrue(link.closed)
                    self.assertEqual([i['folder'] for i in result['installed']], ['controller'])
                installer.proven_start = True
                installer.first_boot()
                text = ' '.join(screen.getvalue().split())
                self.assertIn(f'were not installed over the cable ({why})', text)
                self.assertIn('then on holding Play', text)
                self.assertEqual(installer.report['steps'][-1], dict(step='first boot', proven=True, packages=outcome))

    def test_the_staged_folders_are_asked_for_in_the_recovery_order(self):
        """What the installer asks the player to install is what it staged, controller first, as the recovery
        installs them, and as `disc-boot install` names a folder."""
        from installer import flow
        places = [('ui', 'diskos'), ('service', 'disc-network'), ('menu',), ('service', 'disc-health'), ('controller',)]
        self.assertEqual(flow.staged_folders(places), ['controller', 'menu', 'service/disc-network', 'service/disc-health', 'ui/diskos'])
        self.assertEqual(flow.staged_folders([]), [])
        self.assertEqual(flow.staged_folders(cards.places([self.root/'src/disc-server', self.root/'src/disc-menu'])), ['controller', 'menu'],
                         'the server of boot API 1 is the controller')

    def test_what_an_earlier_run_staged_and_this_one_did_not_choose_leaves_the_card(self):
        """2026-10-07: a server staged by a run that stopped at its review was installed by the next
        run's Play, which had chosen only the menu."""
        card = self.root/'card'
        card.mkdir()
        result, _ = self.install('--card', str(card), '--yes')
        self.assertEqual(result.returncode, 0, result.stdout)
        old_ui = card/'.disc/boot/install/ui/old-ui'
        old_ui.mkdir(parents=True)
        (old_ui/'package.json').write_text('{}')
        # A server as the installers up to 2.57.6 staged it: install/service/ holding a package.json.
        old_server = card/'.disc/boot/install/service'
        (old_server/'bin').mkdir(parents=True)
        (old_server/'package.json').write_text('{}')
        result, report = self.install('--card', str(card), '--yes', '--package', 'disc-menu')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue((card/'.disc/boot/install/menu/package.json').exists())
        self.assertFalse((card/'.disc/boot/install/controller').exists(), 'the earlier run\'s server is gone')
        self.assertFalse(old_server.exists() or old_ui.exists())
        step = next(s for s in report['steps'] if s['step'] == 'card')
        self.assertEqual(sorted(step['cleared']), ['.disc/boot/install/controller', '.disc/boot/install/service',
                                                   '.disc/boot/install/ui/old-ui'])
        self.assertIn('no longer staged', result.stdout)

    def test_packages_are_chosen_by_role(self):
        data = json.loads(self.catalog.read_text())
        other = dict(data['entries'][0], name='other-server', default=False)
        data['entries'].append(other)
        self.catalog.write_text(json.dumps(data))
        result, report = self.install('--dry-run', '--yes')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('Server   one at most', result.stdout)
        self.assertIn('Boot menu   one at most', result.stdout)
        self.assertEqual([p['name'] for p in report['steps'][2]['packages']], ['disc-menu', 'disc-server'], 'the menu, the UIs, the server')
        self.assertLess(result.stdout.index('Boot menu'), result.stdout.index('Server'))
        result, report = self.install('--dry-run', '--yes', '--package', 'disc-server', '--package', 'other-server')
        self.assertEqual(result.returncode, 1)
        self.assertIn('one server at most: disc-server, other-server', report['status'])
        result, report = self.install('--dry-run', '--yes', '--package', 'nothing-like-it')
        self.assertIn('not in the catalog: nothing-like-it', report['status'])

    def simulate(self, *args):
        """A simulated player on 64 blocks of the reviewed chip: the image fills 16 logical blocks from block 8."""
        images = self.root/'images'
        images.mkdir(exist_ok=True)
        image = images/'disc-boot-v257-review-only.bin'
        image.write_bytes(bytes(range(256)) * (16 * 131072 // 256))
        (images/'stock-v257-restore-review-only.bin').write_bytes(b'\x5a' * (16 * 131072))
        result = subprocess.run([sys.executable, str(ROOT/'install.py'), '--plain', '--yes', '--dry-run', '--image', str(image),
                                 '--catalog', str(self.catalog), '--from', str(self.local), '--work', str(self.root/'run'),
                                 '--simulate', '--simulate-small', *args], capture_output=True, text=True, timeout=120)
        return result, json.loads((self.root/'run/report.json').read_text())

    def test_a_simulated_player_is_backed_up_written_and_read_back(self):
        result, report = self.simulate('--fault', 'bad-blocks=9,12')
        self.assertEqual(result.returncode, 0, result.stdout)
        player = report['steps'][4]
        self.assertEqual((player['written'], player['badBlocks']), (True, [9, 12]))
        self.assertEqual(player['backup']['bytes'], 64 * 131072, 'the whole NAND')
        self.assertEqual(player['readbackSha256'], digest(self.root/'images/disc-boot-v257-review-only.bin'))
        nand = (self.root/'run/simulated-player/nand.bin').read_bytes()
        self.assertEqual(nand[8 * 131072:9 * 131072], bytes(range(256)) * 512, 'logical block 0 in block 8')
        self.assertEqual(nand[9 * 131072:10 * 131072], bytes(131072), 'bad block 9 skipped')

    def test_a_simulated_player_stops_on_each_fault(self):
        cases = {
            ('no-device',): 'no player in USB Boot was found',
            ('write-stops=3',): 'the write stopped at logical block 3: the outcome is uncertain, nothing is retried',
            ('readback-flip=70000',): 'the readback differs from the image at byte 70000',
            ('bad-blocks=8,9,10,11,12',): 'more bad blocks than the reserve',
        }
        for faults, message in cases.items():
            with self.subTest(faults):
                shutil.rmtree(self.root/'run', ignore_errors=True)
                result, report = self.simulate(*[a for f in faults for a in ('--fault', f)])
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, report['status'])

    def test_stock_goes_back_the_same_way(self):
        result, report = self.simulate('--restore')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(report['status'], 'restored')
        self.assertEqual(report['steps'][-1]['readbackSha256'], digest(self.root/'images/stock-v257-restore-review-only.bin'))

    def update(self, folder, chunks=None):
        folder.mkdir(parents=True, exist_ok=True)
        for k in range(load_profile()['rootfs_chunks'] if chunks is None else chunks):
            (folder/f'rootfs.squashfs.{k:04d}.{k:064x}.enc').touch()
        return folder

    def test_the_update_is_found_from_any_of_its_folders(self):
        sys.path.insert(0, str(ROOT/'scripts'))
        from installer import flow
        profile = load_profile()
        top = self.root/'SNOWSKY DISC update'
        ota = self.update(top/'main_os'/f'ota_v{profile["main_os_version"]}')
        escaped = str(top).replace(' ', '\\ ')
        for given in (top, top/'main_os', ota, f"'{top}' ", escaped):
            with self.subTest(given):
                self.assertEqual(flow.find_update(given, profile), ota)
        with self.assertRaisesRegex(ValueError, 'is not FiiO'):
            flow.find_update(self.root, profile)
        (ota/f'rootfs.squashfs.0001.{1:064x}.enc').unlink()
        with self.assertRaisesRegex(ValueError, 'numbered from 0000'):
            flow.find_update(top, profile)

    def guest(self, statuses, result=None):
        """install.py --guest with scripts/guest.py replaced by a stand-in: what it was asked, in order."""
        emulator, ota = self.root/'emulator-ref', self.root/'ota'
        (emulator/'emulator').mkdir(parents=True, exist_ok=True)
        self.update(ota)
        shutil.rmtree(self.root/'run', ignore_errors=True)
        calls, card = [], {}
        statuses = list(statuses)

        def runner(command, **kwargs):
            if command[:2] == ['docker', 'info']:
                return subprocess.CompletedProcess(command, 0, '', '')
            args = command[command.index('--state') + 2:]
            state = Path(command[command.index('--state') + 1])
            calls.append(' '.join(args[:3]) if args[0] == 'power' else args[0])
            out = ''
            if args[0] == 'up':
                state.parent.mkdir(parents=True, exist_ok=True)
                state.write_text('{}')
            elif args[0] == 'put':
                tree = Path(args[2])
                card.update({str(f.relative_to(tree)): f.read_bytes() for f in tree.rglob('*') if f.is_file()})
            elif args[0] == 'status':
                out = json.dumps(statuses.pop(0) if len(statuses) > 1 else statuses[0])
            elif args[0] == 'read':
                out = json.dumps(result or dict(schema=1, roles=dict(controller=dict(installed=True, note='installed 9'),
                                                                     menu=dict(installed=True, note='installed 9'))))
            elif args[0] == 'down':
                state.unlink()
            return subprocess.CompletedProcess(command, 0, out, '')

        sys.path.insert(0, str(ROOT/'scripts'))
        import argparse
        import io
        from unittest import mock
        from installer import flow, tui
        args = argparse.Namespace(dry_run=False, yes=True, plain=True, ota=str(ota), image=str(self.image), emulator=str(emulator), card=None,
                                  package=None, app=None, packages_from=[str(self.local)], download=False, work=str(self.root/'run'),
                                  catalog=str(self.catalog), simulate=None, simulate_small=False, fault=None, restore=False, guest=True,
                                  diskos=None, libusb=None)
        installer = flow.Installer(args, tui.Screen(look='plain', stream=io.StringIO()), runner=runner)
        with mock.patch('installer.flow.shutil.which', return_value='/usr/bin/docker'), mock.patch('installer.guest.time.sleep'):
            code = installer.run()
        return code, installer.report, calls, card

    def test_the_guest_takes_the_card_and_is_followed_to_the_end(self):
        code, report, calls, card = self.guest([
            dict(controller=dict(state='starting'), menu=dict(state='asking')),
            dict(controller=dict(state='ready'), menu=dict(state='answered'), choice=dict(ui='stock', by='menu')),
            dict(controller=dict(state='confirmed'), menu=dict(state='answered'), choice=dict(ui='stock', by='menu'))])
        self.assertEqual(code, 0, report['status'])
        self.assertEqual(calls, ['up', 'power off', 'put', 'power on --hold', 'status', 'status', 'status', 'power off', 'read', 'down'])
        self.assertIn('.disc/boot/install/controller/package.json', card)
        self.assertIn('.disc/boot/install/menu/package.json', card)
        self.assertEqual(card['.disc/dev/usb-console'], cards.MARKER_TEXT.encode())
        self.assertIn('Apps/Disc Player/index.html', card)
        boot = report['steps'][-1]
        self.assertEqual((boot['step'], boot['status']['controller']['state']), ('first boot', 'confirmed'))
        self.assertTrue(boot['result']['roles']['menu']['installed'])
        self.assertEqual(report['steps'][1]['ota'], str(self.root/'ota'), 'the update as given')

    def test_a_guest_that_does_not_get_there_stops_the_run_and_goes(self):
        code, report, calls, card = self.guest([dict(controller=dict(state='rolled-back'), menu=dict(state='answered'))])
        self.assertEqual(code, 1)
        self.assertIn('did not finish: controller rolled-back', report['status'])
        self.assertEqual(calls[-1], 'down', 'the guest is removed in every case')
        code, report, calls, card = self.guest([dict(controller=dict(state='confirmed'), menu=dict(state='answered'))],
                                               result=dict(schema=1, roles=dict(controller=dict(installed=False, note='refused: checksum'))))
        self.assertIn('controller: refused: checksum', report['status'])

    def test_the_guest_is_not_a_way_back_to_stock(self):
        result = subprocess.run([sys.executable, str(ROOT/'install.py'), '--guest', '--restore'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('a guest starts fresh from each image', result.stderr)
        result = subprocess.run([sys.executable, str(ROOT/'install.py'), '--guest', '--simulate'], capture_output=True, text=True)
        self.assertIn('not allowed with argument', result.stderr)

    def test_the_first_write_on_a_chip_is_the_users_typed_acceptance(self):
        """A chip of FiiO's kernel table whose profile was read from that kernel, no player of which has run this
        write yet (2026-12-10): the write goes on only after FIRST is typed (owner, 2026-12-10); a checked chip or a
        developer's --accept-chip asks nothing."""
        import builtins
        import types
        from unittest import mock
        from installer import flow, usbboot
        self.assertTrue(usbboot.chip_exercised('2.57', 'xt26g02c') and usbboot.chip_exercised('2.57', 'hyf2gq4u'))
        self.assertFalse(usbboot.chip_exercised('2.57', 'gd5f2gq5ue'))
        def player(chip, accept=False):
            return types.SimpleNamespace(version='2.57', chip=chip, chip_name=usbboot.chip_family(chip), accept_chip=accept)
        def installer():
            i, screen = self.flow_installer()
            i.interactive, i.report = True, {}
            return i, screen
        for chip, accept in (('xt26g02c', False), ('gd5f2gq5ue', True)):
            reviewed, (i, _) = player(chip, accept), installer()
            with mock.patch.object(builtins, 'input', side_effect=AssertionError('asked')):
                i.first_on_chip(reviewed, 'The player')
            self.assertNotIn('firstOnChip', i.report)
        reviewed, (i, screen) = player('gd5f2gq5ue'), installer()
        with mock.patch.object(builtins, 'input', return_value='FIRST'):
            i.first_on_chip(reviewed, 'The player')
        self.assertTrue(reviewed.accept_chip)
        self.assertEqual(i.report['firstOnChip'], 'gd5f2gq5ue')
        self.assertIn('GigaDevice GD5F2GQ5UE', screen.getvalue())
        reviewed, (i, _) = player('gd5f2gq5ue'), installer()
        with mock.patch.object(builtins, 'input', return_value='WRITE'), self.assertRaises(flow.Stop):
            i.first_on_chip(reviewed, 'The player')
        self.assertFalse(reviewed.accept_chip)
        # A FiiO version no player has run the write on (V2.73 until the owner's first write, 2026-12-19): the same
        # typed acceptance, for any chip.
        self.assertTrue(usbboot.firmware_exercised('2.57') and usbboot.firmware_exercised('2.73'))
        with mock.patch.object(usbboot, 'firmware_exercised', return_value=False):
            reviewed, (i, screen) = player('xt26g02c'), installer()
            reviewed.version = '2.73'
            with mock.patch.object(builtins, 'input', return_value='FIRST'):
                i.first_on_chip(reviewed, 'The player')
            self.assertTrue(reviewed.accept_chip)
            self.assertEqual((i.report['firstOnFirmware'], i.report['firstOnChip']), ('2.73', 'xt26g02c'))
            self.assertIn('No player on FiiO 2.73', screen.getvalue())
            reviewed, (i, _) = player('xt26g02c'), installer()
            reviewed.version = '2.73'
            with mock.patch.object(builtins, 'input', return_value='WRITE'), self.assertRaises(flow.Stop):
                i.first_on_chip(reviewed, 'The player')
            self.assertFalse(reviewed.accept_chip)

    def test_what_the_card_step_refuses(self):
        for path in ('/', str(Path.home())):
            with self.subTest(path), self.assertRaises(cards.CardError):
                cards.card_ok(path)
        entry = dict(name='Disc Player', version='p1')
        apps = self.root/'Apps'
        cases = {
            'not one folder named': self.app(self.root/'two.zip', 'Disc Player', 'p1', {'Other/x.txt': 'x'}),
            'not a safe file': self.app(self.root/'unsafe.zip', 'Disc Player', 'p1', {'Disc Player/../escape': 'x'}),
            'the catalog names': self.app(self.root/'version.zip', 'Disc Player', 'p2'),
        }
        for message, archive in cases.items():
            with self.subTest(message), self.assertRaisesRegex(cards.CardError, message):
                cards.unpack_app(archive, entry, apps)
        self.assertFalse((apps/'Disc Player').exists())
        self.assertEqual(json.loads((cards.unpack_app(self.app_zip, entry, apps)/'app.json').read_text())['version'], 'p1')


if __name__ == '__main__':
    unittest.main()
