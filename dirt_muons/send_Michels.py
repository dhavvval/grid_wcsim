import os
import sys
import time
import random
import argparse
import hashlib
import json

# Submit dirt muons to simulate beam-realistic Michel electrons
# The jobs will sample the dirt muon txt file which is pulled from GENIE muons that only pass the FMV + Tank (no MRD) geometry in the WORLD samples

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import WCSIM_LOC, PNFS_SCRATCH

WCSim_loc = WCSIM_LOC
INPUT_PATH = f"{PNFS_SCRATCH}/WCSim_grid/dirt_muons/"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_PATH = BASE_DIR + '/'
LOCAL_TARBALL = os.path.join(BASE_DIR, 'WCSim.tar.gz')
SUBMIT_PATH = os.path.join(BASE_DIR, 'submit')
SUBMIT_SCRIPT = os.path.join(BASE_DIR, 'submit_wcsim_job.sh')

job_label = 'production_v1/'        # This will also serve as the embedded output folder

# dirt muon count from GENIE files: 10000

# this only ends up yielding ~400 dirt muon candidates, and even less Michels. 
# We need to randomly sample the dirt muons to simulate way more events (~500k). 

####################
events_per_job = 500
####################
N_jobs = 1000
####################

# --tuning-point: MC-tuning scan point (tarball from genie_samples/prep_backtrack_v3.sh --tuning-point, the same one
# the AmBe points use). Same muon list and WCSim seeds at every point; tank dark noise off by default because the
# data-driven beam dark-noise overlay is added in ToolAnalysis. Without --tuning-point nothing below changes.
TUNING_POINTS = ('qe1p20_ce1', 'qe1p40_ce1', 'qe1p60_ce1', 'qe1p40_ce0')
TUNING_TARBALL_LOCAL = '/exp/annie/data/users/dajana/mc-tuning/tarballs/'
TUNING_PNFS_INPUT = f"{PNFS_SCRATCH}/WCSim_grid/mctune/"
TUNING_OUTPUT = '/pnfs/annie/persistent/users/dajana/output/dirt_muons/mctune/'
TUNING_SAMPLE_SEED = 20261204
TUNING_SEED_BASE = 500000

parser = argparse.ArgumentParser()
parser.add_argument('--tuning-point', choices=TUNING_POINTS)
parser.add_argument('--production', help='output subdir for --tuning-point, e.g. stage1')
parser.add_argument('--n-jobs', type=int)
parser.add_argument('--events-per-job', type=int)
parser.add_argument('--jobs', type=int, nargs='+', help='subset of job indices to stage/submit (default: all)')
parser.add_argument('--sample-seed', type=int, help='seed of the muon resampling (default: unseeded; --tuning-point: %d)' % TUNING_SAMPLE_SEED)
parser.add_argument('--tank-dark', choices=('wcsim', 'off'), help='tank dark noise (default: wcsim; --tuning-point: off)')
parser.add_argument('--macro-dir', help='only write <dir>/<first>_<last>/WCSim.mac and sampling.json; stages and submits nothing')
parser.add_argument('--lifetime', default='6h')
args = parser.parse_args()

if args.tuning_point:
    if not args.production:
        sys.exit('ERROR: --tuning-point needs --production')
    if args.sample_seed is None:
        args.sample_seed = TUNING_SAMPLE_SEED
    if args.tank_dark is None:
        args.tank_dark = 'off'
    INPUT_PATH = TUNING_PNFS_INPUT + args.tuning_point + '/michel/'
    job_label = args.production + '/' + args.tuning_point + '/'
    SUBMIT_PATH = os.path.join('/exp/annie/data/users/dajana/mc-tuning/michel_macros', args.production, args.tuning_point)
if args.macro_dir:
    SUBMIT_PATH = args.macro_dir
if args.n_jobs:
    N_jobs = args.n_jobs
if args.events_per_job:
    events_per_job = args.events_per_job
if args.tank_dark is None:
    args.tank_dark = 'wcsim'

total_events = int(N_jobs*events_per_job)

print('\nYou have chosen:\n')
print(' - ' + str(events_per_job) + ' events per job\n')
print(' - ' + str(N_jobs) + ' total jobs to be submitted\n')
print(' - ' + str(total_events) + ' total events across all jobs\n')
print('\n')


