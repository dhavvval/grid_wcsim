#!/bin/bash
# Runs INSIDE the anniesoft/toolanalysis singularity container.
# Loops over every file in the manifest, running the AmBe toolchain once each.

JOB_TAG=$1
JOB_ID=${2:-nojobid}   # unique per submission -- see grid_job.sh
shift; [ $# -gt 0 ] && shift

# Remaining arguments: either the legacy positional PMT mask, or named key=value
# pairs (mask=, ta=, chain=, cfgdir=, overlay=) so an empty mask cannot shift the others.
PMT_MASK=""            # empty = keep LoadWCSimConfig PMTMask
OVERLAY=""             # pass-2 chain: DummyTriggerHitsOverlay OverlayFile
TA_folder=EB_BC_TA
TOOLCHAIN=configfiles/BeamClusterAnalysisMC/ToolChainConfig_AmBe
CFG_DIR=configfiles/BeamClusterAnalysisMC
for a in "$@"; do
    case "$a" in
        mask=*)   PMT_MASK=${a#mask=} ;;
        ta=*)     TA_folder=${a#ta=} ;;
        chain=*)  TOOLCHAIN=${a#chain=} ;;
        cfgdir=*) CFG_DIR=${a#cfgdir=} ;;
        overlay=*) OVERLAY=${a#overlay=} ;;
        *)        PMT_MASK=$a ;;
    esac
done

LOGFILE=/srv/logfile_${JOB_TAG}_${JOB_ID}.txt
touch ${LOGFILE}

MANIFEST=$(ls /srv/manifest_*.txt 2>/dev/null | head -1)
if [ -z "$MANIFEST" ]; then
    echo "FATAL: no manifest found in /srv" >> ${LOGFILE}
    exit 1
fi

cd /srv/${TA_folder}/
source Setup.sh

# EB_BC_TA links against libWCSimRoot.so but does not contain it -- on the login
# node the library is only found because /exp/.../WCSim/WCSim is prepended to
# LD_LIBRARY_PATH by hand, and workers have no /exp mount. tarball_create_script.py
# ships the library here. Without this line BackTracker loses DirectParentID and
# the ancestry comes back ~92% untraced WITHOUT failing the job -- so verify it.
export LD_LIBRARY_PATH=/srv/${TA_folder}/WCSimLib:$LD_LIBRARY_PATH

echo "=== libWCSimRoot resolution ===" >> ${LOGFILE}
ldd ./Analyse | grep -i wcsim >> ${LOGFILE} 2>&1
if ldd ./Analyse | grep -i wcsim | grep -q "not found"; then
    echo "FATAL: libWCSimRoot.so not found -- refusing to produce untraced ancestry" >> ${LOGFILE}
    exit 1
fi
echo "" >> ${LOGFILE}

N_OK=0
N_FAIL=0

while read -r RUN FILE_INDEX FILE_RANGE PHYSICS LAPPD OUTNAME; do
    [ -z "$RUN" ] && continue

    echo "==================================================" >> ${LOGFILE}
    echo "run=${RUN} file_index=${FILE_INDEX} range=${FILE_RANGE}" >> ${LOGFILE}
    echo "  in:  ${PHYSICS}"                                   >> ${LOGFILE}
    echo "  out: ${OUTNAME}"                                   >> ${LOGFILE}

    # LoadWCSim.cpp:543 hardcodes the prefix "wcsim_0." and parses <run>.<subrun>
    # out of the filename with std::stoi. The AmBe production names its files
    # wcsim_<first>_<last>.root, which contains no "wcsim_0." -- stoi then throws
    # on EVERY event and the whole chain produces an empty tree. Present the file
    # under a name the parser accepts; this is also how the port/z label and the
    # file index reach the tree, via runNumber.
    #
    # The <subrun> component only has to make the parse succeed and keep the
    # staged name unique -- it does NOT reach the tree (ANNIEEventTreeMaker reads
    # "SubRunNumber" while LoadWCSim sets "SubrunNumber", so subrunNumber is
    # always 0). RUN already carries label*1000 + file_index. See README.
    STAGED=/srv/wcsim_0.${RUN}.${FILE_INDEX}.root
    STAGED_LAPPD=/srv/wcsim_lappd_0.${RUN}.${FILE_INDEX}.root
    ln -sf /srv/${PHYSICS} ${STAGED}
    ln -sf /srv/${LAPPD}   ${STAGED_LAPPD}

    python3 /srv/config_AmBe.py --config-dir ${CFG_DIR} ${OVERLAY:+--overlay ${OVERLAY}} ${STAGED} ${STAGED_LAPPD} /srv/${OUTNAME} ${PMT_MASK} >> ${LOGFILE} 2>&1
    if [ $? -ne 0 ]; then
        echo "  SKIPPED: config_AmBe.py failed" >> ${LOGFILE}
        N_FAIL=$((N_FAIL+1))
        continue
    fi

    ./Analyse ${TOOLCHAIN} >> ${LOGFILE} 2>&1

    if [ -f /srv/${OUTNAME} ]; then
        echo "  OK ($(stat -c%s /srv/${OUTNAME}) bytes)" >> ${LOGFILE}
        N_OK=$((N_OK+1))
    else
        echo "  FAILED: no output produced" >> ${LOGFILE}
        N_FAIL=$((N_FAIL+1))
    fi

    rm -f ${STAGED} ${STAGED_LAPPD}

done < ${MANIFEST}

echo "" >> ${LOGFILE}
echo "**************************************************" >> ${LOGFILE}
echo "produced ${N_OK} outputs, ${N_FAIL} failures"        >> ${LOGFILE}
echo "**************************************************" >> ${LOGFILE}

# Anything to keep must end up in /srv (or a subdirectory) -- grid_job.sh
# collects /srv/ANNIEEvent_MC_AmBe_*.root after singularity exits.

### END ###
