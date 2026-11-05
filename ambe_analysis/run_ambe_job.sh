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

PART_NAME=$1            # file number N

DUMMY=${CONDOR_DIR_OUTPUT}/${JOBSUBJOBID}_dummy_output
touch "${DUMMY}"
echo "ambe feature job ${PART_NAME}" >> "${DUMMY}"
start_time=$(date +%s)
echo "started: $(date)" >> "${DUMMY}"

# --- stage inputs onto the worker scratch (use the job's working dir) ---
# ifdh copies from $CONDOR_DIR_INPUT (the -f files) into the cwd.
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/ambe_env.tar.gz .
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/ambe_src.tar.gz .
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/ambe_container.sh .
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/ANNIEEvent_cc_neutrino_${PART_NAME}.root .

echo "cwd: $(pwd)" >> "${DUMMY}"
ls -v >> "${DUMMY}"

# --- run the pipeline ---
# ifdh cp strips the exec bit (same gotcha as genie_analysis), so invoke via bash.
bash ambe_container.sh "${PART_NAME}" >> "${DUMMY}" 2>&1
rc=$?
echo "ambe_container.sh exit code: ${rc}" >> "${DUMMY}"

# --- copy the per-file feature parquet back ---
OUT_FEAT="ambe_${PART_NAME}__cluster_features.parquet"
if [[ -f "${OUT_FEAT}" ]]; then
  ${JSB_TMP}/ifdh.sh cp -D "${OUT_FEAT}" $CONDOR_DIR_OUTPUT
  echo "copied back: ${OUT_FEAT}" >> "${DUMMY}"
else
  echo "ERROR: ${OUT_FEAT} not produced" >> "${DUMMY}"
fi
# Always ship the per-file log for debugging.
${JSB_TMP}/ifdh.sh cp -D "ambe_log_${PART_NAME}.txt" $CONDOR_DIR_OUTPUT 2>/dev/null

echo "" >> "${DUMMY}"
echo "output dir contents:" >> "${DUMMY}"
ls $CONDOR_DIR_OUTPUT >> "${DUMMY}"

end_time=$(date +%s)
echo "ended: $(date)  duration(s): $((end_time - start_time))" >> "${DUMMY}"
### END ###