def load_genie():

    txt_file = os.path.join(BASE_DIR, 'dirt_muons_genie.txt')

    # Reading the .txt file
    with open(txt_file, 'r') as file:
        lines = file.readlines()

    # Processing each line
    data = []
    for line in lines:
        # Splitting each line into a list of floats
        entries = list(map(float, line.split()))
        data.append(entries)

    return data


def create_macro(start, end, energy, direction, position):

    job_number = str(start) + '_' + str(end)
    job_dir = os.path.join(SUBMIT_PATH, job_number)
    os.system('rm -rf ' + job_dir)
    os.system('mkdir -p ' + job_dir)
    file = open(os.path.join(job_dir, 'WCSim.mac'), "w")

    preamble = """#!/bin/sh 

/run/verbose 0
/tracking/verbose 0
/hits/verbose 0
/process/em/verbose 0
/process/had/cascade/verbose 0
/process/verbose 0
/process/setVerbose 0
/run/initialize
/vis/disable

# QE Stacking
/WCSim/PMTQEMethod      Multi_Tank_Types
/WCSim/LAPPDQEMethod    Multi_Tank_Types

#turn on or off the collection efficiency
/WCSim/PMTCollEff on

# command to choose save or not save the pi0 info 07/03/10 (XQ)
/WCSim/SavePi0 false

#grab the DAQ options (digitizer type, thresholds, timing windows, etc.)
/control/execute macros/annie_daq.mac

# Select which time window(s) to add dark noise to
/DarkRate/SetDetectorElement tank
TANK_DARK_RATE_LINE/DarkRate/SetDarkMode 1
/DarkRate/SetDarkHigh 100000
/DarkRate/SetDarkLow 0
/DarkRate/SetDarkWindow 4000

/DarkRate/SetDetectorElement mrd
/DarkRate/SetDarkMode 1
/DarkRate/SetDarkHigh 100000
/DarkRate/SetDarkLow 0
/DarkRate/SetDarkWindow 4000

/DarkRate/SetDetectorElement facc
/DarkRate/SetDarkMode 1
/DarkRate/SetDarkHigh 100000


# set the random seed
/control/execute macros/setRandomParameters.mac
    
"""

    root_file = '/WCSimIO/RootFile wcsim_' + job_number 

    tank_dark = '/DarkRate/SetDarkRate 0 kHz   # tank dark noise off: data-driven beam overlay in ToolAnalysis\n' if args.tank_dark == 'off' else ''
    file.write(preamble.replace('TANK_DARK_RATE_LINE', tank_dark))
    file.write('\n')
    file.write('# root output file name\n')
    file.write(root_file)
    file.write('\n\n\n')

    file.write('#####################################\n')
    file.write('## PRIMARY SOURCES\n')
    file.write('#####################################\n')
    file.write('\n')

    for i in range(start, end+1):
        file.write('# ---- Event ' + str(i) + ' ---- #\n')
        file.write('/mygen/generator gps\n')
        file.write('/gps/particle mu-\n')
        file.write('/gps/energy ' + str(energy[i]) + ' MeV\n')
        file.write('/gps/direction ' + str(direction[0][i]) + ' ' + str(direction[1][i]) + ' ' + str(direction[2][i]) + '\n')
        file.write('/gps/pos/centre ' + str(position[0][i]) + ' ' + str(position[1][i]) + ' ' + str(position[2][i]) + ' cm\n')
        file.write('/gps/ang/rot1 -1 0 0\n')
        file.write('/gps/ang/rot2 0 1 0\n')
        file.write('/run/beamOn 1\n')
        file.write('\n')

    file.write('#####################################\n')
    file.write('## END OF PRIMARY SOURCES\n')
    file.write('#####################################\n')
    file.write('\n')

    file.write('exit\n')

    file.close()


energy = []; direction = [[], [], []]  # x, y, z
vertex = [[], [], []]     # x, y, z

# Load in GENIE information
genie_data = load_genie()
N_genie_events = len(genie_data) - 1
rng = random.Random(args.sample_seed) if args.sample_seed is not None else random

for i in range(total_events):

    # due to the limited number of events to chose from, randomly sample them for each job
    random_event = rng.randint(0, N_genie_events)
    
    vertex[0].append(genie_data[random_event][0])
    vertex[1].append(genie_data[random_event][1])
    vertex[2].append(genie_data[random_event][2])

    direction[0].append(genie_data[random_event][3])
    direction[1].append(genie_data[random_event][4])
    direction[2].append(genie_data[random_event][5])

    energy.append(genie_data[random_event][6])


