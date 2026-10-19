import json
import tempfile
import unittest
from pathlib import Path

from valve_detector.initial_pose import JOINT_NAMES, load_initial_target


class TestInitialPose(unittest.TestCase):
    def test_reads_exact_seven_joint_record(self):
        values = [0.03, -1.65, 0.01, 2.13, 0.0, 0.02, 1.22]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'initial.json'
            path.write_text(json.dumps({'robot': 'Nero', 'note': '初始位置',
                                        'joint_names': list(JOINT_NAMES),
                                        'joint_rad': values}), encoding='utf-8')
            self.assertEqual(list(load_initial_target(path).values()), values)

    def test_rejects_incomplete_or_nonfinite_record(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'initial.json'
            path.write_text(json.dumps({'robot': 'Nero', 'note': '初始位置',
                                        'joint_names': list(JOINT_NAMES),
                                        'joint_rad': [0.0] * 6 + [float('nan')]}),
                            encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '无效'):
                load_initial_target(path)


if __name__ == '__main__':
    unittest.main()
