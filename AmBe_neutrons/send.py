import os,sys
import time
import argparse
import hashlib
import json
import math
import random
import shutil
import tempfile

# the exact WCSim build the productionv3fix tank/world samples ran with; only WCSim.mac is replaced per label
WCSIM_TARBALL = '/pnfs/annie/scratch/users/dajana/WCSim_grid/genie_samples/WCSim.tar.gz'
WCSIM_TARBALL_MD5 = '0f92192d69918d2821c1dc78bdc3f77e'
PNFS_INPUT = '/pnfs/annie/scratch/users/dajana/WCSim_grid/AmBe_neutrons/'

# --tagger-sample: WCSim pr/save-hit-ancestry + AmBe tagger (TaggerSelfTrigger on), built into its own
# tarball by genie_samples/prep_backtrack_v3.sh --ambe-tagger. The md5 is filled in after that build.
TAGGER_TARBALL = '/pnfs/annie/scratch/users/dajana/WCSim_grid/ambe_tagger/WCSim.tar.gz'
TAGGER_TARBALL_MD5 = '32480146dab55c4035e23d34f362ef8e'
TAGGER_PNFS_INPUT = '/pnfs/annie/scratch/users/dajana/WCSim_grid/ambe_tagger/'
TAGGER_OUTPUT = '/pnfs/annie/persistent/users/dajana/AmBeTagger_WCSim/'
TAGGER_BUILD = '/exp/annie/app/users/dajana/WCSim/build'
# 2026-12-02: the user's WCSim/macros/ambe_tagger_*.mac (11/30 macros: gamma44_capsule, cosmic_mu, neutron macro=None)
TAGGER_SAMPLES = {
    'gamma44':    dict(macro='ambe_tagger_gamma44_exactpos.mac', events=1000, n_jobs=500, seed_base=1000000),
    'muon':       dict(macro='ambe_tagger_muon_CRY.mac',         events=200,  n_jobs=500, seed_base=2000000),
    'neutron':    dict(macro='ambe_tagger_neutron.mac',          events=1000, n_jobs=100, seed_base=3000000),
    'muon_plane': dict(macro='ambe_tagger_muon_plane.mac',       events=200,  n_jobs=500, seed_base=4000000),
    'neutron_cone': dict(macro='ambe_tagger_neutron_cone.mac',   events=1000, n_jobs=500, seed_base=5000000),
}
# --tuning-point: MC-tuning scan point, tarball built by genie_samples/prep_backtrack_v3.sh --tuning-point NAME QERATIO ANGULAR_CE
# (WCSim/WCSim-tuning + build-tuning; only tuning_parameters.mac differs). All points use the AmBe port labels, Steven's
# spectrum, the tagger off, and the same seeds (common random numbers across points).
TUNING_POINTS = {
    'qe1p20_ce1': dict(qeratio=1.20, angular_ce=1),
    'qe1p40_ce1': dict(qeratio=1.40, angular_ce=1),
    'qe1p60_ce1': dict(qeratio=1.60, angular_ce=1),
    'qe1p40_ce0': dict(qeratio=1.40, angular_ce=0),
}
TUNING_TARBALL_LOCAL = '/exp/annie/data/users/dajana/mc-tuning/tarballs/'
TUNING_PNFS_INPUT = '/pnfs/annie/scratch/users/dajana/WCSim_grid/mctune/'
TUNING_OUTPUT = '/pnfs/annie/persistent/users/dajana/AmBe_Neutron_ExpSpecturm_WCSim/'
MUON_POOL = '/exp/annie/data/users/dajana/wcsim_tagger_work/cry/cry_muon_pool_1M.txt'

# Muon aiming, global frame in mm. Target: the tagger housing (r 35.235, tagger z -93.29..338.161,
# global y = z - 144.649) + 20 mm. Start plane above the tank lid (1840.1) and the FACC box (1969.8);
# tracks whose plane crossing is outside the 5 m air hall start where they enter it.
MU_MASS = 105.6583755
TARGET_R = 55.235
TARGET_Y = (-257.939, 213.512)
TARGET_XZ = (0.0, 1681.0)
PLANE_Y = 2000.0
HALL_HALF = 4900.0
THETA_MAX_DEG = 75.0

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
parser.add_argument('--tagger-sample', choices=sorted(TAGGER_SAMPLES),
                    help='AmBe-tagger sample instead of the AmBe port labels (own tarball, macro, seeds and output)')
parser.add_argument('--tuning-point', choices=sorted(TUNING_POINTS),
                    help='MC-tuning scan point: its own tarball, pnfs input and output <production>/<point>/<label>/')
