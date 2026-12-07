"""Sequential Brother ADF scan to a durable local spool. Standard library only."""
from pathlib import Path
from datetime import datetime
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
import os
import xml.etree.ElementTree as ET

BASE = 'http://192.168.10.198'
ROOT = Path.home() / 'ScannerTests'
MAX_BYTES = 40 * 1024 * 1024
MAX_PAGES = 20
XML = '''<scan:ScanSettings xmlns:scan="http://schemas.hp.com/imaging/escl/2011/05/03" xmlns:pwg="http://www.pwg.org/schemas/2010/12/sm"><pwg:Version>2.0</pwg:Version><scan:Intent>Document</scan:Intent><pwg:ScanRegions><pwg:ScanRegion><pwg:Height>3507</pwg:Height><pwg:Width>2480</pwg:Width><pwg:XOffset>0</pwg:XOffset><pwg:YOffset>0</pwg:YOffset></pwg:ScanRegion></pwg:ScanRegions><pwg:InputSource>Feeder</pwg:InputSource><scan:Duplex>false</scan:Duplex><scan:ColorMode>RGB24</scan:ColorMode><scan:XResolution>300</scan:XResolution><scan:YResolution>300</scan:YResolution><pwg:DocumentFormat>image/jpeg</pwg:DocumentFormat><scan:DocumentFormatExt>image/jpeg</scan:DocumentFormatExt></scan:ScanSettings>'''

def status():
    with urlopen(BASE + '/eSCL/ScannerStatus', timeout=15) as response:
        root = ET.fromstring(response.read(1024 * 1024))
    return [(e.tag.split('}')[-1], e.text.strip()) for e in root.iter() if e.text and e.text.strip()]

def scan():
    ROOT.mkdir(parents=True, exist_ok=True)
    lock = ROOT / '.scan.lock'
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise RuntimeError(f'Scan lock exists: {lock}. Check that no scan is running before removing a stale lock.')
    job = None
    count = 0
    folder = ROOT / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    try:
        with os.fdopen(fd, 'w') as f:
            f.write(str(os.getpid()))
        folder.mkdir()
        print('Starting ADF scan. Do not remove paper while scanning.', flush=True)
        with urlopen(Request(BASE + '/eSCL/ScanJobs', data=XML.encode(), headers={'Content-Type':'text/xml'}, method='POST'), timeout=30) as response:
            location = response.headers.get('Location')
        if not location:
            raise RuntimeError('Scanner did not return a job location.')
        candidate = urljoin(BASE + '/eSCL/ScanJobs/', location)
        parsed = urlsplit(candidate)
        if parsed.scheme != 'http' or parsed.netloc != urlsplit(BASE).netloc or not parsed.path.startswith('/eSCL/ScanJobs/') or parsed.query or parsed.fragment:
            raise RuntimeError('Unexpected scanner job location.')
        job = candidate.rstrip('/')
        for n in range(1, MAX_PAGES + 1):
            target = folder / f'invoice_{n:03d}.jpg'
            partial = target.with_suffix('.part')
            try:
                response = urlopen(job + '/NextDocument', timeout=120)
            except HTTPError as exc:
                if exc.code == 404 and count:
                    print('No further image returned. Verify the saved sheet count.', flush=True)
                    print('Verify the saved count against the sheets inserted.', flush=True)
                    break
                raise
            try:
                with response, partial.open('wb') as f:
                    total = 0
                    first = response.read(3)
                    if first != b'\xff\xd8\xff':
                        raise RuntimeError('Scanner did not return a JPEG.')
                    f.write(first)
                    total = len(first)
                    tail = first[-2:]
                    while True:
                        chunk = response.read(65536)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > MAX_BYTES:
                            raise RuntimeError('Image exceeds 40 MiB safety limit.')
                        f.write(chunk)
                        tail = (tail + chunk)[-2:]
                    if tail != b'\xff\xd9':
                        raise RuntimeError('Incomplete JPEG received.')
                    f.flush()
                    os.fsync(f.fileno())
                partial.replace(target)
                count += 1
                print(f'SAVED {count}: {target.name} ({total:,} bytes)', flush=True)
            except BaseException:
                print(f'Incomplete file retained: {partial}', flush=True)
                raise
        else:
            print('20-sheet safety limit reached. Check for remaining paper.', flush=True)
    finally:
        if job:
            try:
                with urlopen(Request(job, method='DELETE'), timeout=10):
                    pass
            except HTTPError as exc:
                if exc.code != 404:
                    print(f'Job cleanup warning: {exc}')
            except Exception as exc:
                print(f'Job cleanup warning: {exc}')
        lock.unlink(missing_ok=True)
        print(f'Saved {count} complete images in {folder}', flush=True)

    return folder

if __name__ == '__main__':
    scan()
