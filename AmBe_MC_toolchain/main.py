# Run the BeamClusterAnalysisMC AmBe toolchain over the AmBe WCSim production
# on the grid. One job per (port/z label, chunk of files).
#
# usage:  python3 main.py                 # submit everything not already done
#         python3 main.py --labels port1_z0QE_1.50 --max-jobs 1   # small test
#         python3 main.py --dry-run
#
# Modelled on submit_MC_toolchain/main.py (Steven Doran), with the differences
# the AmBe production forces on us -- see README.md.

import argparse
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from config import EXP_BASE, PNFS_PERSISTENT, PNFS_SCRATCH

HERE = os.path.dirname(os.path.abspath(__file__))

# Manifests must be STAGED TO PNFS before they can be attached. jobsub silently
# drops a -f whose source is on /exp -- the job then runs, finds no manifest and
# does nothing, which is exactly how the first test job failed. Everything the
# worker needs travels via pnfs, no exceptions.
MANIFEST_STAGE_DIR = PNFS_SCRATCH + '/WCSim_grid/AmBe_MC_toolchain/manifests'

# --chain: what the worker runs. 'parametric' is the chain of the productionv2/v3fix/dead15
# ntuples (dev EB_BC_TA, ClusterFinder on 35 ns MCHits). 'wf_nosmear' is EB_BC_TA_pr/full with
# the configs/AmBeWF overlay: UseDigitSmearedTime 0, PMTWaveformSim jitter, PhaseIIADCHitFinder,
# ClusterFinder 20 ns / 5 hits on WaveformMCHits. Each chain has its own pnfs stage folder.
# 'wf_dtho' (pass 2) is wf_nosmear in the data clock (PMTWaveformSim TimeShift 1074) plus
# DummyTriggerHitsOverlay with the dummy run given by --overlay-run.
CHAINS = {
    'parametric': dict(stage='AmBe_MC_toolchain', tarball='AmBeToolAnalysis_grid.tar.gz',
                       ta='', toolchain='', cfgdir='', suffix=''),
    'wf_nosmear': dict(stage='AmBe_MC_toolchain_wf', tarball='AmBeToolAnalysis_wf_grid.tar.gz',
                       ta='EB_BC_TA_pr_full', toolchain='configfiles/AmBeWF/ToolChainConfig',
                       cfgdir='configfiles/AmBeWF', suffix='_wf_nosmear'),
    'wf_dtho': dict(stage='AmBe_MC_toolchain_wf_dtho', tarball='AmBeToolAnalysis_wf_dtho_grid.tar.gz',
                    ta='EB_BC_TA_pr_full', toolchain='configfiles/AmBeWF/ToolChainConfig_DTHO',
                    cfgdir='configfiles/AmBeWF', suffix='_wf_nosmear_dataclock_dtho{overlay}'),
}

# --overlay-run: dummy-trigger run overlaid by the wf_dtho chain. Only 6256 (LAPPD off, no LAPPD
# light leak) is used and packed in the tarball (user 10/30).
OVERLAY_RUNS = {'6256': 'LAPPD off'}
OVERLAY_FILE = 'configfiles/AmBeWF/BeamCluster_{run}_dtho.root'

'''@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@'''

''' Please modify the following to reflect your working directory '''

# The AmBe WCSim production: 25 port/z directories, 50 physics files each,
# 1000 events per file. Every directory repeats the SAME 50 filenames.
# Both are set from the required --production argument in main().
WCSIM_FILE_PATH = None
OUTPUT_FOLDER = None

# 50 files x ~26 s/file measured on the gpvm => ~25 min of toolchain per job.
FILES_PER_JOB = 50

'''@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@'''

# Physics files are wcsim_<first>_<last>.root; each has a wcsim_lappd_<first>_<last>.root
# companion. Match the physics file only -- the lappd_ prefix must not slip through.
EVENTS_PER_FILE = 1000
FILE_PATTERN = re.compile(r"^wcsim_(\d+)_(\d+)\.root$")

SUBMISSION_SCRIPT = os.path.join(HERE, "submit_grid_job.sh")

# --pmt-mask: (LoadWCSimConfig PMTMask override, output production suffix)
PMT_MASKS = {
    'ta11': ('', ''),
    'doc15': ('configfiles/LoadWCSim/DeadPMTIDs_p2v7.txt', '_dead15'),
}

