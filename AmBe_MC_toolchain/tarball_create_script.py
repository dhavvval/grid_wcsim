import os, sys, time

# Script to create the ToolAnalysis tar-ball for AmBe MC toolchain grid
# submission AND stage it, with the worker scripts, to pnfs scratch.
# Run this once, and again after any change to EB_BC_TA or the worker scripts.
# usage: python3 tarball_create_script.py

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from config import EXP_BASE, PNFS_SCRATCH

INPUT_PATH = PNFS_SCRATCH + '/WCSim_grid/AmBe_MC_toolchain'
STAGE_ALSO = ['run_container_job.sh', 'grid_job.sh', 'config_AmBe.py']

tarball_name = 'AmBeToolAnalysis_grid.tar.gz'
folder_name = 'EB_BC_TA'          # adjust to your ToolAnalysis directory name

# EB_BC_TA links against libWCSimRoot.so but does NOT contain it -- its
# ToolDAQ/WCSimLib/ is empty and on the login node the library is only found
# because /exp/.../WCSim/WCSim is prepended to LD_LIBRARY_PATH by hand.
# Grid workers have no /exp mount, so the library has to travel in the tarball
# or BackTracker silently loses DirectParentID and the ancestry comes back
# ~92% untraced. Ship the .so together with its dictionary artefacts.
WCSIM_LIB_DIR = EXP_BASE + '/WCSim/WCSim'
WCSIM_LIB_FILES = ['libWCSimRoot.so', 'WCSimRootDict_rdict.pcm', 'libWCSimRoot.rootmap']

print('\nTar-ing ToolAnalysis for grid submission')
print('  tar-ball name: ' + tarball_name)
print('  folder path:   ' + EXP_BASE + '/')
print('  folder name:   ' + folder_name)
print('  + WCSim lib:   ' + WCSIM_LIB_DIR)

for f in WCSIM_LIB_FILES:
    path = os.path.join(WCSIM_LIB_DIR, f)
    if not os.path.isfile(path):
        sys.exit('\nERROR: missing ' + path + '\n'
                 'Build libWCSimRoot.so in the toolanalysis container first '
                 '(see the WCSim+ToolAnalysis build-order notes -- it must be '
                 'built twice, once per container).')

print('\n')
time.sleep(3)

# Pack the TA install, then append the WCSim libraries under
# <folder_name>/WCSimLib/ so the worker can point LD_LIBRARY_PATH at a path
# that exists inside the unpacked tree.
staging = 'WCSimLib_staging'
os.system('rm -rf ' + staging)
os.makedirs(os.path.join(staging, folder_name, 'WCSimLib'))
for f in WCSIM_LIB_FILES:
    os.system('cp ' + os.path.join(WCSIM_LIB_DIR, f) + ' '
              + os.path.join(staging, folder_name, 'WCSimLib') + '/')

# Exclude .git (554 MB) and the ntuples sitting loose at the top of the TA
# directory -- neither is needed on a worker, and both get shipped to every
# single job. Nested .root assets (Classification pdfs, LAPPDSim) are kept:
# the exclude pattern only matches the top level.
excludes = " --exclude='" + folder_name + "/.git' --exclude='" + folder_name + "/*.root'"

tar_command = ('tar -czf ' + tarball_name + excludes
               + ' -C ' + EXP_BASE + ' ' + folder_name
               + ' -C ' + os.path.abspath(staging) + ' ' + folder_name + '/WCSimLib')

print('Full command: ' + tar_command + '\n')
os.system(tar_command)
os.system('rm -rf ' + staging)

print('\ndone -- ' + tarball_name)
os.system('ls -lh ' + tarball_name)

# ---- stage to pnfs scratch -------------------------------------------------
# Grid workers cannot reach /exp, so everything the job needs has to be on pnfs
# first. dCache forbids overwriting, hence the rm before each cp.
print('\nStaging to ' + INPUT_PATH)
os.system('mkdir -p ' + INPUT_PATH)

for f in [tarball_name] + STAGE_ALSO:
    src = f if f == tarball_name else os.path.join(HERE, f)
    dest = os.path.join(INPUT_PATH, os.path.basename(f))
    os.system('rm -f ' + dest)
    rc = os.system('cp ' + src + ' ' + dest)
    print('  %-32s %s' % (os.path.basename(f), 'ok' if rc == 0 else 'FAILED'))

print('\nStaged. Next: python3 main.py --labels port1_z0QE_1.50 --max-jobs 1\n')
