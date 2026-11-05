#!/bin/bash
# Submit ONE ambe feature-extraction grid job for file number N.
#   usage: sh submit_ambe_job.sh <N>
#
# Runs the standalone Python pipeline (ambe mc process && ambe mc features) on
# ANNIEEvent_cc_neutrino_<N>.root, copies <N>__cluster_features.parquet back.
# jobsub wraps the job in the default fnal-wn-el9 container (AlmaLinux 9 /
# Python 3.9.25) — the same userspace the venv was built in. No ANNIE software,
# no nested singularity, no EB_BC_TA.
set -euo pipefail

RUN=$1            # file number N

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "${REPO_ROOT}/config.sh"

# Keep jobsub cache/tmp OFF /nashome (home quota full) — same as genie_analysis.
export XDG_CACHE_HOME="${PNFS_SCRATCH}/Analysis_grid/.cache"
export TMPDIR="${PNFS_SCRATCH}/Analysis_grid/.tmp"
mkdir -p "${XDG_CACHE_HOME}" "${TMPDIR}"

# Staging area populated by tar_ambe_env.py
export INPUT_PATH="${PNFS_SCRATCH}/Analysis_grid/ambe_analysis/"

# The ANNIEEvent ROOT inputs the feature jobs read (Stage-0 grid outputs).
ROOT_DIR="${PNFS_PERSISTENT}/output/genie_wcsim_tank/gridtest"
ROOT_FILE="${ROOT_DIR}/ANNIEEvent_cc_neutrino_${RUN}.root"

# Output dir for the per-file feature parquets (the gather step concats these).
OUTPUT_FOLDER="${PNFS_PERSISTENT}/output/ambe_features/"
mkdir -p "$OUTPUT_FOLDER"

if [[ ! -f "$ROOT_FILE" ]]; then
  echo "ERROR: input not found: $ROOT_FILE" >&2
  exit 1
fi

echo ""
echo "submitting ambe feature job: N=${RUN}"
echo "  input:  ${ROOT_FILE}"
echo "  output: ${OUTPUT_FOLDER}"
echo ""

# Env tarball ~1.5GB + source + ROOT (~24MB) + unpacked venv (~3.2GB) on /srv.
# OPTICS is the heavy CPU step but per-file it's minutes. Give comfortable head-room.
# Default --singularity-image is fnal-wn-el9 (no flag needed); we rely on it.
jobsub_submit \
  --memory=4000MB \
  --expected-lifetime=4h \
  --disk=12GB \
  -G annie \
  --blacklist=Omaha,Swan,Wisconsin,SU-ITS,RAL \
  -f "${INPUT_PATH}/ambe_env.tar.gz" \
  -f "${INPUT_PATH}/ambe_src.tar.gz" \
  -f "${INPUT_PATH}/ambe_container.sh" \
  -f "${ROOT_FILE}" \
  -d OUTPUT "$OUTPUT_FOLDER" \
  file://"${INPUT_PATH}/run_ambe_job.sh" "${RUN}"
