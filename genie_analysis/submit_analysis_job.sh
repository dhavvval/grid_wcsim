#!/bin/bash
# Submit ONE FMVMRD analysis grid job for file number N.
#   usage: sh submit_analysis_job.sh <N> <production>
#   where <production> is "productionv2" / "collab" / "testv2" (decided by
#   send_analysis.py's dedup) or "productionv3" (from send_analysis.py -3).
#
# Mirrors submit_wcsim_job.sh. One job: copies wcsim_N.root + gntp.N.ghep.root onto the
# worker, runs Analyse (FMVMRDTEST toolchain), copies ANNIEEvent_cc_neutrino_N.root back.
set -euo pipefail

RUN=$1            # file number N
PRODSRC=$2        # productionv2 | collab | testv2 | productionv3 | world | v3fix | v3fixworld

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "${REPO_ROOT}/config.sh"

# Keep ALL jobsub working/cache state OFF /nashome (home quota is full). jobsub_lite
# writes its sandbox under $XDG_CACHE_HOME/jobsub_lite (defaults to ~/.cache -> /nashome).
#
# These must NOT go on pnfs. dCache is write-once: a file cannot be updated in place. A
# cache is by definition rewritten, so htgettoken's keycache write either fails outright
#   Keycache file is immutable. Detailed error: disk I/O error
# or, worse, WEDGES the submission -- htgettoken parks in uninterruptible sleep (state D,
# wchan rpc_wait_bit_killable) on the NFS RPC and jobsub_submit never returns. Seen hanging
# ~10 min on a single job mid-batch. The app area is POSIX, is not /nashome, and supports
# in-place overwrite, so the token cache actually works and is reused between submissions.
export XDG_CACHE_HOME="${EXP_BASE}/.cache"
export TMPDIR="${EXP_BASE}/.tmp"
mkdir -p "${XDG_CACHE_HOME}" "${TMPDIR}"

# Staging area populated by tar_analysis.py
export INPUT_PATH="${PNFS_SCRATCH}/Analysis_grid/genie_analysis/"

# GENIE files (LoadGenieEvent reads gntp.N for truth matching). The world volume was
# generated from its OWN GENIE production (interactions throughout the hall, not just the
# tank), so it has a separate directory.
if [[ "${PRODSRC}" == "world" || "${PRODSRC}" == "v3fixworld" ]]; then
  export GENIE=/pnfs/annie/persistent/simulations/genie3/G1810a0211a/standardv1.0/world/
else
  export GENIE=/pnfs/annie/persistent/simulations/genie3/G1810a0211a/standardv1.0/tank/
fi

# The WCSim input for THIS number comes from whichever source send_analysis.py picked.
# NOTE productionv3 nests its files one level deeper (productionv3/tank/), unlike
# productionv2/testv2 which hold wcsim_*.root directly.
if [[ "${PRODSRC}" == "collab" ]]; then
  WCSIM_DIR="/pnfs/annie/scratch/users/lmoralep/output/genie_wcsim"
elif [[ "${PRODSRC}" == "productionv3" ]]; then
  WCSIM_DIR="${PNFS_PERSISTENT}/output/genie_wcsim_tank/productionv3/tank"
elif [[ "${PRODSRC}" == "world" ]]; then
  WCSIM_DIR="${PNFS_PERSISTENT}/output/genie_wcsim_world/productionv3/world"
elif [[ "${PRODSRC}" == "v3fix" ]]; then
  WCSIM_DIR="${PNFS_PERSISTENT}/output/genie_wcsim_tank/productionv3fix/tank"
elif [[ "${PRODSRC}" == "v3fixworld" ]]; then
  WCSIM_DIR="${PNFS_PERSISTENT}/output/genie_wcsim_world/productionv3fix/world"
else
  WCSIM_DIR="${PNFS_PERSISTENT}/output/genie_wcsim_tank/${PRODSRC}"
fi
WCSIM_FILE="${WCSIM_DIR}/wcsim_${RUN}.root"

# Output dir + filename tag.
#   productionv2/collab/testv2 -> gridtest/ANNIEEvent_cc_neutrino_<N>.root      (TAG=none)
#   productionv3               -> productionv3/tank/fmvmrd/
#                                 ANNIEEvent_cc_neutrino_v3_<N>.root            (TAG=v3)
#
# v3 writes into the SAME dir as the serial batch (run_cc_neutrino_fmvmrd_v3_batch.sh), so
# there is no merge step — identical filenames, one home for the ntuples.
#
# ⚠ DO NOT run the serial batch and these grid jobs at the same time. The batch checks
# "output already exists" at the START of each file's iteration, then spends ~10 min in
# Analyse before a BARE `mv` onto pnfs (batch script line 176). pnfs refuses to overwrite an
# existing file, and the batch runs under `set -euo pipefail` — so a grid job landing that
# same N mid-Analyse makes the mv fail and aborts the WHOLE batch, not just that file.
# Stop the `ccv3_fmvmrd` tmux session before submitting.
if [[ "${PRODSRC}" == "productionv3" ]]; then
  OUTPUT_FOLDER="${PNFS_PERSISTENT}/output/genie_wcsim_tank/productionv3/tank/fmvmrd/"
  TAG="v3"
elif [[ "${PRODSRC}" == "world" ]]; then
  # Own fmvmrd/ subdir: the inputs dir already holds the WCSim jobs' *_dummy_output files.
  OUTPUT_FOLDER="${PNFS_PERSISTENT}/output/genie_wcsim_world/productionv3/world/fmvmrd/"
  TAG="world"
elif [[ "${PRODSRC}" == "v3fix" ]]; then
  # productionv3 rerun with the WCSim directParentID sort fix, same GENIE parts and seeds
  OUTPUT_FOLDER="${PNFS_PERSISTENT}/output/genie_wcsim_tank/productionv3fix/tank/fmvmrd/"
  TAG="v3fix"
elif [[ "${PRODSRC}" == "v3fixworld" ]]; then
  # TAG stays "world": analysis_container.sh picks the world toolchain from it
  OUTPUT_FOLDER="${PNFS_PERSISTENT}/output/genie_wcsim_world/productionv3fix/world/fmvmrd/"
  TAG="world"
else
  OUTPUT_FOLDER="${PNFS_PERSISTENT}/output/genie_wcsim_tank/gridtest/"
  TAG="none"
fi
mkdir -p "$OUTPUT_FOLDER"

echo ""
echo "submitting analysis job: N=${RUN} src=${PRODSRC} tag=${TAG}"
echo "  wcsim:  ${WCSIM_FILE}"
echo "  output: ${OUTPUT_FOLDER}"
echo ""

# productionv2 ROOT is ~112MB and 4000 events ⇒ Analyse is the heavy step here.
# productionv3 is ~145MB/file. Measured wall time from the serial v3 batch's per-file logs:
# median ~10 min (min 1, max 12). 4h is ~20x headroom for a slow worker and queues far
# better than the original 12h request. Raise it again if jobs start hitting the limit.
jobsub_submit \
  --memory=4000MB \
  --expected-lifetime=4h \
  --disk=15GB \
  -G annie \
  --blacklist=Omaha,Swan,Wisconsin,SU-ITS,RAL \
  -f "${INPUT_PATH}/ToolAnalysis.tar.gz" \
  -f "${INPUT_PATH}/analysis_container.sh" \
  -f "${WCSIM_FILE}" \
  -f "${GENIE}/gntp.${RUN}.ghep.root" \
  -d OUTPUT "$OUTPUT_FOLDER" \
  file://"${INPUT_PATH}/run_analysis_job.sh" "${RUN}" "${TAG}"
