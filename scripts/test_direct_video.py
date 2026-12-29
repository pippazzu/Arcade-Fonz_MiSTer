#!/usr/bin/env python3
"""Check what MiSTer tells a Direct Video scaler about the picture.

Builds mister/Fonz.sv with the real hps_io and arcade_video in Verilator and
changes "CRT picture" in both directions, at several moments of the picture,
with and without the scandoubler. Needs Verilator and g++; MSYS2's in
C:/msys64/ucrt64 are found by themselves. No ROM is needed.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MISTER = ROOT / 'mister'
OUT = ROOT / 'build' / 'shell'
UCRT = Path('C:/msys64/ucrt64')
# direct video, squeeze first, scandoubler fx, clocks into the picture
CASES = [(1, 0, 0, 3000), (1, 1, 0, 400000), (1, 0, 0, 940000),
         (1, 1, 2, 250000), (1, 0, 2, 3000), (0, 0, 0, 400000)]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    if UCRT.is_dir():
        env['PATH'] = f"{UCRT / 'bin'};C:/msys64/usr/bin;" + env['PATH']
        env['VERILATOR_ROOT'] = (UCRT / 'share/verilator').as_posix()
        env['TMP'] = env['TEMP'] = env['TMPDIR'] = str(OUT)
    root = Path(env.get('VERILATOR_ROOT') or subprocess.check_output(
        ['verilator', '--getenv', 'VERILATOR_ROOT'], text=True, env=env).strip())
    exe = '.exe' if os.name == 'nt' else ''
    verilator = UCRT / 'bin/verilator_bin.exe' if UCRT.is_dir() else 'verilator'
    gxx = UCRT / 'bin/g++.exe' if UCRT.is_dir() else 'g++'

    def run(*cmd, cwd=ROOT):
        r = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode:
            sys.exit(r.stdout[-6000:])

    # Quartus sees R_in, G_in and B_in outside video_mixer's unnamed generate
    # branches; Verilator does not. The copy declares them first, no more.
    mixer = (MISTER / 'sys/video_mixer.sv').read_text(encoding='utf-8')
    mixer, n = re.subn(r'\t\twire \[(?:7|DWIDTH):0\] ([RGB]_in)\s*=', r'\t\tassign \1 =', mixer)
    mixer, m = re.subn(r'generate\n(\tif\(GAMMA && HALF_DEPTH\))',
                       r'wire [DWIDTH_SD:0] R_in,G_in,B_in;\ngenerate\n\1', mixer)
    if (n, m) != (6, 1):
        sys.exit('sys/video_mixer.sv has changed: update this script')
    (OUT / 'video_mixer.sv').write_text(mixer, encoding='utf-8')
    # arcade_video uses sync_fix, which is in sys_top.v
    sync = re.search(r'module sync_fix\n.*?endmodule\n',
                     (MISTER / 'sys/sys_top.v').read_text(encoding='utf-8'), re.S)
    (OUT / 'sync_fix.v').write_text(sync[0], encoding='utf-8')
    (OUT / 'build_id.v').write_text('`define BUILD_DATE "000000"\n')
    for old in OUT.glob('Vvl_shell*'):
        old.unlink()

    qip = (MISTER / 'files.qip').read_text(encoding='utf-8')
    rtl = [os.path.relpath(MISTER / f, ROOT).replace('\\', '/')
           for f in re.findall(r' VERILOG_FILE (\S+)', qip)]
    sys_ = [(MISTER / 'sys' / f).relative_to(ROOT).as_posix() for f in (
        'hps_io.sv', 'arcade_video.v', 'gamma_corr.sv', 'scandoubler.v', 'hq2x.sv', 'video_freezer.sv')]
    here = MISTER.relative_to(ROOT).as_posix()
    run(verilator, '--cc', '-O3', '--x-assign', 'fast', '--x-initial', 'fast', '--no-timing',
        '--output-split', '4000', '-Wno-fatal', '-Wno-lint', '-Wno-TIMESCALEMOD', '-Wno-style',
        '-Wno-PROCASSWIRE', '-Wno-PINMISSING', '-DFONZ_CLK_SYS_HZ=57220000', '-DFONZ_NO_PROM_INIT=1',
        '-Irtl/analog', '-I' + OUT.as_posix(), '-I' + here,
        '--top-module', 'vl_shell', '-Mdir', OUT.as_posix(),
        *rtl, 'sim/shell/vl_shell.sv', f'{here}/Fonz.sv', *sys_, (OUT / 'sync_fix.v').as_posix(),
        (OUT / 'video_mixer.sv').as_posix())
    inc = root / 'include'
    flags = ['-O3', '-w', '-faligned-new', '-I', OUT, '-I', inc, '-I', inc / 'vltstd']
    parts = [*sorted(OUT.glob('Vvl_shell*.cpp')), ROOT / 'sim/shell/vl_shell.cpp',
             inc / 'verilated.cpp', inc / 'verilated_threads.cpp']
    jobs = max(2, (os.cpu_count() or 4) // 2)

    def build(p):
        run(gxx, *flags, '-c', p, '-o', OUT / (p.stem + '.o'), cwd=OUT)
        return OUT / (p.stem + '.o')

    def play(case):
        r = subprocess.run([str(OUT / f'vl_shell{exe}'), *map(str, case)], capture_output=True, text=True)
        print(f"Direct Video {('off', 'on')[case[0]]}, {('native to squeeze', 'squeeze to native')[case[1]]} "
              f'{case[3]} clocks into a picture, scandoubler fx {case[2]}\n' + r.stdout + r.stderr,
              end='', flush=True)
        return r.returncode == 0

    with ThreadPoolExecutor(jobs) as pool:
        objs = list(pool.map(build, parts))
        run(gxx, '-static', *objs, '-o', OUT / f'vl_shell{exe}', cwd=OUT)
        good = all(list(pool.map(play, CASES)))
    print('All checks passed.' if good else 'FAILED')
    return 0 if good else 1


if __name__ == '__main__':
    sys.exit(main())
