import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).parents[1] / 'scripts' / 'review_frames.py'


class ReviewFramesTest(unittest.TestCase):
    def test_display_rotation_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'testsrc2=size=160x90:rate=5:duration=0.4',
                            '-c:v', 'libx264', str(source)], check=True)
            for angle, expected_size in [(90, (90, 160)), (180, (160, 90)),
                                         (270, (90, 160)), (-90, (90, 160)),
                                         (45, None), (90.5, None)]:
                with self.subTest(angle=angle):
                    video = root / f'rotation-{angle}.mp4'
                    remux = ['ffmpeg', '-v', 'error', '-y']
                    result = subprocess.run([*remux, '-display_rotation', str(angle),
                                             '-i', str(source), '-c', 'copy', str(video)],
                                            capture_output=True, text=True)
                    if result.returncode:
                        # Older FFmpeg writes the display matrix from the rotate tag.
                        subprocess.run([*remux, '-i', str(source), '-c', 'copy',
                                        '-metadata:s:v:0', f'rotate={angle}', str(video)], check=True)
                    probe = subprocess.check_output([
                        'ffprobe', '-v', 'error', '-select_streams', 'v:0',
                        '-show_entries', 'stream_side_data=side_data_type,rotation',
                        '-of', 'json', str(video)], text=True)
                    matrix = next(item for item in json.loads(probe)['streams'][0]['side_data_list']
                                  if item['side_data_type'] == 'Display Matrix')
                    self.assertAlmostEqual(matrix['rotation'] % 360, angle % 360, delta=1)

                    out = root / f'review-{angle}'
                    command = ['python3', str(SCRIPT), str(video), '--output', str(out)]
                    if expected_size != (160, 90):
                        requested = '160x90' if expected_size else '90x160'
                        rejected = subprocess.run([*command, '--size', requested],
                                                  capture_output=True, text=True)
                        self.assertNotEqual(rejected.returncode, 0)
                        self.assertFalse(out.exists())
                        message = ('expected 160x90, observed 90x160' if expected_size
                                   else 'unsupported display rotation')
                        self.assertIn(message, rejected.stderr)

                    flags = ['--size', f'{expected_size[0]}x{expected_size[1]}'] if expected_size else []
                    result = subprocess.run([*command, *flags], capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    data = json.loads((out / 'manifest.json').read_text())
                    self.assertEqual((data['stream']['width'], data['stream']['height']), (160, 90))
                    self.assertEqual((data['display_width'], data['display_height']),
                                     expected_size or (None, None))
                    self.assertEqual(data['extracted_frame_count'], 2)
                    self.assertFalse(data['visual_review_complete'])

    def test_export_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / 'export with audio.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'testsrc2=size=160x90:rate=30000/1001:duration=0.2',
                            '-f', 'lavfi', '-i', 'sine=frequency=440:duration=0.2',
                            '-c:v', 'libx264', '-c:a', 'aac', str(video)], check=True)
            out = root / 'review with spaces'
            command = ['python3', str(SCRIPT), str(video), '--output', str(out)]
            for flag, value, message in [
                ('--size', '320x180', 'expected 320x180, observed 160x90'),
                ('--fps', '30', 'expected 30, observed 30000/1001'),
                ('--audio', 'absent', 'expected absent, observed present'),
                ('--size', '0x90', 'positive WIDTHxHEIGHT'),
                ('--fps', '30/0', 'positive rational or integer'),
                ('--fps', '29.97', 'positive rational or integer'),
                ('--audio', 'yes', 'invalid choice'),
            ]:
                with self.subTest(flag=flag, value=value):
                    result = subprocess.run([*command, flag, value], capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(out.exists())
                    self.assertIn(message, result.stderr)

            result = subprocess.run([*command, '--size', '160x90', '--fps', '60000/2002',
                                     '--audio', 'present'], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads((out / 'manifest.json').read_text())
            self.assertEqual(data['stream']['width'], 160)
            self.assertEqual(data['stream']['height'], 90)
            self.assertEqual(data['stream']['avg_frame_rate'], '30000/1001')
            self.assertTrue(data['audio_present'])

    def test_all_frames_including_last_partial_sheet(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / 'source with spaces.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'testsrc2=size=160x90:rate=6:duration=1.2', '-frames:v', '7',
                            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(video)], check=True)
            out = root / 'frames'
            missing = subprocess.run(['python3', str(SCRIPT), str(video), '--output', str(out),
                                      '--audio', 'present'], capture_output=True, text=True)
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn('expected present, observed absent', missing.stderr)
            self.assertFalse(out.exists())
            p = subprocess.run(['python3', str(SCRIPT), str(video), '--output', str(out),
                                '--audio', 'absent', '--columns', '2', '--rows', '2', '--width', '120'],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            data = json.loads((out / 'manifest.json').read_text())
            self.assertEqual(data['source_frame_count'], 7)
            self.assertEqual(data['extracted_frame_count'], 7)
            self.assertEqual(len(data['sheets']), 2)
            self.assertEqual(data['sheets'][1]['first_frame'], 4)
            self.assertEqual(data['sheets'][1]['last_frame'], 6)
            self.assertEqual([f['frame'] for f in data['frames']], list(range(7)))
            self.assertAlmostEqual(data['frames'][6]['time_seconds'], 1.0, places=3)
            for page in data['sheets']:
                self.assertTrue((out / page['file']).is_file())
            self.assertFalse(data['visual_review_complete'])
            self.assertFalse(data['audio_present'])
            marker = out / 'keep.txt'
            marker.write_text('preserve')
            again = subprocess.run(['python3', str(SCRIPT), str(video), '--output', str(out)],
                                   capture_output=True, text=True)
            self.assertNotEqual(again.returncode, 0)
            self.assertEqual(marker.read_text(), 'preserve')

    def test_missing_input_creates_no_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / 'frames'
            p = subprocess.run(['python3', str(SCRIPT), str(root/'missing.mp4'), '--output', str(out)],
                               capture_output=True, text=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertFalse(out.exists())

    def test_invalid_grid_creates_no_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / 'video.mp4'
            video.write_bytes(b'not a video')
            out = root / 'frames'
            p = subprocess.run(['python3', str(SCRIPT), str(video), '--output', str(out), '--columns', '0'],
                               capture_output=True, text=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertFalse(out.exists())


if __name__ == '__main__':
    unittest.main()
