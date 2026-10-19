import unittest

from valve_detector.xyz_window import TopScoreXYZWindow


def xyz(x, frame='camera_color_optical_frame', pixel_x=275):
    return {'x': x, 'y': 0.1, 'z': 0.45, 'pixel_x': pixel_x,
            'pixel_y': 90, 'frame_id': frame}


class TestXYZWindow(unittest.TestCase):
    def test_averages_highest_scoring_twenty_percent(self):
        window = TopScoreXYZWindow()
        for index in range(10):
            window.add(0.5 + 0.04 * index, xyz(index / 100.0), now=1.0 + index / 10.0)
        result, error = window.query(now=2.0)
        self.assertIsNone(error)
        self.assertEqual(result['valid_samples'], 10)
        self.assertEqual(result['selected_samples'], 2)
        self.assertAlmostEqual(result['x'], 0.085)
        self.assertAlmostEqual(result['y'], 0.1)
        self.assertAlmostEqual(result['z'], 0.45)

    def test_rejects_stale_or_insufficient_data(self):
        window = TopScoreXYZWindow()
        for index in range(9):
            window.add(0.8, xyz(0.01), now=1.0 + index / 10.0)
        self.assertEqual(window.query(now=1.9)[1], 'insufficient_valid_xyz_samples')
        window.add(0.9, xyz(0.02), now=2.0)
        self.assertEqual(window.query(now=2.7)[1], 'latest_xyz_is_stale')
        self.assertEqual(window.query(now=5.1)[1], 'no_valid_xyz_in_last_3s')

    def test_invalid_depth_is_not_counted(self):
        window = TopScoreXYZWindow()
        self.assertFalse(window.add(0.9, xyz(float('nan')), now=1.0))
        self.assertFalse(window.add(0.9, {**xyz(0.1), 'z': 0.0}, now=1.0))
        self.assertEqual(window.query(now=1.1)[1], 'no_valid_xyz_in_last_3s')

    def test_rejects_moving_target_and_mixed_frames(self):
        window = TopScoreXYZWindow()
        for index in range(10):
            score = 0.95 if index in (0, 9) else 0.7
            window.add(score,
                       xyz(index / 100.0, pixel_x=200 + 10 * index),
                       now=1.0 + index / 10.0)
        self.assertEqual(window.query(now=2.0)[1], 'target_moved_during_3s_window')
        window.add(0.95, xyz(0.1, frame='another_frame'), now=2.1)
        self.assertEqual(window.query(now=2.2)[1], 'insufficient_valid_xyz_samples')


if __name__ == '__main__':
    unittest.main()
