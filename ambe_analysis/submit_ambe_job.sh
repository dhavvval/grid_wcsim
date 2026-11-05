#!/bin/bash
# Submit ONE ambe grid job.
#   usage: sh submit_ambe_job.sh features <N>
#          sh submit_ambe_job.sh capture <run> <tag> <group>
# capture: `ambe mc capture` on row group <group> of <run> (capture_<run>.tar, staged by
# tar_ambe_env.py --capture-runs); shard parquets go to output/ambe_capture/<run>/.
#
# Runs the standalone Python pipeline (ambe mc process && ambe mc features) on
# ANNIEEvent_cc_neutrino_<N>.root, copies <N>__cluster_features.parquet back.
# jobsub wraps the job in the default fnal-wn-el9 container (AlmaLinux 9 /
# Python 3.9.25) — the same userspace the venv was built in. No ANNIE software,
# no nested singularity, no EB_BC_TA.
set -euo pipefail

MODE=$1
case "${MODE}" in
  features) RUN=$2 ;;
  capture)  CRUN=$2; TAG=$3; GROUP=$4 ;;
  *) echo "usage: submit_ambe_job.sh features <N> | capture <run> <tag> <group>" >&2; exit 2 ;;
esac

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "${REPO_ROOT}/config.sh"

# Keep jobsub cache/tmp OFF /nashome (home quota full) — same as genie_analysis.
export XDG_CACHE_HOME="${PNFS_SCRATCH}/Analysis_grid/.cache"
export TMPDIR="${PNFS_SCRATCH}/Analysis_grid/.tmp"
mkdir -p "${XDG_CACHE_HOME}" "${TMPDIR}"

# Staging area populated by tar_ambe_env.py
export INPUT_PATH="${PNFS_SCRATCH}/Analysis_grid/ambe_analysis/"

if [[ "${MODE}" == "capture" ]]; then
  JOB_INPUT="${INPUT_PATH}/capture_${CRUN}.tar"
  OUTPUT_FOLDER="${PNFS_PERSISTENT}/output/ambe_capture/${CRUN}/"
  ARGS="capture ${CRUN} ${TAG} ${GROUP}"
  RES="--memory=4000MB --expected-lifetime=6h --disk=6GB"
else
  # The ANNIEEvent ROOT inputs the feature jobs read (Stage-0 grid outputs).
  JOB_INPUT="${PNFS_PERSISTENT}/output/genie_wcsim_tank/gridtest/ANNIEEvent_cc_neutrino_${RUN}.root"
  # Output dir for the per-file feature parquets (the gather step concats these).
  OUTPUT_FOLDER="${PNFS_PERSISTENT}/output/ambe_features/"
  ARGS="features ${RUN}"
  # Env tarball + source + ROOT (~24MB) + unpacked venv on /srv; per-file OPTICS is minutes.
  RES="--memory=4000MB --expected-lifetime=4h --disk=12GB"
fi
mkdir -p "$OUTPUT_FOLDER"

if [[ ! -f "$JOB_INPUT" ]]; then
  echo "ERROR: input not found: $JOB_INPUT" >&2
  exit 1
fi

echo ""
echo "submitting ambe job: ${ARGS}"
echo "  input:  ${JOB_INPUT}"
echo "  output: ${OUTPUT_FOLDER}"
echo ""

# Default --singularity-image is fnal-wn-el9 (no flag needed); we rely on it.
jobsub_submit \
  ${RES} \
  -G annie \
  --blacklist=Omaha,Swan,Wisconsin,SU-ITS,RAL \
  -f "${INPUT_PATH}/ambe_env.tar.gz" \
  -f "${INPUT_PATH}/ambe_src.tar.gz" \
  -f "${INPUT_PATH}/ambe_container.sh" \
  -f "${JOB_INPUT}" \
  -d OUTPUT "$OUTPUT_FOLDER" \
  file://"${INPUT_PATH}/run_ambe_job.sh" ${ARGS}
