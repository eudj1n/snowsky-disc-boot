"""The catalogs (scripts/catalog.py): this repository's packages, a server's apps, and how an entry
becomes a checked package folder from a local file or from someone else's release."""
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import zipfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'scripts'))
spec = importlib.util.spec_from_file_location('catalog_tool', ROOT/'scripts/catalog.py')
catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog)
package = catalog.package
from firmware_profile import load_profile  # noqa: E402
PROFILE = load_profile()['version']


def digest(data):
    return hashlib.sha256(data).hexdigest()


def newest_firmware():
    """The firmware of the newest recorded boot release."""
    import release
    number = lambda v: tuple(int(p) for p in v.split('.'))  # noqa: E731
    return release.firmware_of(max((p.stem for p in (ROOT/'releases').glob('*.json')), key=number))


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def write(self, data, name='catalog.json'):
        path = self.root/name
        path.write_text(json.dumps(data))
        return path

    def test_this_repositorys_catalog_is_valid(self):
        data = catalog.load()
        entries = {e['name']: e for e in data['entries']}
        self.assertEqual(sorted(entries), ['disc-health', 'disc-menu', 'disc-network', 'disc-server', 'diskos', 'diskos-disco'])
        self.assertEqual({n: e['role'] for n, e in entries.items()},
                         {'disc-health': 'service', 'disc-menu': 'menu', 'disc-network': 'service', 'disc-server': 'controller',
                          'diskos': 'ui', 'diskos-disco': 'ui'})
        self.assertEqual({n: e['bootApi'] for n, e in entries.items() if n in ('disc-health', 'disc-network')}, {'disc-health': 2, 'disc-network': 2})
        # The server names the controller's role of boot API 2 from 2.57.8 (owner, 2026-10-11); before, API 1's service
        # role, which boot API 2 takes as the controller too.
        self.assertEqual((entries['disc-server']['bootApi'], package.taken(entries['disc-server'])), (2, 'controller'))
        self.assertEqual(sorted(n for n, e in entries.items() if e['default']), ['disc-health', 'disc-menu', 'disc-network', 'disc-server'])
        # diskOS and its fork Disco! are built from their own published releases on the user's computer,
        # never from here; neither is offered selected (FiiO's own interface leads).
        self.assertEqual({n: e['source']['recipe'] for n, e in entries.items() if 'recipe' in e['source']},
                         {'diskos': 'diskos-release', 'diskos-disco': 'diskos-release'})
        self.assertEqual({n: e['title'] for n, e in entries.items() if 'title' in e}, {'diskos': 'diskOS', 'diskos-disco': 'diskOS Disco!'})
        # The catalog is the newest release's (an installer's archive carries it): our packages are for its
        # firmware, which may come before the repository's default (2.73.1 while that was 2.57, 2026-12-19);
        # diskOS and Disco! stay on 2.57, the firmware they were accepted on, and an installer for 2.73 skips them.
        self.assertEqual({n: e['profiles'] for n, e in entries.items()},
                         dict({n: [newest_firmware()] for n in ('disc-health', 'disc-menu', 'disc-network', 'disc-server')},
                              diskos=['2.57'], **{'diskos-disco': ['2.57']}))
        # Every package is public: each names its project's page.
        self.assertEqual({n: e['homepage'] for n, e in entries.items()}, {
            'disc-health': 'https://github.com/eudj1n/snowsky-disc-boot',
            'disc-network': 'https://github.com/eudj1n/snowsky-disc-boot',
            'disc-menu': 'https://github.com/eudj1n/snowsky-disc-boot',
            'disc-server': 'https://github.com/eudj1n/snowsky-disc-server',
            'diskos': 'https://github.com/b0hemia/diskos',
            'diskos-disco': 'https://github.com/zmd22/diskos-disco'})

    def test_this_repositorys_packages_are_releases(self):
        """Debug builds stay local; our own packages are release files, named by the release's
        address and the digests its record keeps (scripts/release.py)."""
        import release
        for entry in catalog.load()['entries']:
            with self.subTest(entry['name']):
                self.assertNotIn('debug', entry['version'])
                if 'recipe' in entry['source']:
                    continue
                self.assertEqual(release.firmware_of(entry['version']), newest_firmware())
                name = f'{entry["name"]}-{entry["version"]}.zip'
                if entry['name'] == 'disc-server':
                    # The server's release is recorded in snowsky-disc-server (releases/<version>.json),
                    # which this repository's checks never read: its address and digest are the catalog's.
                    self.assertEqual(entry['source']['url'], 'https://github.com/eudj1n/snowsky-disc-server/releases/'
                                                             f'download/v{entry["version"]}/{name}')
                    continue
                self.assertEqual(entry['source']['url'], release.url(entry['version'], name))
                record = ROOT/'releases'/f'{entry["version"]}.json'
                if not record.is_file():
                    # The release in preparation (plan, stage 6): the installer's archive carries the catalog, so
                    # the catalog offers this release's menu before its record; release.py check, on the tag,
                    # compares that digest with the recorded file. Only a release newer than every record.
                    number = lambda v: tuple(int(p) for p in v.split('.'))  # noqa: E731
                    recorded = [number(p.stem) for p in (ROOT/'releases').glob('*.json')]
                    self.assertGreater(number(entry['version']), max(recorded), 'a release is recorded before the catalog names it')
                    continue
                files = json.loads(record.read_text())['files']
                self.assertEqual((entry['source']['sha256'], entry['source']['size']), (files[name]['sha256'], files[name]['bytes']))

    def test_entries_are_checked(self):
        good = catalog.load()
        cases = {
            'name must match': lambda e: e.update(name='Disc Server'),
            'role must be': lambda e: e.update(role='daemon'),
            'sha256 must be': lambda e: e['source'].update(sha256='A' * 64),
            'url must be an https': lambda e: e['source'].update(url='http://example.com/x.zip'),
            'size must be': lambda e: e['source'].update(size=0),
            'verified must give': lambda e: e.update(verified={'date': '2026-10-03'}),
            'default must be': lambda e: e.update(default='yes'),
            'title must be': lambda e: e.update(title='x' * 33),
            'homepage must be': lambda e: e.update(homepage='http://github.com/eudj1n/snowsky-disc-boot'),
        }
        for message, damage in cases.items():
            with self.subTest(message):
                data = copy.deepcopy(good)
                damage(data['entries'][0])
                with self.assertRaisesRegex(catalog.CatalogError, message):
                    catalog.load(self.write(data))
        data = copy.deepcopy(good)
        data['entries'].append(copy.deepcopy(data['entries'][0]))
        with self.assertRaisesRegex(catalog.CatalogError, 'listed twice'):
            catalog.load(self.write(data))
        with self.assertRaisesRegex(catalog.CatalogError, 'a catalog of packages, not apps'):
            catalog.load(catalog.CATALOG, kind='apps')

    def test_a_servers_apps_catalog_has_the_same_form(self):
        page = b'a release zip of the page'
        apps = dict(schema=1, kind='apps', entries=[dict(
            name='Disc Player', version='2026.10.02-05a1422', api=1, license='MIT', default=True,
            source=dict(url=None, sha256=digest(page), size=len(page)),
            verified=dict(date='2026-10-03', acceptance='two_packages.py'))])
        self.assertEqual(catalog.load(self.write(apps), kind='apps')['entries'][0]['name'], 'Disc Player')
        del apps['entries'][0]['api']
        with self.assertRaisesRegex(catalog.CatalogError, 'api must name'):
            catalog.load(self.write(apps))

    def test_an_entry_is_taken_from_a_local_file_with_its_digest(self):
        folder = self.root/'pkg'
        (folder/'bin').mkdir(parents=True)
        (folder/'bin/run').write_text('#!/bin/sh\nexit 0\n')
        (folder/'bin/run').chmod(0o755)
        package.describe(folder, 'disc-server', '7', 'controller', 'bin/run', profiles=[PROFILE])
        local = self.root/'local'
        local.mkdir()
        package.zip_package(folder, local/'server.zip')
        data = (local/'server.zip').read_bytes()
        entry = dict(name='disc-server', role='controller', bootApi=2, version='7', source=dict(url=None, sha256=digest(data), size=len(data)))
        (local/'other.zip').write_bytes(b'x' * len(data))
        fetched = catalog.fetch(entry, self.root/'out', [local])
        self.assertEqual(json.loads((fetched/'package.json').read_text())['version'], '7')
        entry['source']['sha256'] = '0' * 64
        with self.assertRaisesRegex(catalog.CatalogError, 'not published yet'):
            catalog.fetch(entry, self.root/'out2', [local], allow_download=True)
        entry['version'] = '8'
        entry['source']['sha256'] = digest(data)
        with self.assertRaisesRegex(catalog.CatalogError, 'the catalog names disc-server 8'):
            catalog.fetch(entry, self.root/'out3', [local])
        entry.update(version='7', role='service')
        with self.assertRaisesRegex(catalog.CatalogError, 'the package takes the role controller, the catalog names service'):
            catalog.fetch(entry, self.root/'out4', [local])
        # The server of boot API 1 (role service, bootApi 1), as the catalog names it up to 2.57.5.
        package.describe(folder, 'disc-server', '7', 'service', 'bin/run', profiles=[PROFILE], boot_api=1)
        package.zip_package(folder, local/'old-server.zip')
        data = (local/'old-server.zip').read_bytes()
        entry.update(bootApi=1, source=dict(url=None, sha256=digest(data), size=len(data)))
        self.assertEqual(json.loads((catalog.fetch(entry, self.root/'out5', [local])/'package.json').read_text())['bootApi'], 1)

    def test_a_published_archive_is_downloaded_checked_and_kept(self):
        folder = self.root/'src'
        (folder/'bin').mkdir(parents=True)
        (folder/'bin/run').write_text('#!/bin/sh\n')
        (folder/'bin/run').chmod(0o755)
        package.describe(folder, 'disc-server', '7', 'controller', 'bin/run', profiles=['2.57'])
        published = self.root/'published'
        published.mkdir()
        package.zip_package(folder, published/'server.zip')
        data = (published/'server.zip').read_bytes()
        source = dict(url=(published/'server.zip').as_uri(), sha256=digest(data), size=len(data))
        entry = dict(name='disc-server', role='controller', bootApi=2, version='7', source=source)
        seen = []
        with self.assertRaisesRegex(catalog.NotLocal, 'downloads not allowed'):
            catalog.fetch(entry, self.root/'out0', [])
        fetched = catalog.fetch(entry, self.root/'out', [], allow_download=True, progress=lambda n, f: seen.append(f),
                                downloads=self.root/'downloads')
        self.assertEqual(json.loads((fetched/'package.json').read_text())['version'], '7')
        self.assertEqual(seen[-1], 1.0)
        self.assertEqual(catalog.find_local(source, [self.root/'downloads']), self.root/'downloads/server.zip', 'kept for the next run')
        with self.assertRaisesRegex(catalog.NotLocal, 'the download from .* failed'):
            catalog.obtain(dict(source, url=(published/'gone.zip').as_uri()), [], self.root, True)
        with self.assertRaisesRegex(catalog.CatalogError, 'does not match its catalog entry'):
            catalog.obtain(dict(source, sha256='0' * 64), [], self.root, True)

    def release(self, member, data):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode='w:gz') as tar:
            info = tarfile.TarInfo(member)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        path = self.root/'release.tar.gz'
        path.write_bytes(buffer.getvalue())
        return path

    def test_diskos_is_assembled_from_its_release(self):
        binary = b'\x7fELF a stand-in for diskOS\'s UI'
        release = self.release('diskos-installer/payload/mq_ui', binary)
        archive = dict(url='https://example.com/diskos.tar.gz', sha256=digest(release.read_bytes()), size=release.stat().st_size)
        entry = dict(name='diskos', role='ui', version='1.2.0', title='diskOS', homepage='https://github.com/b0hemia/diskos', profiles=[PROFILE],
                     source=dict(recipe='diskos-release', archives=[archive], member='diskos-installer/payload/mq_ui',
                                 memberSha256=digest(binary)))
        folder = catalog.fetch(entry, self.root/'diskos', [release])
        manifest = json.loads((folder/'package.json').read_text())
        self.assertEqual((manifest['entry'], manifest['player'], manifest['title'], manifest['homepage']),
                         ('mq_ui', 'diskos/mq_ui', 'diskOS', 'https://github.com/b0hemia/diskos'))
        self.assertEqual((folder/'diskos/mq_ui').read_bytes(), binary)
        self.assertIn('/tmp/.diskos_boot_select', (folder/'mq_ui').read_text())
        package.check(folder, 'ui', PROFILE)
        entry['source']['memberSha256'] = '0' * 64
        with self.assertRaisesRegex(catalog.CatalogError, 'does not match its catalog entry'):
            catalog.fetch(entry, self.root/'diskos2', [release])

    def test_disco_is_assembled_from_its_zip_release(self):
        # Disco!'s release carries its UI as a zip's member at the root; the same recipe reads a zip by its name.
        binary = b'\x7fELF a stand-in for Disco!\'s UI'
        path = self.root/'diskos-disco-2.6.1-complete.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('mq_ui', binary)
            archive.writestr('docs/', b'')
        archive = dict(url='https://example.com/diskos-disco-2.6.1-complete.zip', sha256=digest(path.read_bytes()), size=path.stat().st_size)
        entry = dict(name='diskos-disco', role='ui', version='2.6.1', title='diskOS Disco!', homepage='https://github.com/zmd22/diskos-disco',
                     profiles=[PROFILE], source=dict(recipe='diskos-release', archives=[archive], member='mq_ui', memberSha256=digest(binary)))
        folder = catalog.fetch(entry, self.root/'disco', [path])
        manifest = json.loads((folder/'package.json').read_text())
        self.assertEqual((manifest['name'], manifest['version'], manifest['entry'], manifest['player'], manifest['title']),
                         ('diskos-disco', '2.6.1', 'mq_ui', 'diskos/mq_ui', 'diskOS Disco!'))
        self.assertEqual((folder/'diskos/mq_ui').read_bytes(), binary)
        package.check(folder, 'ui', PROFILE)
        for member, message in (('docs/', 'not a regular file'), ('payload/mq_ui', 'is not in the release')):
            entry['source']['member'] = member
            with self.assertRaisesRegex(catalog.CatalogError, message):
                catalog.fetch(entry, self.root/f'disco-{len(member)}', [path])


if __name__ == '__main__':
    unittest.main()
