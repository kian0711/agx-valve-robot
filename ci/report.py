"""Require complete test results and merge per-package coverage under /tmp."""
import json
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET
import coverage

work = Path(sys.argv[1]).resolve()
mode = sys.argv[2]
if not work.is_relative_to('/tmp') or mode not in ('production', 'debug'):
    raise SystemExit('invalid report destination or mode')
out = work / 'reports' / mode
out.mkdir(parents=True, exist_ok=True)
baseline = {'valve_detector': 467, 'hm_motor_control': 56, 'agx_arm_ctrl': 135}
packages = list(baseline)
summary = {}
for package in packages:
    xml = work / ('results-' + mode) / package / 'pytest.xml'
    cases = list(ET.parse(xml).getroot().iter('testcase'))
    failed = [c for c in cases if c.find('failure') is not None or c.find('error') is not None]
    skipped = [c for c in cases if c.find('skipped') is not None]
    summary[package] = dict(total=len(cases), failed=len(failed), skipped=len(skipped),
                            passed=len(cases) - len(failed) - len(skipped))
    shutil.copy2(xml, out / (package + '-pytest.xml'))
    shutil.copy2(work / 'build' / package / '.coverage', out / ('.coverage.' + package))
cov = coverage.Coverage(data_file=str(out / '.coverage'), branch=True,
                        config_file=str(Path(__file__).parent / 'coverage.ini'))
cov.combine(data_paths=[str(out / ('.coverage.' + p)) for p in packages], keep=True)
cov.save()
cov.xml_report(outfile=str(out / 'coverage.xml'))
cov.html_report(directory=str(out / 'html'))
cov.json_report(outfile=str(out / 'coverage.json'))
summary['startup_mode'] = mode
summary['test_count'] = sum(summary[p]['total'] for p in packages)
summary['coverage_percent'] = json.loads((out / 'coverage.json').read_text())['totals']['percent_covered']
isolation = out / 'isolation.jsonl'
summary['isolation_rejections'] = len(isolation.read_text().splitlines()) if isolation.exists() else 0
(out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
print(json.dumps(summary, indent=2))
if (summary['test_count'] < 658
        or any(summary[p]['failed'] or summary[p]['total'] < baseline[p] for p in packages)
        or summary['isolation_rejections']):
    raise SystemExit('offline gate failed')
