import argparse, os, sys, time

# Script to create the ToolAnalysis tar-ball for AmBe MC toolchain grid
# submission AND stage it, with the worker scripts, to pnfs scratch.
# Run this once, and again after any change to EB_BC_TA or the worker scripts.
# usage: python3 tarball_create_script.py              (parametric chain, as before)
#        python3 tarball_create_script.py --ta-dir .../EB_BC_TA_pr/full --ta-name EB_BC_TA_pr_full \
#            --tarball-name AmBeToolAnalysis_wf_grid.tar.gz --wcsim-lib-dir .../wcsimlib_build_430f1d5 \
#            --config-overlay configs/AmBeWF --stage-subdir AmBe_MC_toolchain_wf \
#            --registry configs/provenance_repos_wf.json --exclude-objects [--no-stage]
#        pass 2 (dummy-trigger overlay): as the waveform chain, plus --tarball-name AmBeToolAnalysis_wf_dtho_grid.tar.gz
#            --stage-subdir AmBe_MC_toolchain_wf_dtho --overlay-data .../BeamCluster_6256_dtho.root .../BeamCluster_6254_dtho.root
#        data BeamCluster (autoANNIE): --ta-dir .../EB_BC_TA_pr/full --ta-name EB_BC_TA_pr_full \
#            --tarball-name AmBeBC_prfull_cppnms.tar.gz --wcsim-lib-dir .../wcsimlib_build_430f1d5 --wcsim-lib-subdir lib \
#            --config-overlay .../autoANNIE/configs/BeamClusterAnalysis --registry configs/provenance_repos_wf.json \
#            --exclude-objects --no-stage

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from config import EXP_BASE, PNFS_SCRATCH

STAGE_ALSO = ['run_container_job.sh', 'grid_job.sh', 'config_AmBe.py']
PROVENANCE = EXP_BASE + '/AmBeNeutronsAnalysis/src/ambe/provenance.py'

ap = argparse.ArgumentParser()
ap.add_argument('--ta-dir', default=EXP_BASE + '/EB_BC_TA', help='ToolAnalysis tree to pack')
ap.add_argument('--ta-name', default=None, help='folder name inside the tar (default: basename of --ta-dir)')
ap.add_argument('--tarball-name', default='AmBeToolAnalysis_grid.tar.gz')
# EB_BC_TA links against libWCSimRoot.so but does NOT contain it -- its
# ToolDAQ/WCSimLib/ is empty and on the login node the library is only found
# because /exp/.../WCSim/WCSim is prepended to LD_LIBRARY_PATH by hand.
# Grid workers have no /exp mount, so the library has to travel in the tarball
# or BackTracker silently loses DirectParentID and the ancestry comes back
# ~92% untraced. Ship the .so together with its dictionary artefacts.
ap.add_argument('--wcsim-lib-dir', default=EXP_BASE + '/WCSim/WCSim')
ap.add_argument('--wcsim-lib-subdir', default='WCSimLib',
                help="folder inside <ta-name>/ for the WCSim lib; 'lib' puts it first on Setup.sh's LD_LIBRARY_PATH")
ap.add_argument('--config-overlay', default=None,
                help='config folder packed as <ta-name>/configfiles/<basename>')
ap.add_argument('--overlay-data', nargs='+', default=[],
                help='data files copied into the --config-overlay folder (e.g. the DummyTriggerHitsOverlay files)')
ap.add_argument('--stage-subdir', default='AmBe_MC_toolchain', help='folder under WCSim_grid/ on pnfs scratch')
ap.add_argument('--registry', default=None, help='provenance registry JSON (repos listed in PROVENANCE.json)')
ap.add_argument('--exclude-objects', action='store_true', help='leave *.o out of the tar')
ap.add_argument('--no-stage', action='store_true', help='build the tar only, stage nothing to pnfs')
args = ap.parse_args()

INPUT_PATH = PNFS_SCRATCH + '/WCSim_grid/' + args.stage_subdir
tarball_name = args.tarball_name
ta_dir = os.path.abspath(args.ta_dir)
src_name = os.path.basename(ta_dir)
folder_name = args.ta_name or src_name
WCSIM_LIB_DIR = args.wcsim_lib_dir
WCSIM_LIB_FILES = ['libWCSimRoot.so', 'WCSimRootDict_rdict.pcm', 'libWCSimRoot.rootmap']

print('\nTar-ing ToolAnalysis for grid submission')
print('  tar-ball name: ' + tarball_name)
print('  folder path:   ' + ta_dir)
print('  folder name:   ' + folder_name)
print('  + WCSim lib:   ' + WCSIM_LIB_DIR)
if args.config_overlay:
    print('  + configs:     ' + args.config_overlay)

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
lib_sub = args.wcsim_lib_subdir
os.makedirs(os.path.join(staging, folder_name, lib_sub))
for f in WCSIM_LIB_FILES:
    os.system('cp ' + os.path.join(WCSIM_LIB_DIR, f) + ' '
              + os.path.join(staging, folder_name, lib_sub) + '/')
extra = [folder_name + '/' + lib_sub]
if args.config_overlay:
    ov = os.path.basename(os.path.normpath(args.config_overlay))
    os.makedirs(os.path.join(staging, folder_name, 'configfiles'))
    os.system('cp -r ' + os.path.abspath(args.config_overlay) + ' '
              + os.path.join(staging, folder_name, 'configfiles', ov))
    for f in args.overlay_data:
        if not os.path.isfile(f):
            sys.exit('\nERROR: missing overlay data file ' + f)
        os.system('cp ' + os.path.abspath(f) + ' ' + os.path.join(staging, folder_name, 'configfiles', ov) + '/')
        print('  + data:        ' + f)
    extra.append(folder_name + '/configfiles/' + ov)
elif args.overlay_data:
    sys.exit('\nERROR: --overlay-data needs --config-overlay')
os.system('LD_LIBRARY_PATH=' + WCSIM_LIB_DIR + ' python3 ' + PROVENANCE
          + (' --registry ' + os.path.abspath(args.registry) if args.registry else '')
          + ' snapshot --tag ' + tarball_name + ' --out-file '
          + os.path.join(staging, folder_name, lib_sub, 'PROVENANCE.json'))

# Exclude .git (554 MB) and the ntuples sitting loose at the top of the TA
# directory -- neither is needed on a worker, and both get shipped to every
# single job. Nested .root assets (Classification pdfs, LAPPDSim) are kept:
# the exclude pattern only matches the top level.
excludes = " --exclude='" + src_name + "/.git' --exclude='" + src_name + "/*.root'"
if args.exclude_objects:
    excludes += " --exclude='*.o'"
rename = ''
if folder_name != src_name:
    rename = (" --transform='s,^" + src_name + "/," + folder_name + "/,S'"
              + " --transform='s,^" + src_name + "$," + folder_name + ",S'")

tar_command = ('tar -czf ' + tarball_name + excludes
               + ' -C ' + os.path.dirname(ta_dir) + rename + ' ' + src_name
               + ' -C ' + os.path.abspath(staging) + ' ' + ' '.join(extra))

print('Full command: ' + tar_command + '\n')
os.system(tar_command)
os.system('rm -rf ' + staging)

print('\ndone -- ' + tarball_name)
os.system('ls -lh ' + tarball_name + ' && md5sum ' + tarball_name)

if args.no_stage:
    print('\n--no-stage: nothing copied to pnfs.\n')
    sys.exit(0)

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
