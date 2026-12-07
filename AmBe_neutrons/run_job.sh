#!/bin/bash 
# From James Minock 

# submit WCSim jobs

cat <<EOF
condor   dir: $CONDOR_DIR_INPUT 
process   id: $PROCESS 
output   dir: $CONDOR_DIR_OUTPUT 
EOF

HOSTNAME=$(hostname -f) 
GRIDUSER="dajana"            

# Arguments passed through job submission
PART_NAME=$1
SEED=$3
VEC=$4

# Create a dummy log file in the output directory
DUMMY_OUTPUT_FILE=${CONDOR_DIR_OUTPUT}/${JOBSUBJOBID}_dummy_output 
touch ${DUMMY_OUTPUT_FILE} 

# Copy datafiles from $CONDOR_INPUT onto worker node (/srv)
${JSB_TMP}/ifdh.sh cp -D $CONDOR_DIR_INPUT/WCSim.tar.gz . 

# un-tar TA
tar -xzf WCSim.tar.gz
rm WCSim.tar.gz

cd WCSim/build

# the tarball carries the CCinc beam macro; this label's AmBe macro replaces it
cp -f $CONDOR_DIR_INPUT/WCSim.mac WCSim.mac
echo "md5 of WCSim and WCSim.mac:" >> ${DUMMY_OUTPUT_FILE}
md5sum WCSim WCSim.mac >> ${DUMMY_OUTPUT_FILE}
echo "" >> ${DUMMY_OUTPUT_FILE}

# muon tagger sample: this job's nuance vectors, read by the macro as muons.vec
if [ -n "${VEC}" ]; then
    if [ ! -f $CONDOR_DIR_INPUT/${VEC} ]; then echo "ERROR: missing ${VEC}" >> ${DUMMY_OUTPUT_FILE}; exit 1; fi
    cp -f $CONDOR_DIR_INPUT/${VEC} muons.vec
    echo "muons.vec from ${VEC}:" >> ${DUMMY_OUTPUT_FILE}
    md5sum muons.vec >> ${DUMMY_OUTPUT_FILE}
    echo "" >> ${DUMMY_OUTPUT_FILE}
fi

echo "current directory:" >> ${DUMMY_OUTPUT_FILE}
pwd >> ${DUMMY_OUTPUT_FILE}
echo "" >> ${DUMMY_OUTPUT_FILE}
echo "contents of directory:" >> ${DUMMY_OUTPUT_FILE}
ls -v >> ${DUMMY_OUTPUT_FILE}
echo "" >> ${DUMMY_OUTPUT_FILE}

echo "WCSim.mac contents:" >> ${DUMMY_OUTPUT_FILE}
echo "-------------------" >> ${DUMMY_OUTPUT_FILE}
cat WCSim.mac >> ${DUMMY_OUTPUT_FILE}
echo "" >> ${DUMMY_OUTPUT_FILE}

# per-job seed from send.py
echo "random seed:" >> ${DUMMY_OUTPUT_FILE}
if [ -z "${SEED}" ]; then echo "ERROR: no seed passed" >> ${DUMMY_OUTPUT_FILE}; exit 1; fi
a=${SEED}
b="/WCSim/random/seed"
echo "$b $a" >> macros/setRandomParameters.mac
echo "$b $a" >> ${DUMMY_OUTPUT_FILE}
echo "" >> ${DUMMY_OUTPUT_FILE}
echo "macros:" >> ${DUMMY_OUTPUT_FILE}
ls macros/ >> ${DUMMY_OUTPUT_FILE}
echo "" >> ${DUMMY_OUTPUT_FILE}
echo "contents of setRandomParameters.mac" >> ${DUMMY_OUTPUT_FILE}
echo "" >> ${DUMMY_OUTPUT_FILE}
cat macros/setRandomParameters.mac >> ${DUMMY_OUTPUT_FILE}
echo "" >> ${DUMMY_OUTPUT_FILE}

# Tuning macro
echo "tuning_parameters.mac:" >> ${DUMMY_OUTPUT_FILE}
echo "----------------------" >> ${DUMMY_OUTPUT_FILE}
cat macros/tuning_parameters.mac >> ${DUMMY_OUTPUT_FILE}
echo "" >> ${DUMMY_OUTPUT_FILE}


echo "Make sure singularity is bind mounting correctly (ls /cvmfs/singularity)" >> ${DUMMY_OUTPUT_FILE}
ls /cvmfs/singularity.opensciencegrid.org >> ${DUMMY_OUTPUT_FILE}
echo "" >> ${DUMMY_OUTPUT_FILE}

# Setup singularity container 
singularity exec -B/srv:/srv /cvmfs/singularity.opensciencegrid.org/anniesoft/wcsim\:latest/ $CONDOR_DIR_INPUT/wcsim_container.sh $PART_NAME ${JOBSUBJOBID}


# cleanup and move files to $CONDOR_OUTPUT after leaving singularity environment
echo "Moving the output files to CONDOR OUTPUT..." >> ${DUMMY_OUTPUT_FILE} 
${JSB_TMP}/ifdh.sh cp -D /srv/logfile* $CONDOR_DIR_OUTPUT         # log files
${JSB_TMP}/ifdh.sh cp -D /srv/wcsim_${PART_NAME}.root $CONDOR_DIR_OUTPUT
${JSB_TMP}/ifdh.sh cp -D /srv/wcsim_lappd_${PART_NAME}.root $CONDOR_DIR_OUTPUT

echo "" >> ${DUMMY_OUTPUT_FILE} 
echo "Input:" >> ${DUMMY_OUTPUT_FILE} 
ls $CONDOR_DIR_INPUT >> ${DUMMY_OUTPUT_FILE} 
echo "" >> ${DUMMY_OUTPUT_FILE} 
echo "Output:" >> ${DUMMY_OUTPUT_FILE} 
ls $CONDOR_DIR_OUTPUT >> ${DUMMY_OUTPUT_FILE} 

echo "" >> ${DUMMY_OUTPUT_FILE} 
echo "Cleaning up..." >> ${DUMMY_OUTPUT_FILE} 
echo "srv directory:" >> ${DUMMY_OUTPUT_FILE} 
ls -v /srv >> ${DUMMY_OUTPUT_FILE} 

# make sure to clean up the files left on the worker node
rm -rf /srv/WCSim
rm /srv/*.txt
rm /srv/*.root

echo "" >> ${DUMMY_OUTPUT_FILE}
echo "remaining contents:" >> ${DUMMY_OUTPUT_FILE}
ls -v /srv >> ${DUMMY_OUTPUT_FILE}

### END ###
