#!/bin/bash
# Worker-node entry point for an AmBe MC toolchain job.
# job name is: AmBe_MC_<label>_sub<NNN>

cat <<EOF
condor   dir: $CONDOR_DIR_INPUT
process   id: $PROCESS
output   dir: $CONDOR_DIR_OUTPUT
EOF

HOSTNAME=$(hostname -f)

JOB_TAG=$1
shift

# Legacy: one positional PMT mask. New: named key=value pairs; tarball= and ta= are
# used here, everything (incl. mask=) is passed on to run_container_job.sh.
PMT_MASK=""
TA_folder=EB_BC_TA
TARBALL=AmBeToolAnalysis_grid.tar.gz
PASS=()
for a in "$@"; do
    case "$a" in
        tarball=*) TARBALL=${a#tarball=} ;;
        ta=*)      TA_folder=${a#ta=}; PASS+=("$a") ;;
        mask=*)    PMT_MASK=${a#mask=}; PASS+=("$a") ;;
        *=*)       PASS+=("$a") ;;
        *)         PMT_MASK=$a; PASS+=("mask=$a") ;;
    esac
done

LOG=${CONDOR_DIR_OUTPUT}/${JOB_TAG}_${JOBSUBJOBID}_job.log
touch ${LOG}
echo "job tag: ${JOB_TAG}"     >> ${LOG}
echo "host:    ${HOSTNAME}"    >> ${LOG}
echo "started: $(date)"        >> ${LOG}
start_time=$(date +%s)
echo ""                        >> ${LOG}

echo "Files present in CONDOR_DIR_INPUT:" >> ${LOG}
ls -lrth $CONDOR_DIR_INPUT     >> ${LOG}
echo ""                        >> ${LOG}

cd /srv

# Copy inputs onto the worker node
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/wcsim_*.root .
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/manifest_*.txt .
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/config_AmBe.py .
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/run_container_job.sh .
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/${TARBALL} .

echo "Sleeping 30s to let the transfers land..." >> ${LOG}
sleep 30

tar -xzf ${TARBALL}
rm -f ${TARBALL}

N_WCSIM=$(ls /srv/wcsim_*.root 2>/dev/null | grep -vc lappd)
echo "*** ${N_WCSIM} physics wcsim files staged ***" >> ${LOG}
ls -v /srv/wcsim_*.root >> ${LOG}
echo "" >> ${LOG}
echo "manifest:" >> ${LOG}
cat /srv/manifest_*.txt >> ${LOG}
echo "" >> ${LOG}

# Confirm the bind mount by looking for the one image we need, rather than
# dumping all ~200 entries of /cvmfs/singularity into every job log.
echo "anniesoft image visible on cvmfs:" >> ${LOG}
ls -d /cvmfs/singularity.opensciencegrid.org/anniesoft/toolanalysis:latest >> ${LOG} 2>&1

# ifdh cp strips the exec bit -- always invoke worker scripts via `bash`.
# Pass JOBSUBJOBID through: the container logfile name has to be unique per
# submission or dCache's no-overwrite rule silently keeps the FIRST attempt's
# log and you end up reading a stale failure next to fresh, healthy ntuples.
singularity exec -B/srv:/srv \
    /cvmfs/singularity.opensciencegrid.org/anniesoft/toolanalysis:latest/ \
    bash /srv/run_container_job.sh ${JOB_TAG} ${JOBSUBJOBID} "${PASS[@]}"

# ------ run_container_job.sh has now run inside singularity ------ #

echo "Moving output files to CONDOR_DIR_OUTPUT..." >> ${LOG}
${JSB_TMP}/ifdh.sh cp -D /srv/logfile_*.txt $CONDOR_DIR_OUTPUT
${JSB_TMP}/ifdh.sh cp -D /srv/ANNIEEvent_MC_AmBe_*.root $CONDOR_DIR_OUTPUT

echo "" >> ${LOG}
echo "Output dir contents:" >> ${LOG}
ls -lrth $CONDOR_DIR_OUTPUT >> ${LOG}

echo "" >> ${LOG}
echo "Cleaning up..." >> ${LOG}
rm -f /srv/*.root /srv/*.txt /srv/*.sh /srv/*.py
rm -rf /srv/${TA_folder}/

echo "" >> ${LOG}
echo "Leftovers in /srv:" >> ${LOG}
ls -v /srv >> ${LOG}

end_time=$(date +%s)
echo "" >> ${LOG}
echo "ended: $(date)" >> ${LOG}
echo "duration (s): $((end_time - start_time))" >> ${LOG}

### END ###
