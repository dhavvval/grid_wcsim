import os,sys
import time
import argparse
import hashlib

# the exact WCSim build the productionv3fix tank/world samples ran with; only WCSim.mac is replaced per label
WCSIM_TARBALL = '/pnfs/annie/scratch/users/dajana/WCSim_grid/genie_samples/WCSim.tar.gz'
WCSIM_TARBALL_MD5 = '0f92192d69918d2821c1dc78bdc3f77e'
PNFS_INPUT = '/pnfs/annie/scratch/users/dajana/WCSim_grid/AmBe_neutrons/'

QE_tag = 'QE_1.50'

# AmBe
job_labels = [
    'port1_z0'      + str(QE_tag),
    'port1_z50' + str(QE_tag),
    'port1_zminus50' + str(QE_tag),
    'port1_z100' + str(QE_tag),
    'port1_zminus100' + str(QE_tag),
    'port4_z0' + str(QE_tag),
    'port4_z50' + str(QE_tag),
    'port4_zminus50' + str(QE_tag),
    'port4_z100' + str(QE_tag),
    'port4_zminus100' + str(QE_tag),
    'port5_z0' + str(QE_tag),
    'port5_z50' + str(QE_tag),
    'port5_zminus50' + str(QE_tag),
    'port5_z100' + str(QE_tag),
    'port5_zminus100' + str(QE_tag),
    'port2_z0' + str(QE_tag),
    'port2_z50' + str(QE_tag),
    'port2_zminus50' + str(QE_tag),
    'port2_z100' + str(QE_tag),
    'port2_zminus100' + str(QE_tag),
    'port3_z0' + str(QE_tag),
    'port3_z50' + str(QE_tag),
    'port3_zminus50' + str(QE_tag),
    'port3_z100' + str(QE_tag),
    'port3_zminus100' + str(QE_tag)
]

####################
events_per_job = 1000
####################
N_jobs = 50
####################

parser = argparse.ArgumentParser()
parser.add_argument('--production', required=True, help='output subdir, e.g. productionv3fix')
parser.add_argument('--labels', nargs='+', choices=job_labels, help='subset of job_labels (default: all)')
parser.add_argument('--jobs', type=int, nargs='+', help='subset of job indices 0..N_jobs-1 (default: all)')
parser.add_argument('--lifetime', default='2h', help='jobsub --expected-lifetime (default: 2h)')
parser.add_argument('--macro-dir', help='only write <dir>/<label>/WCSim.mac for a local pilot; stages and submits nothing')
args = parser.parse_args()

def seed_for(job_label, job_index):
    return 300000 + (job_labels.index(job_label) + 1)*100 + job_index

def md5(path):
    h = hashlib.md5()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()

if md5(WCSIM_TARBALL) != WCSIM_TARBALL_MD5:
    sys.exit('ERROR: ' + WCSIM_TARBALL + ' is not the tank/world v3fix build (md5 ' + WCSIM_TARBALL_MD5 + ')')

if not args.macro_dir:
    os.system('python3 /exp/annie/app/users/dajana/AmBeNeutronsAnalysis/src/ambe/provenance.py snapshot'
              ' --tag wcsim_' + args.production + ' --out ' + PNFS_INPUT + 'provenance'
              ' --tarball ' + WCSIM_TARBALL)

labels = args.labels if args.labels else job_labels
jobs = args.jobs if args.jobs else list(range(N_jobs))
if any(j < 0 or j >= N_jobs for j in jobs):
    sys.exit('ERROR: --jobs must be in 0..' + str(N_jobs - 1))

print('\nYou have chosen:\n')
print(' - production: ' + args.production + '\n')
print(' - ' + str(events_per_job) + ' events per job\n')
print(' - ' + str(len(labels)) + ' labels x ' + str(len(jobs)) + ' jobs\n')
print('\nQE_tag: ' + str(QE_tag) + '\n')
time.sleep(3)

