RUN=$1
BATCH=$2
SEED=$3

QE_tag="QE_1.50"

export SCRIPT_PATH=/exp/annie/app/users/dajana/grid_wcsim/AmBe_neutrons/
export INPUT_PATH=/pnfs/annie/scratch/users/dajana/WCSim_grid/AmBe_neutrons/
# the productionv3fix tank/world WCSim build; send.py checks its md5
WCSIM_TARBALL=/pnfs/annie/scratch/users/dajana/WCSim_grid/genie_samples/WCSim.tar.gz

if [ -z "${PRODUCTION_TAG}" ] || [ -z "${SEED}" ] || [ -z "${LIFETIME}" ]; then
    echo "ERROR: usage: PRODUCTION_TAG=<tag> LIFETIME=<e.g. 2h> sh submit_wcsim_job.sh <first>_<last> <label> <seed>" >&2
    exit 1
fi

echo ""
echo "submitting job ${BATCH} ${RUN} seed ${SEED} -> ${PRODUCTION_TAG}"
echo ""

OUTPUT_FOLDER=/pnfs/annie/persistent/users/dajana/AmBe_Neutron_ExpSpecturm_WCSim/${PRODUCTION_TAG}/${QE_tag}/${BATCH}/

# a missing -f input does not fail the submission, it just produces empty jobs,
# so check every worker input is actually staged on pnfs before submitting
for f in ${WCSIM_TARBALL} ${INPUT_PATH}/hold/${BATCH}/WCSim.mac ${INPUT_PATH}/wcsim_container.sh; do
    if [ ! -f "$f" ]; then
        echo "ERROR: missing grid input $f -- not submitting ${BATCH} ${RUN}" >&2
        exit 1
    fi
done

mkdir -p $OUTPUT_FOLDER

# wrapper script to submit your grid job
jobsub_submit --memory=2000MB --expected-lifetime=${LIFETIME} -G annie --disk=2GB --resource-provides=usage_model=OFFSITE --blacklist=Omaha,Swan,Wisconsin,SU-ITS,RAL -f ${WCSIM_TARBALL} -f ${INPUT_PATH}/hold/${BATCH}/WCSim.mac -f ${INPUT_PATH}/wcsim_container.sh -d OUTPUT $OUTPUT_FOLDER file://${SCRIPT_PATH}/run_job.sh ${RUN} ${BATCH} ${SEED}
