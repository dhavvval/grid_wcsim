import os
import sys

# Script to tar-ball WCSim directory for the grid and stage to pnfs scratch
# Run this once before submitting jobs with send.py

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import WCSIM_LOC, PNFS_SCRATCH

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INPUT_PATH = f'{PNFS_SCRATCH}/WCSim_grid/genie_samples/'
LOCAL_TARBALL = os.path.join(BASE_DIR, 'WCSim.tar.gz')

print('\ntar-ing WCSim for grid submission...\n')
os.system('rm -rf ' + LOCAL_TARBALL)
PROV_DIR = os.path.join(BASE_DIR, 'prov_staging')
os.system('rm -rf ' + PROV_DIR + '; mkdir -p ' + PROV_DIR + '/WCSim')
os.system('python3 ' + WCSIM_LOC + '/AmBeNeutronsAnalysis/src/ambe/provenance.py snapshot --tag WCSim.tar.gz --out-file '
          + PROV_DIR + '/WCSim/PROVENANCE.json')
os.system('tar -czvf ' + LOCAL_TARBALL + ' -C ' + WCSIM_LOC + ' WCSim -C ' + PROV_DIR + ' WCSim/PROVENANCE.json')
os.system('rm -rf ' + PROV_DIR)

print('\nStaging to pnfs scratch...\n')
os.system('mkdir -p ' + INPUT_PATH)
os.system('mv ' + LOCAL_TARBALL + ' ' + INPUT_PATH + 'WCSim.tar.gz')
os.system('cp ' + BASE_DIR + '/wcsim_container.sh ' + INPUT_PATH + 'wcsim_container.sh')
os.system('cp ' + BASE_DIR + '/run_job.sh ' + INPUT_PATH + 'run_job.sh')

print('\ndone!\n')
