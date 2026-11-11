"""Read-only release inventory. Never imports robot code or contacts hardware."""
import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
import xml.etree.ElementTree as ET

SKIP = {'.git', '__pycache__', 'build', 'log', 'Log', 'node_modules', '.venv'}
SUFFIXES = {'.py', '.html', '.js', '.css', '.yaml', '.xml', '.xacro'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root):
    files = {}
    for path in sorted(root.rglob('*')):
        rel = path.relative_to(root)
        if any(part in SKIP for part in rel.parts):
            continue
        if path.is_file() and path.suffix in SUFFIXES:
            # A hash inventory includes no configuration values or source contents.
            files[rel.as_posix()] = digest(path)
    return files


def compare(source, runtime):
    left, right = inventory(source), inventory(runtime)
    return {
        'different': sorted(k for k in left.keys() & right.keys() if left[k] != right[k]),
        'source_only': sorted(left.keys() - right.keys()),
        'runtime_only': sorted(right.keys() - left.keys()),
        'identical_count': sum(left[k] == right[k] for k in left.keys() & right.keys()),
        'source_sha256': left,
        'runtime_sha256': right,
    }


def git(root, *args):
    result = subprocess.run(
        ['git', '-c', 'safe.directory=' + str(root.resolve()), '-C', str(root), *args],
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30,
    )
    if result.returncode:
        return None  # Do not copy arbitrary Git diagnostics into distributable reports.
    return result.stdout.strip()


def audit(root, pairs=(), assets=()):
    blockers = []
    head = git(root, 'rev-parse', 'HEAD')
    status = git(root, 'status', '--porcelain', '--untracked-files=normal')
    if head is None or status is None:
        blockers.append('git_unreadable')
    elif status:
        blockers.append('working_tree_dirty')
    packages = []
    for manifest in sorted((root / 'src').rglob('package.xml')):
        if any(part in SKIP for part in manifest.relative_to(root).parts):
            continue
        try:
            xml = ET.parse(manifest).getroot()
            packages.append({'name': xml.findtext('name'), 'version': xml.findtext('version'),
                             'manifest': manifest.relative_to(root).as_posix()})
        except ET.ParseError:
            blockers.append('invalid_package_xml:' + manifest.relative_to(root).as_posix())
    if not packages:
        blockers.append('no_ros_packages')
    comparisons = []
    for source, runtime in pairs:
        item = {'source': str(source), 'runtime': str(runtime)}
        if not source.is_dir() or not runtime.is_dir():
            item['status'] = 'unavailable'
            blockers.append('comparison_path_missing')
        else:
            item.update(compare(source, runtime))
            item['status'] = 'different' if any(item[k] for k in (
                'different', 'source_only', 'runtime_only')) else 'equal'
            if not item['source_sha256'] or not item['runtime_sha256']:
                item['status'] = 'empty'
            if item['status'] != 'equal':
                blockers.append('source_runtime_not_reconciled')
        comparisons.append(item)
    if not pairs:
        blockers.append('runtime_not_compared')
    external = []
    for path in assets:
        item = {'path': str(path), 'exists': path.is_file()}
        if item['exists']:
            item['sha256'] = digest(path)
        else:
            blockers.append('external_asset_missing')
        external.append(item)
    # Inventory equality is never equivalent to release or physical acceptance.
    blockers.extend(['deployment_closure_review_required', 'software_acceptance_required',
                     'physical_acceptance_required'])
    return {'schema_version': 1, 'created_at': datetime.now(timezone.utc).isoformat(),
            'root': str(root), 'commit': head, 'branch': git(root, 'branch', '--show-current'),
            'dirty': None if status is None else bool(status), 'packages': packages,
            'comparisons': comparisons, 'external_assets': external,
            'release_ready': False, 'blockers': sorted(set(blockers))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--compare', nargs=2, action='append', default=[],
                        metavar=('SOURCE_MODULE_DIR', 'INSTALLED_MODULE_DIR'))
    parser.add_argument('--asset', type=Path, action='append', default=[])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not args.root.is_dir():
        parser.error('--root must be an existing checkout')
    try:
        report = audit(args.root.resolve(), [(Path(a), Path(b)) for a, b in args.compare], args.asset)
    except (OSError, subprocess.TimeoutExpired) as exc:
        parser.exit(2, 'Inventory failed: ' + type(exc).__name__ + '\n')
    # Refuse to overwrite a previous report or an existing project file.
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print('Inventory written; release remains unverified. Blockers:', len(report['blockers']))


if __name__ == '__main__':
    main()