parser.add_argument('--n-jobs', type=int, help='override N_jobs (job indices 0..n-1) of the AmBe port labels')
parser.add_argument('--events-per-job', type=int, help='override the events per job of --tagger-sample')
parser.add_argument('--muon-pool', default=MUON_POOL, help='CRY muon pool for --tagger-sample muon')
args = parser.parse_args()

if args.tagger_sample:
    _ts = TAGGER_SAMPLES[args.tagger_sample]
    events_per_job = args.events_per_job or _ts['events']
    N_jobs = _ts['n_jobs']
    WCSIM_TARBALL, WCSIM_TARBALL_MD5, PNFS_INPUT = TAGGER_TARBALL, TAGGER_TARBALL_MD5, TAGGER_PNFS_INPUT
    if args.labels:
        sys.exit('ERROR: --labels does not apply to --tagger-sample')
if args.tuning_point:
    if args.tagger_sample:
        sys.exit('ERROR: --tuning-point and --tagger-sample exclude each other')
    PNFS_INPUT = TUNING_PNFS_INPUT + args.tuning_point + '/'
    WCSIM_TARBALL = PNFS_INPUT + 'WCSim.tar.gz'
    _md5f = TUNING_TARBALL_LOCAL + args.tuning_point + '/WCSim.tar.gz.md5'
    WCSIM_TARBALL_MD5 = open(_md5f).read().split()[0] if os.path.isfile(_md5f) else None
    if args.events_per_job:
        events_per_job = args.events_per_job
if args.n_jobs:
    N_jobs = args.n_jobs

def seed_for(job_label, job_index):
    if args.tagger_sample:
        return TAGGER_SAMPLES[args.tagger_sample]['seed_base'] + job_index
    return 300000 + (job_labels.index(job_label) + 1)*100 + job_index

def md5(path):
    h = hashlib.md5()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()

if not (args.macro_dir and (args.tagger_sample or args.tuning_point)):
    if WCSIM_TARBALL_MD5 is None:
        sys.exit('ERROR: no md5 recorded for ' + WCSIM_TARBALL + ' (build it with prep_backtrack_v3.sh --ambe-tagger / --tuning-point first)')
    if md5(WCSIM_TARBALL) != WCSIM_TARBALL_MD5:
        sys.exit('ERROR: ' + WCSIM_TARBALL + ' does not have the recorded md5 ' + WCSIM_TARBALL_MD5)

if not args.macro_dir:
    os.system('python3 /exp/annie/app/users/dajana/AmBeNeutronsAnalysis/src/ambe/provenance.py snapshot'
              ' --tag wcsim_' + args.production + ' --out ' + PNFS_INPUT + 'provenance'
              ' --tarball ' + WCSIM_TARBALL)

labels = [args.tagger_sample] if args.tagger_sample else (args.labels if args.labels else job_labels)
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

    # AmBe tagger source capsule (TaggerPosition 0 0 0): the hollow of WCSim/macros/ambe_tagger_gamma44_capsule.mac
    if job_label == 'tagger_src':
        source_pos = ('/gps/pos/type Volume\n/gps/pos/shape Cylinder\n/gps/pos/radius 3.9 mm\n'
                      '/gps/pos/halfz 3.99 mm\n/gps/pos/rot1 1 0 0\n/gps/pos/rot2 0 0 -1\n'
                      '/gps/pos/centre 2 -186.579 1681 mm\n/gps/pos/confine AmBe_CavityPhysical\n')

    # port 1 (x = 0, z = -75)
    elif job_label == 'port1_z0' + str(QE_tag):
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


def create_tagger_macro(output_path, sample, events_per_job):
    # neutron: the AmBe production macro at the tagger source; gamma44/muon: the WCSim build macro
    if TAGGER_SAMPLES[sample]['macro'] is None:
        create_macro(output_path, 'tagger_src', events_per_job)
        return
    src = os.path.join(TAGGER_BUILD, 'macros', TAGGER_SAMPLES[sample]['macro'])
    lines = open(src).read().splitlines()
    if sum(l.startswith('/run/beamOn') for l in lines) != 1 or sum(l.startswith('/WCSimIO/RootFile') for l in lines) != 1:
        sys.exit('ERROR: ' + src + ' needs exactly one /run/beamOn and one /WCSimIO/RootFile')
    # wcsim_container.sh copies wcsim_0.root
    lines = ['/run/beamOn ' + str(events_per_job) if l.startswith('/run/beamOn')
             else '/WCSimIO/RootFile wcsim' if l.startswith('/WCSimIO/RootFile') else l for l in lines]
    with open(output_path, 'w') as f:
        f.write('# from ' + src + ' (md5 ' + md5(src) + ')\n' + '\n'.join(lines) + '\n')


