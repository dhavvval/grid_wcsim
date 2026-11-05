#!/bin/bash
# Grid job entry point — runs on the worker node.
# jobsub_lite has ALREADY wrapped this in the default fnal-wn-el9 container
# (AlmaLinux 9 / Python 3.9.25), which matches the env the venv was built in.
# So we do NOT write our own `singularity exec` — AmBeNeutronsAnalysis is
# standalone scientific Python and needs no ANNIE software.
#
# Mirrors genie_analysis/run_analysis_job.sh, minus the container nesting.

cat <<EOF
condor   dir: $CONDOR_DIR_INPUT
process   id: $PROCESS
output   dir: $CONDOR_DIR_OUTPUT
EOF

MODE=$1                 # features <N> | capture <run> <tag> <group>
case "${MODE}" in
  features) PART_NAME=$2 ;;
  capture)  RUN=$2; TAG=$3; GROUP=$4; PART_NAME="${RUN}_${TAG}_g${GROUP}" ;;
  *) echo "usage: run_ambe_job.sh features <N> | capture <run> <tag> <group>"; exit 2 ;;
esac

DUMMY=${CONDOR_DIR_OUTPUT}/${JOBSUBJOBID}_dummy_output
touch "${DUMMY}"
echo "ambe ${MODE} job ${PART_NAME}" >> "${DUMMY}"
start_time=$(date +%s)
echo "started: $(date)" >> "${DUMMY}"

# --- stage inputs onto the worker scratch (use the job's working dir) ---
# ifdh copies from $CONDOR_DIR_INPUT (the -f files) into the cwd.
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/ambe_env.tar.gz .
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/ambe_src.tar.gz .
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/ambe_container.sh .
if [[ "${MODE}" == "features" ]]; then
  ${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/ANNIEEvent_cc_neutrino_${PART_NAME}.root .
else
  ${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/capture_${RUN}.tar .
fi

echo "cwd: $(pwd)" >> "${DUMMY}"
ls -v >> "${DUMMY}"

# --- run the pipeline ---
# ifdh cp strips the exec bit (same gotcha as genie_analysis), so invoke via bash.
bash ambe_container.sh "$@" >> "${DUMMY}" 2>&1
rc=$?
echo "ambe_container.sh exit code: ${rc}" >> "${DUMMY}"

# --- copy the per-file outputs back ---
if [[ "${MODE}" == "features" ]]; then
  OUTS="ambe_${PART_NAME}__cluster_features.parquet"
else
  OUTS=$(ls ${RUN}__truth_*__${TAG}_all_g${GROUP}_plurality.parquet ${RUN}__capture_truth_*__${TAG}_${GROUP}.parquet 2>/dev/null)
fi
for OUT in ${OUTS}; do
  if [[ -f "${OUT}" ]]; then
    ${JSB_TMP}/ifdh.sh cp -D "${OUT}" $CONDOR_DIR_OUTPUT
    echo "copied back: ${OUT}" >> "${DUMMY}"
  else
    echo "ERROR: ${OUT} not produced" >> "${DUMMY}"
  fi
done
[[ -z "${OUTS}" ]] && echo "ERROR: no outputs produced" >> "${DUMMY}"
# Always ship the per-file log for debugging.
${JSB_TMP}/ifdh.sh cp -D "ambe_log_${PART_NAME}.txt" $CONDOR_DIR_OUTPUT 2>/dev/null

echo "" >> "${DUMMY}"
echo "output dir contents:" >> "${DUMMY}"
ls $CONDOR_DIR_OUTPUT >> "${DUMMY}"

end_time=$(date +%s)
echo "ended: $(date)  duration(s): $((end_time - start_time))" >> "${DUMMY}"
### END ###
