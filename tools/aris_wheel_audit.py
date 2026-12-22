"""Read-only audit of existing wheel files and a PyInstaller _internal directory.
Python standard library only. Writes new evidence outside the input directories.
Does not install, fetch, execute or modify third-party files.
"""
import argparse
import csv
import hashlib
import json
from collections import defaultdict, Counter
from pathlib import Path, PurePosixPath
import shutil
import zipfile


def digest(stream):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        h.update(block)
    return h.hexdigest().upper()


def file_digest(path):
    with path.open('rb') as f:
        return digest(f)


def evidence_member(path):
    parts = [p.lower() for p in path.parts]
    name = parts[-1]
    return (any(p in {'licenses', 'license', 'notices'} for p in parts[:-1])
            or name.startswith(('license', 'copying', 'notice', 'copyright', 'attribution', 'third_party', 'third-party'))
            or name in {'metadata', 'wheel', 'record', 'direct_url.json'}
            or 'sbom' in name or 'cyclonedx' in name)


def safe_member(name):
    p = PurePosixPath(name)
    if not p.parts or p.is_absolute() or any(x in {'..', '.'} or ':' in x or '\\' in x for x in p.parts):
        raise ValueError(f'Unsafe wheel member: {name!r}')
    return p


def write_csv(path, rows, keys):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wheels', type=Path, required=True)
    parser.add_argument('--dist', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    wheels, dist, out = (p.resolve() for p in (args.wheels, args.dist, args.out))
    if not wheels.is_dir() or not dist.is_dir():
        parser.error('Existing --wheels and --dist directories required')
    if any(out == p or p in out.parents or out in p.parents for p in (wheels, dist)):
        parser.error('--out must be separate from both input directories')
    if out.exists():
        parser.error('--out already exists; choose a new output directory')
    paths = sorted(wheels.glob('*.whl'))
    if not paths:
        parser.error('No .whl files found')
    out.mkdir(parents=True)
    native = defaultdict(list)
    wheel_rows = []
    notice_rows = []
    for wheel in paths:
        wheel_hash = file_digest(wheel)
        wheel_rows.append({'wheel': wheel.name, 'sha256': wheel_hash, 'bytes': wheel.stat().st_size})
        with zipfile.ZipFile(wheel) as z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                p = safe_member(info.filename)
                if p.suffix.lower() in {'.dll', '.pyd', '.exe'}:
                    with z.open(info) as f:
                        h = digest(f)
                    native[p.name.casefold()].append((wheel.name, p.as_posix(), h))
                if evidence_member(p):
                    target = out / 'originals' / wheel.name / Path(*p.parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(info) as src, target.open('xb') as dst:
                        shutil.copyfileobj(src, dst)
                    notice_rows.append({'wheel': wheel.name, 'member': p.as_posix(), 'sha256': file_digest(target)})
    rows = []
    for path in sorted(dist.rglob('*')):
        if not path.is_file() or path.suffix.lower() not in {'.dll', '.pyd', '.exe'}:
            continue
        actual = file_digest(path)
        candidates = native.get(path.name.casefold(), [])
        exact = [c for c in candidates if c[2] == actual]
        status = 'MATCH' if exact else ('DIFFERENT' if candidates else 'NOT_IN_SELECTED_WHEELS')
        selected = exact or candidates
        rows.append({'dist_path': path.relative_to(dist).as_posix(), 'sha256': actual,
                     'status': status, 'wheel_members': ' | '.join(f'{w}:{m}:{h}' for w, m, h in selected)})
    write_csv(out / 'wheels.csv', wheel_rows, ['wheel', 'sha256', 'bytes'])
    write_csv(out / 'notices.csv', notice_rows, ['wheel', 'member', 'sha256'])
    write_csv(out / 'native_comparison.csv', rows, ['dist_path', 'sha256', 'status', 'wheel_members'])
    keywords = ('numpy.libs/', 'opengl32sw', 'vcruntime', 'msvcp', 'd3dcompiler', 'qt6pdf', 'qpdf.dll')
    lines = ['ARIS WHEEL AUDIT — evidence only, not a license verdict', '', 'WHEELS:']
    lines.extend(f"{r['wheel']}  {r['sha256']}" for r in wheel_rows)
    lines.extend(['', 'COUNTS: ' + json.dumps(dict(Counter(r['status'] for r in rows)), sort_keys=True), '', 'SELECTED NATIVE FILES:'])
    lines.extend(f"{r['status']:25} {r['dist_path']}" for r in rows if any(k in r['dist_path'].lower() for k in keywords))
    lines.extend(['', 'NUMPY NOTICES (keyword presence; not a completeness check):'])
    for r in notice_rows:
        if not r['wheel'].lower().startswith('numpy-'):
            continue
        p = PurePosixPath(r['member'])
        if p.name.lower() not in {'license.txt', 'license', 'notice', 'notice.txt', 'metadata'}:
            continue
        target = out / 'originals' / r['wheel'] / Path(*p.parts)
        if target.stat().st_size > 2 * 1024 * 1024:
            continue
        content = target.read_text(encoding='utf-8', errors='replace').casefold()
        terms = [s for s in ('openblas', 'lapack', 'gcc runtime library exception', 'libquadmath', 'numpy developers', 'libgfortran') if s in content]
        lines.append(f"{r['member']}: {', '.join(terms) or '(none of the search terms)'}")
    lines.extend(['', 'MATCH = byte-identical named member in selected wheels; not proof of licensing.',
                  'DIFFERENT = same filename, different bytes; investigate bundler processing or other source.',
                  'NOT_IN_SELECTED_WHEELS = may belong to Python or another package; investigate as needed.',
                  'Compare wheel hashes with trusted published hashes separately.'])
    summary = '\n'.join(lines) + '\n'
    (out / 'summary.txt').write_text(summary, encoding='utf-8')
    print(summary)
    print(f'Reports and originals written to: {out}')


if __name__ == '__main__':
    main()