def _muon_weight(cos_t):
    # projected bounding rectangle of the target / cos(theta): pool muons are flux through a horizontal plane
    sin_t = math.sqrt(max(0.0, 1.0 - cos_t * cos_t))
    h = 0.5 * (TARGET_Y[1] - TARGET_Y[0])
    return 4.0 * TARGET_R * (h * sin_t + TARGET_R * cos_t) / cos_t


def load_muon_pool(path):
    pool = []
    with open(path) as f:
        for line in f:
            ke, u, v, w, q = line.split()
            pool.append((float(ke), float(u), float(v), float(w), int(q)))
    return pool


def aim_muon(rng, ke, u, v, w, q):
    # CRY (u, v, w), w vertical -> global (x, y, z) = (u, w, -v)
    d = (u, w, -v)
    cos_t = -w
    sin_t = math.sqrt(max(0.0, 1.0 - cos_t * cos_t))
    e1 = (-d[2] / sin_t, 0.0, d[0] / sin_t) if sin_t > 1e-9 else (1.0, 0.0, 0.0)
    e2 = (d[1]*e1[2] - d[2]*e1[1], d[2]*e1[0] - d[0]*e1[2], d[0]*e1[1] - d[1]*e1[0])
    h = 0.5 * (TARGET_Y[1] - TARGET_Y[0])
    a = rng.uniform(-TARGET_R, TARGET_R)
    b = rng.uniform(-(h * sin_t + TARGET_R * cos_t), h * sin_t + TARGET_R * cos_t)
    c = (TARGET_XZ[0], 0.5 * (TARGET_Y[0] + TARGET_Y[1]), TARGET_XZ[1])
    p = [c[i] + a * e1[i] + b * e2[i] for i in range(3)]
    t = (PLANE_Y - p[1]) / cos_t
    for i in (0, 2):
        if d[i] > 0:
            t = min(t, (p[i] + HALL_HALF) / d[i])
        elif d[i] < 0:
            t = min(t, (p[i] - HALL_HALF) / d[i])
    start = [p[i] - t * d[i] for i in range(3)]
    pdg = 13 if q < 0 else -13
    return start, d, ke + MU_MASS, pdg


def write_muon_vectors(out_dir, n_jobs, events, pool_path):
    # one nuance file per job (muline generator); job i reads the pool cyclically from i*len/n_jobs
    pool = load_muon_pool(pool_path)
    pool_info = json.load(open(pool_path + '.json'))
    w_max = _muon_weight(math.cos(math.radians(THETA_MAX_DEG)))
    cos_min = math.cos(math.radians(THETA_MAX_DEG))
    mean_w = sum(_muon_weight(-m[3]) for m in pool if -m[3] >= cos_min) / len(pool)
    rate_hz = pool_info['muon_flux_horizontal_per_m2_s'] * mean_w * 1e-6
    stride = len(pool) // n_jobs
    os.makedirs(out_dir, exist_ok=True)
    jobs_info = []
    for job in range(n_jobs):
        rng = random.Random(seed_for('muon', job))
        k, used, n_bgo = job * stride, 0, 0
        lines = []
        for ev in range(events):
            while True:
                ke, u, v, w, q = pool[k % len(pool)]
                k += 1
                used += 1
                if -w >= cos_min and rng.random() < _muon_weight(-w) / w_max:
                    break
            s, d, e_tot, pdg = aim_muon(rng, ke, u, v, w, q)
            lines += ['$ begin', '$ nuance 0',
                      '$ vertex %.4f %.4f %.4f 0.0' % (s[0] / 10, s[1] / 10, s[2] / 10),
                      '$ track %d %.4f %.6f %.6f %.6f -1' % (pdg, e_tot, d[0], d[1], d[2]),
                      '$ track 0 0.0 0.0 0.0 0.0 -1',
                      '$ info 0 0 %d' % ev,
                      '$ track %d %.4f %.6f %.6f %.6f 0' % (pdg, e_tot, d[0], d[1], d[2]),
                      '$ end']
        lines.append('$ stop')
        name = 'mu_%04d.vec' % job
        with open(os.path.join(out_dir, name), 'w') as f:
            f.write('\n'.join(lines) + '\n')
        jobs_info.append(dict(job=job, file=name, seed=seed_for('muon', job), events=events,
                              pool_used=used, pool_overlaps_next_job=used > stride,
                              equivalent_live_time_s=events / rate_hz))
    info = dict(pool=pool_path, pool_md5=md5(pool_path), pool_json=pool_info, pool_size=len(pool),
                target=dict(radius_mm=TARGET_R, y_mm=TARGET_Y, x_z_mm=TARGET_XZ,
                            shape='vertical cylinder; muons uniform in its projected bounding rectangle'),
                plane_y_mm=PLANE_Y, hall_half_mm=HALL_HALF, theta_max_deg=THETA_MAX_DEG,
                acceptance='prob = w(theta)/w(theta_max), w = 4 r (h sin + r cos) / cos',
                mean_weight_mm2=mean_w, rate_through_target_hz=rate_hz,
                total_events=events * n_jobs, total_live_time_s=events * n_jobs / rate_hz, jobs=jobs_info)
    with open(os.path.join(out_dir, 'muon_vectors.json'), 'w') as f:
        json.dump(info, f, indent=1)
    return info


