# The Mac app. build-macos.sh runs this.
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent
WORK = ROOT / 'build' / 'mac'
BREW = Path(subprocess.check_output(['brew', '--prefix'], text=True).strip())
ARCH = platform.machine()
VERSION = re.search(r'APP_VERSION = "(.+)"', (ROOT / 'tavuro' / '__init__.py').read_text('utf-8'))[1]

# Dolby Vision plays in the mpv program's own window, which draws through Vulkan. This file tells Vulkan where its
# driver is: next to it, instead of in Homebrew's folder.
driver = json.loads((BREW / 'opt/molten-vk/etc/vulkan/icd.d/MoltenVK_icd.json').read_text('utf-8'))
driver['ICD']['library_path'] = './libMoltenVK.dylib'
(WORK / 'MoltenVK_icd.json').write_text(json.dumps(driver, indent=4), 'utf-8')

a = Analysis(
    [str(ROOT / 'main.py')],
    pathex=[str(ROOT)],
    binaries=[(str(BREW / 'lib/libmpv.dylib'), '.'), (str(BREW / 'bin/mpv'), '.'),
              (str(BREW / 'opt/molten-vk/lib/libMoltenVK.dylib'), '.')],
    datas=[(str(ROOT / 'tavuro/translations'), 'tavuro/translations'), (str(ROOT / 'assets/tavuro.ico'), 'assets'),
           (str(WORK / 'MoltenVK_icd.json'), '.'), *collect_data_files('tzdata')],
    excludes=['tkinter', 'setuptools', '_distutils_hack', 'packaging'],  # PyInstaller needs the last three, the app doesn't
)

code = WORK / 'files.json'
code.write_text(json.dumps([[name, str(source)] for name, source, kind in [*a.binaries, *a.pure, *a.scripts]
                            if kind != 'SYMLINK' and source and source != '-'], indent=1))
listing = WORK / 'binaries.json'
listing.write_text(json.dumps([[name, str(source)] for name, source, kind in a.binaries if kind != 'SYMLINK'], indent=1))
texts = WORK / 'texts'
subprocess.run([sys.executable, str(ROOT / 'tools/licenses_mac.py'), str(code), str(texts)], check=True)
a.datas += [(str(p.relative_to(texts)), str(p), 'DATA') for p in texts.rglob('*') if p.is_file()]


def needs(path):
    """The oldest macOS that a library runs on."""
    text = subprocess.run(['vtool', '-arch', ARCH, '-show-build', path], capture_output=True, text=True).stdout
    return max((tuple(map(int, v.split('.'))) for v in re.findall(r'minos ([\d.]+)', text)), default=(0,))


oldest = max((needs(source), name) for name, source in json.loads(listing.read_text()))
print('Needs macOS', oldest)

exe = EXE(
    PYZ(a.pure),
    a.scripts,
    exclude_binaries=True,
    name='Tavuro',
    console=False,
    upx=False,
    target_arch=ARCH,
)
BUNDLE(
    COLLECT(exe, a.binaries, a.datas, upx=False, name='Tavuro'),
    name='Tavuro.app',
    icon=str(WORK / 'Tavuro.icns'),
    bundle_identifier='io.github.alanazi8.tavuro',
    version=VERSION,
    info_plist={
        'CFBundleVersion': VERSION,
        'LSMinimumSystemVersion': '.'.join(map(str, oldest[0])),
        'LSApplicationCategoryType': 'public.app-category.video',
        'NSHumanReadableCopyright': 'Free software under the GNU GPL v3 or later',
        'NSLocalNetworkUsageDescription': 'Tavuro needs this only if your provider or playlist is on your own network.',
    },
)
