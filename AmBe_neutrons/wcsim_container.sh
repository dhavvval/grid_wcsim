#!/bin/bash 
# James Minock 

# execute WCSim events on the grid

PART_NAME=$1
LOGFILE=/srv/logfile_${PART_NAME}_${2:-nojobid}.txt

# logfile
touch ${LOGFILE} 
echo "pwd:" >> ${LOGFILE}
pwd >> ${LOGFILE}
echo "" >> ${LOGFILE}

echo "sourcing script:" >> ${LOGFILE}
echo "" >> ${LOGFILE}

# source setup script
source sourceme >> ${LOGFILE}
chmod +x WCSim
# add cwd so libWCSimRoot.so from the extracted tar is found (pnfs not mounted in container)
export LD_LIBRARY_PATH=$(pwd):$LD_LIBRARY_PATH

echo "" >> ${LOGFILE}

echo "running WCSim..." >> ${LOGFILE}

# Run the toolchain, and output verbose to log file (stderr captured too)
./WCSim WCSim.mac >> ${LOGFILE} 2>&1

echo "" >> ${LOGFILE}
echo "-----------------------------------------" >> ${LOGFILE}
echo "Finished!" >> ${LOGFILE}

# log files
echo "" >> ${LOGFILE}
echo "WCSim directory contents:" >> ${LOGFILE}
ls -lrth >> ${LOGFILE}
echo "" >> ${LOGFILE}

# AmBe fires a single beamOn N — WCSim produces one file (wcsim_0.root), no hadd needed
cp wcsim_0.root /srv/wcsim_${PART_NAME}.root
cp wcsim_lappd_0.root /srv/wcsim_lappd_${PART_NAME}.root

# make sure any output files you want to keep are put in /srv or any subdirectory of /srv 

### END ###
