RUN=$1
BATCH=$2
SEED=$3

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "${REPO_ROOT}/config.sh"

# send_Michels.py --tuning-point overrides INPUT_PATH, WCSIM_TARBALL, OUTPUT_FOLDER, LIFETIME and passes a SEED
export INPUT_PATH=${INPUT_PATH:-"${PNFS_SCRATCH}/WCSim_grid/dirt_muons/"}
WCSIM_TARBALL=${WCSIM_TARBALL:-${INPUT_PATH}/WCSim.tar.gz}
LIFETIME=${LIFETIME:-6h}

echo ""
echo "submitting job..."
echo ""

OUTPUT_FOLDER=${OUTPUT_FOLDER:-"${PNFS_PERSISTENT}/output/dirt_muons/${BATCH}"}

# a missing -f input does not fail the submission, it only produces empty jobs
for f in ${WCSIM_TARBALL} ${INPUT_PATH}/wcsim_container.sh ${INPUT_PATH}/run_job.sh ${INPUT_PATH}/submit/${RUN}/WCSim.mac; do
    if [ ! -f "$f" ]; then
        echo "ERROR: missing grid input $f -- not submitting ${RUN}" >&2
        exit 1
    fi
done

mkdir -p $OUTPUT_FOLDER                                                 

# wrapper script to submit your grid job
jobsub_submit --memory=2000MB --expected-lifetime=${LIFETIME} -G annie --disk=3GB --resource-provides=usage_model=OFFSITE --blacklist=Omaha,Swan,Wisconsin,SU-ITS,RAL,UChicago -f ${WCSIM_TARBALL} -f ${INPUT_PATH}/wcsim_container.sh -f ${INPUT_PATH}/submit/${RUN}/WCSim.mac -d OUTPUT $OUTPUT_FOLDER file://${INPUT_PATH}/run_job.sh ${RUN} ${BATCH} ${SEED}