def create_macro(output_path, job_label, events_per_job):

    os.system('rm -f ' + output_path)
    f = open(output_path, 'w')

    preamble = """#!/bin/sh
# Sample setup macro with no visualization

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

# command to choose save or not save the pi0 info
/WCSim/SavePi0 false

#grab the DAQ options (digitizer type, thresholds, timing windows, etc.)
/control/execute macros/annie_daq.mac

# Select which time window(s) to add dark noise to
/DarkRate/SetDetectorElement tank
/DarkRate/SetDarkRate 0 kHz   #dark noise OFF in the tank (comment out to restore the PMT-class default, 3-8 kHz)
/DarkRate/SetDarkMode 1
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
/DarkRate/SetDarkLow 0
/DarkRate/SetDarkWindow 4000

# set the random seed
/control/execute macros/setRandomParameters.mac

#####################################
## PRIMARY SOURCES - AmBe neutrons
#####################################

## AmBe sample
/mygen/generator gps
/gps/particle neutron

# offsets for the source position:
# xshift 0.0
# yshift 14.46469
# zshift -168.1

# AmBe source origin
"""

    f.write(preamble)

    # port 1 (x = 0, z = -75)
    if job_label == 'port1_z0' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 -14.46487518 93.1 cm\n'
    elif job_label == 'port1_z50' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 35.53512482 93.1 cm\n'
    elif job_label == 'port1_z100' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 85.53512482 93.1 cm\n'
    elif job_label == 'port1_zminus50' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 -64.46487518 93.1 cm\n'
    elif job_label == 'port1_zminus100' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 -114.46487518 93.1 cm\n'

    # port 4 (x = +75, z = 0)
    elif job_label == 'port4_z0' + str(QE_tag):
        source_pos = '/gps/pos/centre 75 -14.46487518 168.1 cm\n'
    elif job_label == 'port4_z50' + str(QE_tag):
        source_pos = '/gps/pos/centre 75 35.53512482 168.1 cm\n'
    elif job_label == 'port4_z100' + str(QE_tag):
        source_pos = '/gps/pos/centre 75 85.53512482 168.1 cm\n'
    elif job_label == 'port4_zminus50' + str(QE_tag):
        source_pos = '/gps/pos/centre 75 -64.46487518 168.1 cm\n'
    elif job_label == 'port4_zminus100' + str(QE_tag):
        source_pos = '/gps/pos/centre 75 -114.46487518 168.1 cm\n'

    # port 5 (x = 0, z = 0)
    elif job_label == 'port5_z0' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 -14.46487518 168.1 cm\n'
    elif job_label == 'port5_z50' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 35.53512482 168.1 cm\n'
    elif job_label == 'port5_z100' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 85.53512482 168.1 cm\n'
    elif job_label == 'port5_zminus50' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 -64.46487518 168.1 cm\n'
    elif job_label == 'port5_zminus100' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 -114.46487518 168.1 cm\n'

    # port 2 (x = 0, z = 75)
    elif job_label == 'port2_z0' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 -14.46487518 243.1 cm\n'
    elif job_label == 'port2_z50' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 35.53512482 243.1 cm\n'
    elif job_label == 'port2_z100' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 85.53512482 243.1 cm\n'
    elif job_label == 'port2_zminus50' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 -64.46487518 243.1 cm\n'
    elif job_label == 'port2_zminus100' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 -114.46487518 243.1 cm\n'

    # port 3 (x = 0, z = 102)
    elif job_label == 'port3_z0' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 -14.46487518 270.1 cm\n'
    elif job_label == 'port3_z50' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 35.53512482 270.1 cm\n'
    elif job_label == 'port3_z100' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 85.53512482 270.1 cm\n'
    elif job_label == 'port3_zminus50' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 -64.46487518 270.1 cm\n'
    elif job_label == 'port3_zminus100' + str(QE_tag):
        source_pos = '/gps/pos/centre 0 -114.46487518 270.1 cm\n'
    else:
        raise ValueError('Unknown job_label: ' + job_label)

    print('\n')
    print(job_label)
    print(source_pos)

    f.write('# ' + job_label + '\n')
    f.write(source_pos + '\n')

    ending = """/gps/ang/type iso
/gps/ene/type Arb
/gps/ene/emspec 1
/gps/hist/type energy
/gps/hist/file AmBe_spectrum.dat
/gps/hist/inter Lin

################################

/WCSimIO/RootFile wcsim
/WCSimIO/SaveTracksOnDemand true

"""

    f.write(ending)
    f.write('/run/beamOn ' + str(events_per_job) + '\n')
    f.write('\n')
    f.write('exit\n')
    f.close()

    print('WCSim.mac written\n')
    return


def replace_if_changed(src, dst):
    # queued jobs fetch these files at start, so never remove one that is already correct
    if os.path.isfile(dst) and md5(src) == md5(dst):
        return
    os.system('rm -f ' + dst + '; cp ' + src + ' ' + dst)


def stage_macro(job_label, events_per_job):

    hold = PNFS_INPUT + 'hold/' + job_label + '/'
    os.makedirs(hold, exist_ok=True)
    local = '/tmp/WCSim_' + job_label + '_' + str(os.getpid()) + '.mac'
    create_macro(local, job_label, events_per_job)
    replace_if_changed(local, hold + 'WCSim.mac')
    os.remove(local)

    print('WCSim.mac details:')
    print('------------------')
    os.system('cat ' + hold + 'WCSim.mac')
    print('\n')

    replace_if_changed('wcsim_container.sh', PNFS_INPUT + 'wcsim_container.sh')
    time.sleep(1)
    return


if args.macro_dir:
    for jl in labels:
        os.makedirs(os.path.join(args.macro_dir, jl), exist_ok=True)
        create_macro(os.path.join(args.macro_dir, jl, 'WCSim.mac'), jl, events_per_job)
    sys.exit(0)

for jl in labels:

    stage_macro(jl, events_per_job)

    print('\nSending jobs for ' + jl + '...\n')
    for i in jobs:
        starting_event = i*events_per_job
        ending_event = (i+1)*events_per_job - 1
        print('\n########## ' + str(starting_event) + '_' + str(ending_event) + ' seed ' + str(seed_for(jl, i)) + ' ###########\n')
        os.system('PRODUCTION_TAG=' + args.production + ' LIFETIME=' + args.lifetime + ' sh submit_wcsim_job.sh ' + str(starting_event) + '_' + str(ending_event) + ' ' + jl + ' ' + str(seed_for(jl, i)))

print('\nJobs sent\n')