# The port/z label ordering IS the run-number mapping baked into every output
# tree (label index = position below, 1-based). Append new labels, never
# reorder -- reordering silently relabels already-produced ntuples.
LABELS = [
    'port1_z0QE_1.50', 'port1_z50QE_1.50', 'port1_z100QE_1.50',
    'port1_zminus50QE_1.50', 'port1_zminus100QE_1.50',
    'port2_z0QE_1.50', 'port2_z50QE_1.50', 'port2_z100QE_1.50',
    'port2_zminus50QE_1.50', 'port2_zminus100QE_1.50',
    'port3_z0QE_1.50', 'port3_z50QE_1.50', 'port3_z100QE_1.50',
    'port3_zminus50QE_1.50', 'port3_zminus100QE_1.50',
    'port4_z0QE_1.50', 'port4_z50QE_1.50', 'port4_z100QE_1.50',
    'port4_zminus50QE_1.50', 'port4_zminus100QE_1.50',
    'port5_z0QE_1.50', 'port5_z50QE_1.50', 'port5_z100QE_1.50',
    'port5_zminus50QE_1.50', 'port5_zminus100QE_1.50',
]
LABEL_INDEX = {label: i + 1 for i, label in enumerate(LABELS)}

# The tree's subrunNumber branch is ALWAYS 0 and cannot be used: LoadWCSim.cpp:612
# sets "SubrunNumber" but ANNIEEventTreeMaker.cpp:1246 reads "SubRunNumber", so the
# Get fails and the branch keeps its initialised 0. (runNumber is unaffected -- both
# spell it "RunNumber".) Rather than depend on a one-character C++ fix, pack BOTH
# coordinates into runNumber, which does survive:
#
#     runNumber = label_index * 1000 + file_index      e.g. port3_z50, file 12 -> 12012
#
# Decode with:  label_index, file_index = divmod(runNumber, 1000)
RUN_LABEL_STRIDE = 1000


def run_number(label, file_index):
    return LABEL_INDEX[label] * RUN_LABEL_STRIDE + file_index


def decode_run(run):
    """Inverse of run_number(): runNumber -> (label, file_index)."""
    label_index, file_index = divmod(int(run), RUN_LABEL_STRIDE)
    return LABELS[label_index - 1], file_index


def write_label_map(output_folder):
    """Drop the run-number mapping next to the ntuples, so downstream analysis
    can decode runNumber without importing this script."""
    path = os.path.join(output_folder, 'label_map.txt')
    # dCache forbids overwriting -- opening 'w' on an existing file raises
    # PermissionError, not a truncation. Remove it first.
    if os.path.exists(path):
        os.remove(path)
    with open(path, 'w') as f:
        f.write('# runNumber = label_index * %d + file_index\n' % RUN_LABEL_STRIDE)
        f.write('# label_index  label\n')
        for label in LABELS:
            f.write('%d %s\n' % (LABEL_INDEX[label], label))
    return path


def output_dir(label):
    """Ntuples are kept in a per-port-position directory mirroring the input
    layout, so each of the 25 positions stays separately addressable."""
    return os.path.join(OUTPUT_FOLDER, label)


def output_name(label, file_range):
    """Per-file output name. Keeps the label even though the ntuples now live in
    per-label directories: all 25 input directories contain the identical 50
    filenames, so a label-less name would collide the moment anything hadds or
    copies across positions."""
    return 'ANNIEEvent_MC_AmBe_%s_%s.root' % (label, file_range)


def scan_label(label):
    """Return [(physics_path, lappd_path, file_range, file_index)] for one label."""
    d = os.path.join(WCSIM_FILE_PATH, label)
    if not os.path.isdir(d):
        print('  [WARNING] no such directory, skipping: ' + d)
        return []

    found = []
    with os.scandir(d) as entries:
        for entry in entries:
            m = FILE_PATTERN.match(entry.name)
            if m:
                found.append((int(m.group(1)), entry.name, m.group(1) + '_' + m.group(2)))

    found.sort()

    out = []
    for first, name, file_range in found:
        # the WCSim job index, so the run number does not depend on which files exist yet
        file_index = first // EVENTS_PER_FILE
        physics = os.path.join(d, name)
        lappd = os.path.join(d, 'wcsim_lappd_%s.root' % file_range)
        if not os.path.isfile(lappd):
            print('  [WARNING] missing LAPPD companion for %s, skipping' % physics)
            continue
        out.append((physics, lappd, file_range, file_index))
    return out


def already_done(label, file_range):
    return os.path.isfile(os.path.join(output_dir(label), output_name(label, file_range)))