def replace_if_changed(src, dst):
    # queued jobs fetch these files at start, so never remove one that is already correct
    if os.path.isfile(dst) and md5(src) == md5(dst):
        return
    os.system('rm -f ' + dst + '; cp ' + src + ' ' + dst)


def stage_macro(job_label, events_per_job):

    hold = PNFS_INPUT + 'hold/' + job_label + '/'
    os.makedirs(hold, exist_ok=True)
    local = '/tmp/WCSim_' + job_label + '_' + str(os.getpid()) + '.mac'
    if args.tagger_sample:
        create_tagger_macro(local, job_label, events_per_job)
    else:
        create_macro(local, job_label, events_per_job)
    replace_if_changed(local, hold + 'WCSim.mac')
    os.remove(local)

    if job_label == 'muon':
        tmp = tempfile.mkdtemp()
        write_muon_vectors(tmp, N_jobs, events_per_job, args.muon_pool)
        os.makedirs(hold + 'vec', exist_ok=True)
        for i in jobs:
            replace_if_changed(os.path.join(tmp, 'mu_%04d.vec' % i), hold + 'vec/mu_%04d.vec' % i)
        replace_if_changed(os.path.join(tmp, 'muon_vectors.json'), hold + 'muon_vectors.json')
        shutil.rmtree(tmp)

    print('WCSim.mac details:')
    print('------------------')
    os.system('cat ' + hold + 'WCSim.mac')
    print('\n')

    replace_if_changed('wcsim_container.sh', PNFS_INPUT + 'wcsim_container.sh')
    time.sleep(1)
    return


if args.macro_dir:
    for jl in labels:
        d = os.path.join(args.macro_dir, jl)
        os.makedirs(d, exist_ok=True)
        if args.tagger_sample:
            create_tagger_macro(os.path.join(d, 'WCSim.mac'), jl, events_per_job)
            if jl == 'muon':
                info = write_muon_vectors(os.path.join(d, 'vec'), N_jobs, events_per_job, args.muon_pool)
                print('muon vectors: %d jobs x %d events, %.4g Hz through the target, %.4g s live time per job'
                      % (N_jobs, events_per_job, info['rate_through_target_hz'], info['jobs'][0]['equivalent_live_time_s']))
        else:
            create_macro(os.path.join(d, 'WCSim.mac'), jl, events_per_job)
    sys.exit(0)

for jl in labels:

    stage_macro(jl, events_per_job)
    if jl == 'muon':
        out = TAGGER_OUTPUT + args.production + '/muon/'
        os.makedirs(out, exist_ok=True)
        replace_if_changed(PNFS_INPUT + 'hold/muon/muon_vectors.json', out + 'muon_vectors.json')

    print('\nSending jobs for ' + jl + '...\n')
    for i in jobs:
        starting_event = i*events_per_job
        ending_event = (i+1)*events_per_job - 1
        print('\n########## ' + str(starting_event) + '_' + str(ending_event) + ' seed ' + str(seed_for(jl, i)) + ' ###########\n')
        env = 'PRODUCTION_TAG=' + args.production + ' LIFETIME=' + args.lifetime
        if args.tuning_point:
            env += (' WCSIM_TARBALL=' + WCSIM_TARBALL + ' INPUT_PATH=' + PNFS_INPUT
                    + ' OUTPUT_FOLDER=' + TUNING_OUTPUT + args.production + '/' + args.tuning_point + '/' + jl + '/')
        if args.tagger_sample:
            env += (' WCSIM_TARBALL=' + WCSIM_TARBALL + ' INPUT_PATH=' + PNFS_INPUT
                    + ' OUTPUT_FOLDER=' + TAGGER_OUTPUT + args.production + '/' + jl + '/')
            if jl == 'muon':
                env += ' VEC_FILE=' + PNFS_INPUT + 'hold/muon/vec/mu_%04d.vec' % i
        os.system(env + ' sh submit_wcsim_job.sh ' + str(starting_event) + '_' + str(ending_event) + ' ' + jl + ' ' + str(seed_for(jl, i)))

print('\nJobs sent\n')
