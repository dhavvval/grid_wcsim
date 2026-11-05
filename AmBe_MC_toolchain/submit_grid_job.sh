#!/bin/bash
# jobsub wrapper for one AmBe MC toolchain job.
# Called by main.py, which sets PROCESSED_FILES_PATH and OUTPUT_FOLDER.

JOB_TAG=$1

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "${REPO_ROOT}/config.sh"

export INPUT_PATH="${PNFS_SCRATCH}/WCSim_grid/AmBe_MC_toolchain"

if [ -z "$OUTPUT_FOLDER" ]; then
    echo "ERROR: OUTPUT_FOLDER not set (submit via main.py)"
    exit 1
fi
mkdir -p "$OUTPUT_FOLDER"

# jobsub's cache must stay off /nashome -- the home quota there is full and a
# full cache dir makes the submission fail with an unrelated-looking error.
export XDG_CACHE_HOME="${PNFS_SCRATCH}/.cache"
export TMPDIR="${PNFS_SCRATCH}/.tmp"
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
    --resource-provides=usage_model=OFFSITE \
    --blacklist=Omaha,Swan,Wisconsin,RAL \
    $PART_FILES \
    -f ${INPUT_PATH}/run_container_job.sh \
    -f ${INPUT_PATH}/config_AmBe.py \
    -f ${INPUT_PATH}/AmBeToolAnalysis_grid.tar.gz \
    -d OUTPUT "$OUTPUT_FOLDER" \
    file://${INPUT_PATH}/grid_job.sh AmBe_MC_${JOB_TAG}

echo "job name is: AmBe_MC_${JOB_TAG}"
echo ""
