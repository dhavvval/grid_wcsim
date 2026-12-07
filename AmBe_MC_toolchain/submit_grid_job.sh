#!/bin/bash
# jobsub wrapper for one AmBe MC toolchain job.
# Called by main.py, which sets PROCESSED_FILES_PATH and OUTPUT_FOLDER.

JOB_TAG=$1

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "${REPO_ROOT}/config.sh"

# Chain selection from main.py --chain (defaults = the parametric chain and its staged files).
STAGE_SUBDIR=${STAGE_SUBDIR:-AmBe_MC_toolchain}
TARBALL=${TARBALL:-AmBeToolAnalysis_grid.tar.gz}
export INPUT_PATH="${PNFS_SCRATCH}/WCSim_grid/${STAGE_SUBDIR}"

# Named worker arguments only when a chain sets them, so a default submission still matches
# the worker scripts already staged for the parametric productions.
if [ -n "${TA_FOLDER:-}" ]; then
    WORKER_ARGS="mask=${PMT_MASK} tarball=${TARBALL} ta=${TA_FOLDER} chain=${TOOLCHAIN} cfgdir=${CONFIG_DIR}"
    [ -n "${OVERLAY:-}" ] && WORKER_ARGS="${WORKER_ARGS} overlay=${OVERLAY}"
else
    WORKER_ARGS="${PMT_MASK}"
fi

if [ -z "$OUTPUT_FOLDER" ]; then
    echo "ERROR: OUTPUT_FOLDER not set (submit via main.py)"
    exit 1
fi
mkdir -p "$OUTPUT_FOLDER"

# jobsub's cache must stay off /nashome (home quota is full) AND off pnfs: dCache is
# write-once, so htgettoken's keycache rewrite fails or hangs (genie_analysis/submit_analysis_job.sh).
export XDG_CACHE_HOME="${EXP_BASE}/.cache"
export TMPDIR="${EXP_BASE}/.tmp"
mkdir -p "$XDG_CACHE_HOME" "$TMPDIR"

# Attach the wcsim files, their lappd companions and the manifest.
IFS=':' read -ra FILES <<< "$PROCESSED_FILES_PATH"
PART_FILES=""
for FILE in "${FILES[@]}"; do
    if [[ -f "$FILE" ]]; then
        PART_FILES="$PART_FILES -f $FILE"
    else
        echo "[WARNING] file not found, not attaching: $FILE"
    fi
done

# ~26 s/file measured, 50 files/job => ~25 min; 6h leaves generous headroom for
# a slow worker plus the ifdh transfers at both ends.
jobsub_submit \
    --memory=2500MB \
    --expected-lifetime=6h \
    --disk=10GB \
    -G annie \
    --blacklist=Omaha,Swan,Wisconsin,RAL,UChicago \
    $PART_FILES \
    -f ${INPUT_PATH}/run_container_job.sh \
    -f ${INPUT_PATH}/config_AmBe.py \
    -f ${INPUT_PATH}/${TARBALL} \
    -d OUTPUT "$OUTPUT_FOLDER" \
    file://${INPUT_PATH}/grid_job.sh AmBe_MC_${JOB_TAG} ${WORKER_ARGS}

echo "job name is: AmBe_MC_${JOB_TAG}"
echo ""
