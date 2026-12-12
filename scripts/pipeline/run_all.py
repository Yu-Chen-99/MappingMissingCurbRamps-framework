"""Run the whole pipeline in order, from data/ to outputs/.

    python scripts/pipeline/run_all.py
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STEPS = ['01_street_skeleton.py', '01b_street_era.py', '02_sidewalk_network.py', '03_crossings.py',
         '04_required_ramps.py', '05_existing_ramps.py', '06_gap_analysis.py']

for s in STEPS:
    t = time.time()
    print(f'\n=== {s}')
    r = subprocess.run([sys.executable, os.path.join(HERE, s)], cwd=HERE)
    if r.returncode != 0:
        sys.exit(f'{s} failed')
    print(f'--- done in {time.time() - t:.0f} s')
print('\nAll steps finished. Outputs are in outputs/.')