def write_manifest(label, batch, job_tag, stage_dir=MANIFEST_STAGE_DIR, stage=True):
    """One line per file:
        run  file_index  file_range  physics_basename  lappd_basename  output_name

    The worker reads this instead of re-deriving anything, so the login node is
    the single source of truth for the run-number mapping.
    """
    name = 'manifest_%s.txt' % job_tag
    path = os.path.join(HERE, 'manifests', name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        for physics, lappd, file_range, file_index in batch:
            f.write('%d %d %s %s %s %s\n' % (
                run_number(label, file_index), file_index, file_range,
                os.path.basename(physics), os.path.basename(lappd),
                output_name(label, file_range)))

    # Stage to pnfs and hand back THAT path -- see MANIFEST_STAGE_DIR above.
    if not stage:
        return path
    os.makedirs(stage_dir, exist_ok=True)
    staged = os.path.join(stage_dir, name)
    if os.path.exists(staged):      # dCache forbids overwriting
        os.remove(staged)
    shutil.copyfile(path, staged)
    return staged


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--production', required=True,
                    help='WCSim production to process, e.g. productionv3fix')
    ap.add_argument('--pmt-mask', required=True, choices=sorted(PMT_MASKS),
                    help='ta11: LoadWCSimConfig as is; doc15: the 15 documented '
                         'OFF PMTs, output to <production>_dead15')
    ap.add_argument('--chain', default='parametric', choices=sorted(CHAINS),
                    help='worker toolchain; wf_nosmear writes <production>_wf_nosmear[_dead15] '
                         'and uses its own stage folder WCSim_grid/AmBe_MC_toolchain_wf; '
                         'wf_dtho (pass 2) needs --overlay-run and stages to AmBe_MC_toolchain_wf_dtho')
    ap.add_argument('--overlay-run', default=None, choices=sorted(OVERLAY_RUNS),
                    help='wf_dtho only: dummy run to overlay (6256, LAPPD off); '
                         'output <production>_wf_nosmear_dataclock_dtho<run>[_dead15]')
    ap.add_argument('--tuning-point', default=None,
                    help='MC-tuning scan point (e.g. qe1p20_ce1): input <production>/<point>/<label> '
                         '(AmBe_neutrons/send.py --tuning-point layout), output '
                         'output/AmBe_MC_toolchain/mctune/<production>/<point><chain suffix>[_dead15]/<label>')
    ap.add_argument('--labels', nargs='+', default=LABELS,
                    help='port/z labels to submit (default: all 25)')
    ap.add_argument('--files-per-job', type=int, default=FILES_PER_JOB)
    ap.add_argument('--max-jobs', type=int, default=None,
                    help='stop after this many jobs -- use for a small test')
    ap.add_argument('--redo', action='store_true',
                    help='resubmit files whose output already exists, deleting '
                         'the existing ntuple first (dCache cannot overwrite)')
    ap.add_argument('--dry-run', action='store_true',
                    help='build manifests locally and print the submissions; writes nothing '
                         'to pnfs and submits nothing')
    args = ap.parse_args()

    global WCSIM_FILE_PATH, OUTPUT_FOLDER
    chain = dict(CHAINS[args.chain])
    if ('{overlay}' in chain['suffix']) != (args.overlay_run is not None):
        sys.exit('--overlay-run is required for --chain wf_dtho and only allowed there')
    if args.overlay_run:
        chain['suffix'] = chain['suffix'].format(overlay=args.overlay_run)
    stage_root = PNFS_SCRATCH + '/WCSim_grid/' + chain['stage']
    mask_file, out_suffix = PMT_MASKS[args.pmt_mask]
    if args.tuning_point:
        WCSIM_FILE_PATH = (PNFS_PERSISTENT + '/AmBe_Neutron_ExpSpecturm_WCSim/'
                           + args.production + '/' + args.tuning_point)
        OUTPUT_FOLDER = (PNFS_PERSISTENT + '/output/AmBe_MC_toolchain/mctune/' + args.production + '/'
                         + args.tuning_point + chain['suffix'] + out_suffix)
    else:
        WCSIM_FILE_PATH = (PNFS_PERSISTENT + '/AmBe_Neutron_ExpSpecturm_WCSim/'
                           + args.production + '/QE_1.50')
        OUTPUT_FOLDER = (PNFS_PERSISTENT + '/output/AmBe_MC_toolchain/'
                         + args.production + chain['suffix'] + out_suffix + '/QE_1.50')
    if not os.path.isdir(WCSIM_FILE_PATH):
        sys.exit('No WCSim production at ' + WCSIM_FILE_PATH)

    for label in args.labels:
        if label not in LABEL_INDEX:
            sys.exit('Unknown label %r -- it must appear in LABELS so it gets a '
                     'stable run number.' % label)

    if not args.dry_run:
        os.makedirs(OUTPUT_FOLDER, exist_ok=True)
        write_label_map(OUTPUT_FOLDER)
        # One output directory per port position, mirroring the input layout.
        for label in args.labels:
            os.makedirs(output_dir(label), exist_ok=True)

    print('\ninput:  ' + WCSIM_FILE_PATH)
    print('output: ' + OUTPUT_FOLDER + '/<label>/')
    print('labels: %d, files/job: %d' % (len(args.labels), args.files_per_job))
    if args.overlay_run:
        print('overlay: %s (%s)' % (OVERLAY_FILE.format(run=args.overlay_run), OVERLAY_RUNS[args.overlay_run]))
    print('')

    print('Scanning...\n')
    jobs = []
    n_skipped = 0
    n_cleared = 0
    for label in args.labels:
        files = scan_label(label)
        if args.redo:
            # dCache refuses to overwrite, so a resubmission whose ntuple still
            # exists would run the full toolchain and then fail to write it out.
            # Clear the way first.
            for _p, _l, file_range, _i in files:
                stale = os.path.join(output_dir(label), output_name(label, file_range))
                if os.path.isfile(stale):
                    os.remove(stale)
                    n_cleared += 1
        else:
            keep = [f for f in files if not already_done(label, f[2])]
            n_skipped += len(files) - len(keep)
            files = keep
        for i in range(0, len(files), args.files_per_job):
            jobs.append((label, files[i:i + args.files_per_job]))
        print('  %-26s %3d files to process' % (label, len(files)))

    if n_skipped:
        print('\n  (skipping %d files whose output already exists; --redo to force)'
              % n_skipped)
    if n_cleared:
        print('\n  (--redo: deleted %d existing ntuples to make way)' % n_cleared)

    if args.max_jobs is not None:
        jobs = jobs[:args.max_jobs]
        print('\n  (--max-jobs: restricting to the first %d jobs)' % len(jobs))

    if not jobs:
        print('\nNothing to do.\n')
        return

    if not args.dry_run:
        subprocess.run(['python3', EXP_BASE + '/AmBeNeutronsAnalysis/src/ambe/provenance.py',
                        'snapshot', '--tag', 'ta_' + args.production
                        + ('_' + args.tuning_point if args.tuning_point else '') + chain['suffix'],
                        '--out', stage_root + '/provenance',
                        '--tarball', stage_root + '/' + chain['tarball']])

    total_files = sum(len(b) for _, b in jobs)
    print('\n--> %d jobs covering %d files\n' % (len(jobs), total_files))

    for label, batch in jobs:
        job_tag = '%s_sub%03d' % (label, batch[0][3])
        if args.tuning_point:
            # manifests of all points share one pnfs folder and are read at job start
            job_tag = args.tuning_point + '_' + job_tag
        manifest = write_manifest(label, batch, job_tag, stage_root + '/manifests', not args.dry_run)

        # Every file in a job comes from ONE label directory, so the basenames
        # staged on the worker cannot collide.
        attach = []
        for physics, lappd, _fr, _fi in batch:
            attach.append(physics)
            attach.append(lappd)
        attach.append(manifest)

        # A job never mixes labels, so its whole output goes to that label's
        # directory -- jobsub's -d OUTPUT takes a single destination.
        env = os.environ.copy()
        env['PROCESSED_FILES_PATH'] = ':'.join(attach)
        env['OUTPUT_FOLDER'] = output_dir(label)
        env['PMT_MASK'] = mask_file
        env['STAGE_SUBDIR'] = chain['stage']
        env['TARBALL'] = chain['tarball']
        if chain['ta']:
            env['TA_FOLDER'] = chain['ta']
            env['TOOLCHAIN'] = chain['toolchain']
            env['CONFIG_DIR'] = chain['cfgdir']
        if args.overlay_run:
            env['OVERLAY'] = OVERLAY_FILE.format(run=args.overlay_run)

        print('Submitting %s (%d files) -> %s/' % (job_tag, len(batch), label))
        if args.dry_run:
            print('   [dry-run] manifest: ' + manifest)
            continue
        subprocess.run([SUBMISSION_SCRIPT, job_tag], env=env)

    print('\nAll jobs sent.\n' if not args.dry_run else '\nDry run complete.\n')


main()