# Create macro file
print('\nCreating .mac files...\n')
for i in range(N_jobs):
    starting_event = i*events_per_job
    ending_event = (i+1)*events_per_job - 1
    print(str(starting_event) + '_' + str(ending_event))
    create_macro(starting_event, ending_event, energy, direction, vertex)

time.sleep(1)

def md5(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()

genie_txt = os.path.join(BASE_DIR, 'dirt_muons_genie.txt')
with open(os.path.join(SUBMIT_PATH, 'sampling.json'), 'w') as f:
    json.dump(dict(genie_list=genie_txt, genie_md5=md5(genie_txt), sample_seed=args.sample_seed, n_jobs=N_jobs,
                   events_per_job=events_per_job, tank_dark=args.tank_dark, tuning_point=args.tuning_point,
                   wcsim_seed_base=TUNING_SEED_BASE if args.tuning_point else None), f, indent=1)

if args.macro_dir:
    print('\nmacros written to ' + SUBMIT_PATH + '; nothing staged or submitted\n')
    sys.exit(0)

jobs = args.jobs if args.jobs else list(range(N_jobs))

if args.tuning_point:
    tarball = TUNING_PNFS_INPUT + args.tuning_point + '/WCSim.tar.gz'
    want = open(TUNING_TARBALL_LOCAL + args.tuning_point + '/WCSim.tar.gz.md5').read().split()[0]
    if md5(tarball) != want:
        sys.exit('ERROR: ' + tarball + ' does not have the recorded md5 ' + want)
    os.system('python3 /exp/annie/app/users/dajana/AmBeNeutronsAnalysis/src/ambe/provenance.py snapshot'
              ' --tag wcsim_michel_' + args.production + ' --out ' + INPUT_PATH + 'provenance --tarball ' + tarball)
else:
    # tar WCSim from persistent pnfs (same build used for AmBe — same binary, same sourceme)
    print('\ntar-ing WCSim for grid submission...\n')
    os.system('rm -rf ' + LOCAL_TARBALL)
    os.system('tar -czvf ' + LOCAL_TARBALL + ' --exclude="wcsim*.root" -C ' + WCSim_loc + ' WCSim')
    time.sleep(1)

# Stage shared files to pnfs scratch (accessible from grid workers)
print('\nStaging files to pnfs scratch...\n')
os.system('mkdir -p ' + INPUT_PATH)
if not args.tuning_point:
    os.system('mv ' + LOCAL_TARBALL + ' ' + INPUT_PATH + 'WCSim.tar.gz')
os.system('cp ' + SCRIPT_PATH + 'wcsim_container.sh ' + INPUT_PATH + 'wcsim_container.sh')
os.system('cp ' + SCRIPT_PATH + 'run_job.sh ' + INPUT_PATH + 'run_job.sh')

# Stage per-job mac files to pnfs scratch
print('\nStaging per-job WCSim.mac files to pnfs scratch...\n')
for i in jobs:
    starting_event = i*events_per_job
    ending_event = (i+1)*events_per_job - 1
    job_number = str(starting_event) + '_' + str(ending_event)
    os.system('mkdir -p ' + INPUT_PATH + 'submit/' + job_number)
    os.system('cp ' + os.path.join(SUBMIT_PATH, job_number, 'WCSim.mac') + ' ' + INPUT_PATH + 'submit/' + job_number + '/WCSim.mac')
time.sleep(1)

print('\nSending jobs...\n')
for i in jobs:
    starting_event = i*events_per_job
    ending_event = (i+1)*events_per_job - 1
    print('\n########## ' + str(starting_event) + '_' + str(ending_event) + ' ###########\n')
    if args.tuning_point:
        env = ('INPUT_PATH=' + INPUT_PATH + ' WCSIM_TARBALL=' + tarball + ' OUTPUT_FOLDER=' + TUNING_OUTPUT + job_label
               + ' LIFETIME=' + args.lifetime + ' ')
        os.system(env + 'sh ' + SUBMIT_SCRIPT + ' ' + str(starting_event) + '_' + str(ending_event) + ' ' + job_label
                  + ' ' + str(TUNING_SEED_BASE + i))
    else:
        os.system('sh ' + SUBMIT_SCRIPT + ' ' + str(starting_event) + '_' + str(ending_event) + ' ' + job_label)


print('\nJobs sent\n')
