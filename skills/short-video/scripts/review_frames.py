#!/usr/bin/env python3
"""Extract every decoded video frame and contact sheets; never certify visual review."""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def positive(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError('must be positive')
    return n


def size(value):
    if re.fullmatch(r'[0-9]+x[0-9]+', value):
        width, height = map(int, value.split('x'))
        if width and height:
            return width, height
    raise argparse.ArgumentTypeError('must be a positive WIDTHxHEIGHT')


def frame_rate(value):
    if re.fullmatch(r'[0-9]+(?:/[0-9]+)?', value):
        try:
            rate = Fraction(value)
        except ZeroDivisionError:
            pass
        else:
            if rate > 0:
                return rate
    raise argparse.ArgumentTypeError('must be a positive rational or integer')


def run(args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def display_size(stream):
    width, height = stream['width'], stream['height']
    for side_data in stream.get('side_data_list', []):
        if side_data.get('side_data_type') != 'Display Matrix':
            continue
        rotation = side_data['rotation'] % 360
        # ffprobe reports whole degrees. Check the matrix for fractional turns
        # that could otherwise look like an exact multiple of 90 degrees.
        first, second, _ = [
            [int(value) for value in row.split(':', 1)[1].split()]
            for row in side_data['displaymatrix'].strip().splitlines()
        ]
        if rotation in (0, 180) and first[1] == second[0] == 0:
            return width, height
        if rotation in (90, 270) and first[0] == second[1] == 0:
            return height, width
        return None, None
    return width, height


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('video', type=Path)
    p.add_argument('--output', required=True, type=Path, help='new output directory')
    p.add_argument('--columns', type=positive, default=6)
    p.add_argument('--rows', type=positive, default=4)
    p.add_argument('--width', type=positive, default=240, help='thumbnail width, even pixels')
    p.add_argument('--size', type=size, metavar='WIDTHxHEIGHT', help='expected playback pixel dimensions')
    p.add_argument('--fps', type=frame_rate, help='expected average frame rate as a rational or integer')
    p.add_argument('--audio', choices=('present', 'absent'), help='expected audio stream presence')
    a = p.parse_args()
    if not a.video.is_file():
        p.error('input video does not exist')
    if a.output.exists():
        p.error('output already exists; select a new directory to preserve earlier evidence')
    if a.width < 80 or a.width % 2:
        p.error('width must be an even number >= 80')
    source = a.video.resolve()
    probe = json.loads(run(['ffprobe', '-v', 'error', '-select_streams', 'V:0',
                           '-count_frames', '-show_streams', '-show_frames', '-show_entries',
                           'stream=width,height,avg_frame_rate,nb_read_frames:'
                           'stream_side_data=side_data_type,rotation,displaymatrix:'
                           'frame=best_effort_timestamp_time',
                           '-of', 'json', str(source)]))
    streams = probe.get('streams', [])
    frames = probe.get('frames', [])
    if not streams or not frames:
        raise ValueError('no decodable video frames')
    stream = streams[0]
    count = int(stream['nb_read_frames'])
    if count != len(frames):
        raise ValueError('probe frame count mismatch')
    width, height = display_size(stream)
    if a.size is not None:
        if width is None:
            p.error('--size cannot verify playback dimensions with an unsupported display rotation')
        if a.size != (width, height):
            p.error(f'--size mismatch: expected {a.size[0]}x{a.size[1]}, observed {width}x{height}')
    if a.fps is not None:
        average_rate = stream.get('avg_frame_rate', 'unavailable')
        try:
            observed_rate = Fraction(average_rate)
        except (ValueError, ZeroDivisionError):
            observed_rate = None
        if a.fps != observed_rate:
            p.error(f'--fps mismatch: expected {a.fps}, observed {average_rate}')
    audio_probe = json.loads(run(['ffprobe', '-v', 'error', '-select_streams', 'a:0',
                                 '-show_entries', 'stream=index', '-of', 'json', str(source)]))
    audio_present = bool(audio_probe.get('streams'))
    audio = 'present' if audio_present else 'absent'
    if a.audio is not None and a.audio != audio:
        p.error(f'--audio mismatch: expected {a.audio}, observed {audio}')
    a.output.mkdir(parents=True, exist_ok=False)
    extracted = a.output / 'frames'
    extracted.mkdir()
    labels = "drawtext=text='f%{n} %{pts\\:hms}':fontsize=14:fontcolor=yellow:box=1:boxcolor=black@0.6:x=3:y=3"
    filters = run(['ffmpeg', '-hide_banner', '-filters'])
    embedded_labels = any(' drawtext ' in line for line in filters.splitlines())
    frame_filter = f'scale={a.width}:-2' + (f',{labels}' if embedded_labels else '')
    run(['ffmpeg', '-v', 'error', '-nostdin', '-i', str(source), '-map', '0:V:0',
         '-an', '-sn', '-dn', '-vf', frame_filter, '-fps_mode', 'passthrough',
         '-start_number', '0', '-q:v', '3', str(extracted/'frame_%08d.jpg')])
    pictures = sorted(extracted.glob('frame_*.jpg'))
    if len(pictures) != count:
        raise ValueError(f'extracted {len(pictures)} frames; expected {count}; incomplete evidence retained')
    run(['ffmpeg', '-v', 'error', '-nostdin', '-framerate', '1', '-start_number', '0',
         '-i', str(extracted/'frame_%08d.jpg'), '-vf',
         f'tile={a.columns}x{a.rows}:padding=2:color=gray', '-fps_mode', 'passthrough',
         '-start_number', '0', '-q:v', '3', str(a.output/'sheet_%04d.jpg')])
    pages = sorted(a.output.glob('sheet_*.jpg'))
    capacity = a.columns*a.rows
    if len(pages) != (count+capacity-1)//capacity:
        raise ValueError('contact sheet count mismatch; incomplete evidence retained')
    digest = hashlib.sha256()
    with source.open('rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''):
            digest.update(chunk)
    data = {
        'source': str(source), 'source_sha256': digest.hexdigest(),
        'source_frame_count': count, 'extracted_frame_count': len(pictures),
        'stream': stream, 'display_width': width, 'display_height': height,
        'audio_present': audio_present, 'columns': a.columns, 'rows': a.rows,
        'embedded_labels': embedded_labels, 'cell_order': 'row-major, zero-based frame indices',
        'visual_review_complete': False,
        'review_note': 'Extraction is complete. Inspect every sheet and record findings separately; enlarge suspect frames.',
        'sheets': [{'file': page.name, 'first_frame': i*capacity,
                    'last_frame': min(count-1,(i+1)*capacity-1)} for i,page in enumerate(pages)],
        'frames': [{'frame': i, 'time_seconds': float(f['best_effort_timestamp_time'])
                    if 'best_effort_timestamp_time' in f else None,
                    'file': str(pic.relative_to(a.output))} for i,(f,pic) in enumerate(zip(frames,pictures))]
    }
    (a.output/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'frames':count,'sheets':len(pages),'manifest':str(a.output/'manifest.json'),
                      'visual_review_complete':False},ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f'error: {exc}',file=sys.stderr)
        if isinstance(exc,subprocess.CalledProcessError) and exc.stderr:
            print(exc.stderr,file=sys.stderr)
        sys.exit(1)
