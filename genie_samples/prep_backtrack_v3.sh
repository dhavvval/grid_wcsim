#!/bin/bash
# Stage the save-on-demand WCSim build for grid submission (productionv3).
#
# Why this script exists: the grid job runs `cd WCSim/build && ./WCSim WCSim.mac`, and
# build/macros/primaries_directory.mac must use RELATIVE globs (./gntp.*.ghep.root) because
# the worker container is bind-mounted -B/srv:/srv only -- /pnfs is not visible inside it.
# But local A/B running needs the ABSOLUTE /pnfs paths. So the macro is swapped to grid mode,
# tarred, and swapped back, with the tarball's copy verified before the swap-back is trusted.
#
# Run once before send.py / submit_wcsim_job.sh. Re-runnable. Always re-tars: this script's job is
# to publish whatever is in the build dir right now, so it never tries to guess whether a re-tar
# is needed. Run it when you change WCSim; skip it when you have not.
#
# The tarball is THE BUILD AND NOTHING ELSE. Per-job settings -- which GENIE volume, how many
# entries to read, what grid resources to ask for -- are arguments to submit_wcsim_job.sh, not
# properties of this archive. That is why one tarball serves both the tank and world samples:
# they differ only in input files and /run/beamOn, and run_job.sh sets beamOn on the worker.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "${REPO_ROOT}/config.sh"

BUILD="${WCSIM_LOC}/WCSim/build"
MAC="${BUILD}/macros/primaries_directory.mac"
LOCAL_BACKUP="${MAC}.localmode"
STAGE_TMP=""

fail() { echo "FAIL: $*" >&2; exit 1; }

# If we die anywhere between the grid-mode swap and the restore, put the local-mode macro back --
# otherwise the next local A/B run silently reads ./gntp.*.ghep.root from the build dir and finds
# no primaries. Step 5 removes the backup on success, making this a no-op.
cleanup() {
  rc=$?
  if [ -f "${LOCAL_BACKUP}" ]; then
    mv -f "${LOCAL_BACKUP}" "${MAC}"
    echo "cleanup: restored ${MAC} to local absolute-path mode" >&2
  fi
  if [ -n "${STAGE_TMP}" ] && [ -d "${STAGE_TMP}" ]; then
    rm -rf "${STAGE_TMP}"
  fi
  exit $rc
}
trap cleanup EXIT

# --tuning-point NAME QERATIO ANGULAR_CE [--stage]: the MC-tuning build (worktree WCSim/WCSim-tuning, build
# WCSim/build-tuning) for grid_wcsim/AmBe_neutrons/send.py --tuning-point. One tarball per scan point; only
# macros/tuning_parameters.mac differs (QEratio = QEratioWB = QERATIO, PMTAngularCE, PMTCheckOverlaps 0, PMTtilt 0).
# Tagger stays out (IncludeAmBeTagger not set). Output TUNE_OUT/NAME/WCSim.tar.gz (+ .md5, PROVENANCE.json).
if [ "${1:-}" = "--tuning-point" ]; then
  NAME="${2:?point name}"; QER="${3:?QEratio}"; ACE="${4:?angular CE 0/1}"
  TUNE_OUT="${TUNE_OUT:-/exp/annie/data/users/dajana/mc-tuning/tarballs}/${NAME}"
  TUNE_PNFS="${PNFS_SCRATCH}/WCSim_grid/mctune/${NAME}"
  TSRC="${WCSIM_LOC}/WCSim/WCSim-tuning"; TBLD="${WCSIM_LOC}/WCSim/build-tuning"
  echo "=== tuning-point ${NAME} 1. preflight ==="
  [ -x "${TBLD}/WCSim" ] || fail "no WCSim executable at ${TBLD}/WCSim"
  for s in PMTAngularCE PMTCheckOverlaps PMTwiseQEFile; do grep -aq "/WCSim/tuning/${s}" "${TBLD}/WCSim" || fail "${TBLD}/WCSim has no /WCSim/tuning/${s} -- rebuild"; done
  for f in libWCSimRoot.so libWCSimRoot_rdict.pcm pulsecharacteristics.root macros/tuning_parameters.mac macros/jobOptions.mac; do
    [ -f "${TBLD}/${f}" ] || fail "missing ${TBLD}/${f}"; done
  for f in libWCSimRoot.so WCSimRootDict_rdict.pcm; do [ -f "${TSRC}/${f}" ] || fail "missing ${TSRC}/${f}"; done
  for f in libWCSimRoot.so libWCSimRoot_rdict.pcm; do
    if grep -aq "__cxx11" "${TBLD}/${f}"; then fail "${TBLD}/${f} is the ToolAnalysis-side (ROOT 6.24) build"; fi; done
  if grep -qE '^[[:space:]]*/WCSim/AmBe/IncludeAmBeTagger[[:space:]]+true' "${TBLD}/macros/jobOptions.mac"; then fail "tagger is on in jobOptions.mac"; fi
  case "${ACE}" in 0|1) ;; *) fail "ANGULAR_CE must be 0 or 1";; esac
  STAGE_TMP="$(mktemp -d)"; P="${STAGE_TMP}/pt/WCSim/build"; mkdir -p "${P}/macros" "${STAGE_TMP}/prov/WCSim" "${TUNE_OUT}"
  cp "${WCSIM_LOC}/WCSim/build/sourceme" "${P}/sourceme"
  grep -q '_WCSIM_BUILD' "${P}/sourceme" || fail "sourceme does not point at the tarball's own build"
  cp "${REPO_ROOT}/AmBe_neutrons/AmBe_spectrum.dat" "${P}/AmBe_spectrum.dat"
  TP="${P}/macros/tuning_parameters.mac"; cp "${TBLD}/macros/tuning_parameters.mac" "${TP}"
  sed -i -E "s|^/WCSim/tuning/QEratio[[:space:]].*|/WCSim/tuning/QEratio ${QER}\t\t# tuning point ${NAME}|; s|^/WCSim/tuning/QEratioWB[[:space:]].*|/WCSim/tuning/QEratioWB ${QER}\t\t# unused in WCSimWCSD (commented out); kept = QEratio|; s|^/WCSim/tuning/PMTAngularCE[[:space:]].*|/WCSim/tuning/PMTAngularCE ${ACE}|" "${TP}"
  for pat in "^/WCSim/tuning/QEratio[[:space:]]+${QER}([[:space:]]|$)" "^/WCSim/tuning/QEratioWB[[:space:]]+${QER}([[:space:]]|$)" "^/WCSim/tuning/PMTAngularCE[[:space:]]+${ACE}([[:space:]]|$)" \
             '^/WCSim/tuning/PMTCheckOverlaps[[:space:]]+0([[:space:]]|$)' '^/WCSim/tuning/PMTtilt[[:space:]]+0([[:space:]]|$)' '^/WCSim/tuning/PMTwiseQE[[:space:]]+0([[:space:]]|$)'; do
    [ "$(grep -cE "${pat}" "${TP}")" = "1" ] || fail "tuning_parameters.mac needs exactly one line matching ${pat}"
  done
  echo "  ok: WCSim $(md5sum "${TBLD}/WCSim" | cut -c1-8), QEratio ${QER}, PMTAngularCE ${ACE}, PMTCheckOverlaps 0, PMTtilt 0, tagger off"
  echo "=== tuning-point ${NAME} 2. tar ==="
  python3 "${WCSIM_LOC}/AmBeNeutronsAnalysis/src/ambe/provenance.py" snapshot --tag "WCSim.tar.gz mctune ${NAME}" \
      --out-file "${STAGE_TMP}/prov/WCSim/PROVENANCE.json"
  tar -czf "${STAGE_TMP}/WCSim.tar.gz" -C "${WCSIM_LOC}/WCSim" \
      --exclude='WCSim-tuning/.git' --exclude='build-tuning/closure' --exclude='build-tuning/tuningtest' --exclude='build-tuning/CMakeFiles' \
      --exclude='build-tuning/macros/tuning_parameters.mac' --exclude='*.bak' --exclude='__pycache__' --exclude='.mcp.json' \
      --exclude='build-tuning/*.root' --exclude='build-tuning/*.log' \
      --transform='s#^WCSim-tuning#WCSim/WCSim#;s#^build-tuning#WCSim/build#' \
      WCSim-tuning build-tuning \
      -C "${TBLD}" --transform='s#^pulsecharacteristics.root#WCSim/build/pulsecharacteristics.root#' pulsecharacteristics.root \
      -C "${STAGE_TMP}/pt" WCSim/build/sourceme WCSim/build/AmBe_spectrum.dat WCSim/build/macros/tuning_parameters.mac \
      -C "${STAGE_TMP}/prov" WCSim/PROVENANCE.json
  TARBALL="${STAGE_TMP}/WCSim.tar.gz"
  BAD_ROOT=$(tar -tzf "${TARBALL}" | grep -E '^WCSim/build/[^/]*\.root$' | grep -v '^WCSim/build/pulsecharacteristics\.root$' || true)
  [ -z "${BAD_ROOT}" ] || fail "tarball has stale build outputs: ${BAD_ROOT}"
  [ "$(tar -xzOf "${TARBALL}" WCSim/build/WCSim | md5sum | cut -d' ' -f1)" = "$(md5sum "${TBLD}/WCSim" | cut -d' ' -f1)" ] \
      || fail "tarball WCSim executable differs from ${TBLD}/WCSim"
  [ "$(tar -tzf "${TARBALL}" | grep -cx 'WCSim/build/macros/tuning_parameters.mac' || true)" = "1" ] || fail "tarball must hold exactly one tuning_parameters.mac"
  tar -xzOf "${TARBALL}" WCSim/build/macros/tuning_parameters.mac | cmp -s - "${TP}" || fail "tarball tuning_parameters.mac is not the point's"
  tar -tzf "${TARBALL}" > "${STAGE_TMP}/list.txt"
  for f in WCSim/build/sourceme WCSim/build/AmBe_spectrum.dat WCSim/build/pulsecharacteristics.root WCSim/WCSim/libWCSimRoot.so WCSim/WCSim/cont_dat WCSim/PROVENANCE.json; do
    grep -q "^${f}/\?$" "${STAGE_TMP}/list.txt" || fail "tarball lacks ${f}"; done
  cp "${TARBALL}" "${TUNE_OUT}/WCSim.tar.gz"; cp "${STAGE_TMP}/prov/WCSim/PROVENANCE.json" "${TUNE_OUT}/PROVENANCE.json"; cp "${TP}" "${TUNE_OUT}/tuning_parameters.mac"
  ( cd "${TUNE_OUT}" && md5sum WCSim.tar.gz > WCSim.tar.gz.md5 )
  echo "  built ${TUNE_OUT}/WCSim.tar.gz ($(du -h "${TUNE_OUT}/WCSim.tar.gz" | cut -f1), md5 $(cut -d' ' -f1 "${TUNE_OUT}/WCSim.tar.gz.md5"))"
  if [ "${5:-}" = "--stage" ]; then
    echo "=== tuning-point ${NAME} 3. stage to ${TUNE_PNFS} ==="
    mkdir -p "${TUNE_PNFS}"; rm -f "${TUNE_PNFS}/WCSim.tar.gz"
    cp "${TUNE_OUT}/WCSim.tar.gz" "${TUNE_PNFS}/WCSim.tar.gz" || fail "could not stage the tarball"
    [ "$(stat -c%s "${TUNE_OUT}/WCSim.tar.gz")" = "$(stat -c%s "${TUNE_PNFS}/WCSim.tar.gz")" ] || fail "staged tarball truncated"
    echo "  ok: staged $(stat -c%s "${TUNE_PNFS}/WCSim.tar.gz") bytes"
  fi
  exit 0
fi

# --ambe-tagger [--stage]: the AmBe-tagger build for grid_wcsim/AmBe_neutrons/send.py --tagger-sample.
# Builds WCSim.tar.gz (+ .md5, PROVENANCE.json inside) into TAGGER_OUT; --stage also copies it to pnfs.
if [ "${1:-}" = "--ambe-tagger" ]; then
  TAGGER_OUT="${TAGGER_OUT:-/exp/annie/data/users/dajana/wcsim_tagger_work/tarball}"
  TAGGER_PNFS="${PNFS_SCRATCH}/WCSim_grid/ambe_tagger"
  SRC="${WCSIM_LOC}/WCSim/WCSim"
  echo "=== ambe-tagger 1. preflight ==="
  [ -x "${BUILD}/WCSim" ] || fail "no WCSim executable at ${BUILD}/WCSim"
  grep -aq "/WCSim/AmBe/TaggerSelfTrigger" "${BUILD}/WCSim" || fail "${BUILD}/WCSim has no TaggerSelfTrigger command -- rebuild"
  grep -aq "/WCSimIO/SaveTracksOnDemand" "${BUILD}/WCSim" || fail "${BUILD}/WCSim has no SaveTracksOnDemand command"
  for f in libWCSimRoot.so libWCSimRoot_rdict.pcm WCSimRootDict_rdict.pcm sourceme AmBe_spectrum.dat pulsecharacteristics.root; do
    [ -f "${BUILD}/${f}" ] || fail "missing ${BUILD}/${f}"
  done
  for f in libWCSimRoot.so libWCSimRoot_rdict.pcm WCSimRootDict_rdict.pcm; do
    if grep -aq "__cxx11" "${BUILD}/${f}"; then fail "${BUILD}/${f} is the ToolAnalysis-side (ROOT 6.24) build"; fi
  done
  cmp -s "${BUILD}/libWCSimRoot_rdict.pcm" "${BUILD}/WCSimRootDict_rdict.pcm" || fail "the two build/ pcm files differ"
  grep -q '_WCSIM_BUILD' "${BUILD}/sourceme" || fail "${BUILD}/sourceme does not point at the tarball's own build (stock container lib would load)"
  cmp -s "${BUILD}/AmBe_spectrum.dat" "${REPO_ROOT}/AmBe_neutrons/AmBe_spectrum.dat" || fail "build/AmBe_spectrum.dat is not Steven's spectrum from AmBe_neutrons/"
  JO="${BUILD}/macros/jobOptions.mac"
  for pat in '^/WCSim/AmBe/IncludeAmBeTagger[[:space:]]+true' '^/WCSim/AmBe/TaggerPosition[[:space:]]+0[[:space:]]+0[[:space:]]+0[[:space:]]+cm' \
             '^/WCSim/AmBe/TaggerRotation[[:space:]]+0[[:space:]]+0[[:space:]]+0[[:space:]]+deg' '^/WCSim/AmBe/TaggerSelfTrigger[[:space:]]+true'; do
    [ "$(grep -cE "${pat}" "${JO}")" = "1" ] || fail "${JO} needs exactly one line matching ${pat}"
  done
  for m in ambe_tagger_gamma44_exactpos.mac ambe_tagger_neutron.mac ambe_tagger_neutron_cone.mac ambe_tagger_muon_plane.mac ambe_tagger_muon_CRY.mac; do
    cmp -s "${BUILD}/macros/${m}" "${SRC}/macros/${m}" || fail "build/macros/${m} differs from (or is missing in) ${SRC}/macros"
  done
  for f in wcsim_0.root wcsim_lappd_0.root muons.vec; do
    [ ! -e "${BUILD}/${f}" ] || fail "stale ${BUILD}/${f} -- a failed job would ship it"
  done
  echo "  ok: WCSim $(md5sum "${BUILD}/WCSim" | cut -c1-8), libWCSimRoot.so $(md5sum "${BUILD}/libWCSimRoot.so" | cut -c1-8), pcm $(md5sum "${BUILD}/libWCSimRoot_rdict.pcm" | cut -c1-8), tagger + self-trigger on"

  echo "=== ambe-tagger 2. tar ==="
  STAGE_TMP="$(mktemp -d)"
  mkdir -p "${STAGE_TMP}/prov/WCSim" "${TAGGER_OUT}"
  python3 "${WCSIM_LOC}/AmBeNeutronsAnalysis/src/ambe/provenance.py" snapshot --tag WCSim.tar.gz \
      --out-file "${STAGE_TMP}/prov/WCSim/PROVENANCE.json"
  tar -czf "${STAGE_TMP}/WCSim.tar.gz" -C "${WCSIM_LOC}" \
      --exclude='WCSim/WCSim/.git' --exclude='WCSim/bt_artifacts_20ev' --exclude='*.bak' --exclude='__pycache__' \
      --exclude='WCSim/build/*.png' --exclude='WCSim/build/ambe_gamma44_refsource_200ev*.root' \
      --exclude='WCSim/build/refsource.root' --exclude='.mcp.json' \
      --exclude='WCSim/WCSim-tuning' --exclude='WCSim/build-tuning' --exclude='WCSim/WCSim-scratch-*' --exclude='WCSim/build-scratch-*' \
      WCSim -C "${STAGE_TMP}/prov" WCSim/PROVENANCE.json
  TARBALL="${STAGE_TMP}/WCSim.tar.gz"
  BAD_ROOT=$(tar -tzf "${TARBALL}" | grep -E '^WCSim/build/[^/]*\.root$' | grep -v '^WCSim/build/pulsecharacteristics\.root$' || true)
  [ -z "${BAD_ROOT}" ] || fail "tarball has stale build outputs: ${BAD_ROOT}"
  [ "$(tar -xzOf "${TARBALL}" WCSim/build/WCSim | md5sum | cut -d' ' -f1)" = "$(md5sum "${BUILD}/WCSim" | cut -d' ' -f1)" ] \
      || fail "tarball WCSim executable differs from ${BUILD}/WCSim"
  tar -xzOf "${TARBALL}" WCSim/build/macros/jobOptions.mac | grep -qE '^/WCSim/AmBe/TaggerSelfTrigger[[:space:]]+true' \
      || fail "tarball jobOptions.mac lacks TaggerSelfTrigger true"
  tar -tzf "${TARBALL}" | grep -qx 'WCSim/PROVENANCE.json' || fail "tarball has no WCSim/PROVENANCE.json"
  cp "${TARBALL}" "${TAGGER_OUT}/WCSim.tar.gz"
  cp "${STAGE_TMP}/prov/WCSim/PROVENANCE.json" "${TAGGER_OUT}/PROVENANCE.json"
  ( cd "${TAGGER_OUT}" && md5sum WCSim.tar.gz > WCSim.tar.gz.md5 )
  echo "  built ${TAGGER_OUT}/WCSim.tar.gz ($(du -h "${TAGGER_OUT}/WCSim.tar.gz" | cut -f1), md5 $(cut -d' ' -f1 "${TAGGER_OUT}/WCSim.tar.gz.md5"))"
  echo "  set TAGGER_TARBALL_MD5 in AmBe_neutrons/send.py to that md5"

  if [ "${2:-}" = "--stage" ]; then
    echo "=== ambe-tagger 3. stage to ${TAGGER_PNFS} ==="
    mkdir -p "${TAGGER_PNFS}"
    rm -f "${TAGGER_PNFS}/WCSim.tar.gz"
    cp "${TAGGER_OUT}/WCSim.tar.gz" "${TAGGER_PNFS}/WCSim.tar.gz" || fail "could not stage the tarball"
    [ "$(stat -c%s "${TAGGER_OUT}/WCSim.tar.gz")" = "$(stat -c%s "${TAGGER_PNFS}/WCSim.tar.gz")" ] || fail "staged tarball truncated"
    echo "  ok: staged $(stat -c%s "${TAGGER_PNFS}/WCSim.tar.gz") bytes"
  fi
  exit 0
fi

echo "=== 1. preflight ==="

[ -x "${BUILD}/WCSim" ] || fail "no WCSim executable at ${BUILD}/WCSim"

# The executable must actually contain the save-on-demand messenger command, else every job
# silently produces historical-save output that looks fine and is 34% untraced.
# NOTE: -a is required. Without it GNU grep's binary handling reports no match even though
# the string is present, which reads as "the binary is stale" and sends you into a needless rebuild.
grep -aq "/WCSimIO/SaveTracksOnDemand" "${BUILD}/WCSim" \
  || fail "${BUILD}/WCSim has no /WCSimIO/SaveTracksOnDemand command -- rebuild it (WCSim container)"
echo "  ok: WCSim executable knows /WCSimIO/SaveTracksOnDemand"

grep -qE "^/WCSimIO/SaveTracksOnDemand[[:space:]]+true" "${BUILD}/WCSim.mac" \
  || fail "${BUILD}/WCSim.mac does not set /WCSimIO/SaveTracksOnDemand true"
# run_job.sh rewrites /run/beamOn on the worker, so the value here is only a fallback -- but there
# must be exactly one active line for that rewrite to land. Two and the second would silently win.
[ "$(grep -cE '^/run/beamOn[[:space:]]+[0-9]+' "${BUILD}/WCSim.mac")" = "1" ] \
  || fail "${BUILD}/WCSim.mac must have exactly one active /run/beamOn line"
grep -qE "^/mygen/generator[[:space:]]+beam" "${BUILD}/WCSim.mac" \
  || fail "${BUILD}/WCSim.mac is not using /mygen/generator beam"
echo "  ok: WCSim.mac has SaveTracksOnDemand true, one /run/beamOn line, generator beam"

# On the worker /exp is not mounted, so WCSim's RPATH misses and the TARBALL's
# build/libWCSimRoot.so + libWCSimRoot_rdict.pcm are loaded. CMake copies the source-dir
# WCSimRootDict_rdict.pcm into build/ on every build; after the ToolAnalysis-side lib
# rebuild that file is the ROOT 6.24 dictionary, and every job then segfaults writing the
# first event (15 kB wcsim_N.root). Seen 2026-09-25 on all 40 productionv3fix jobs.
SRC_PCM="${WCSIM_LOC}/WCSim/WCSim/WCSimRootDict_rdict.pcm"
if [ -f "${SRC_PCM}" ] && cmp -s "${SRC_PCM}" "${BUILD}/libWCSimRoot_rdict.pcm" \
   && grep -aq "__cxx11" "${WCSIM_LOC}/WCSim/WCSim/libWCSimRoot.so"; then
  fail "build/libWCSimRoot_rdict.pcm is the ToolAnalysis-side (ROOT 6.24) dictionary -- restore the WCSim-side one"
fi
echo "  ok: build/libWCSimRoot_rdict.pcm is not the ToolAnalysis-side dictionary"

# wcsim_container.sh:50 copies wcsim_0.root out unconditionally. A stale one means a crashed
# job still ships a plausible-looking file.
if [ -e "${BUILD}/wcsim_0.root" ]; then
  fail "stale ${BUILD}/wcsim_0.root -- move it away first (a failed job would ship it as if it succeeded)"
fi
echo "  ok: no stale wcsim_0.root in build dir"

echo "=== 2. switch primaries macro to grid mode (relative globs) ==="
cp -p "${MAC}" "${LOCAL_BACKUP}"
python3 - "$MAC" <<'PY'
import re, sys
p = sys.argv[1]
lines = open(p).read().splitlines(True)
out = []
for ln in lines:
    # comment out any ACTIVE absolute-path directive
    if re.match(r'^/mygen/(neutrinos|primaries)directory\s+/', ln):
        ln = '#' + ln
    # uncomment the relative-glob pair
    elif re.match(r'^#\s*/mygen/neutrinosdirectory\s+\./gntp\.\*\.ghep\.root', ln):
        ln = '/mygen/neutrinosdirectory ./gntp.*.ghep.root\n'
    elif re.match(r'^#\s*/mygen/primariesdirectory\s+\./annie_tank_flux\.\*\.root', ln):
        ln = '/mygen/primariesdirectory ./annie_tank_flux.*.root\n'
    out.append(ln)
open(p, 'w').writelines(out)
PY

# neutrinosdirectory MUST be set before primariesdirectory (WCSim builds the TChain in order)
ACTIVE=$(grep -nE '^/mygen/(neutrinos|primaries)directory' "${MAC}" || true)
echo "${ACTIVE}"
[ "$(grep -cE '^/mygen/neutrinosdirectory[[:space:]]+\./gntp' "${MAC}")" = "1" ] \
  || fail "grid-mode neutrinosdirectory not set exactly once"
[ "$(grep -cE '^/mygen/primariesdirectory[[:space:]]+\./annie_tank_flux' "${MAC}")" = "1" ] \
  || fail "grid-mode primariesdirectory not set exactly once"
[ "$(grep -cE '^/mygen/(neutrinos|primaries)directory[[:space:]]+/' "${MAC}")" = "0" ] \
  || fail "an absolute-path directive is still active"
NLINE=$(grep -nE '^/mygen/neutrinosdirectory' "${MAC}" | cut -d: -f1)
PLINE=$(grep -nE '^/mygen/primariesdirectory' "${MAC}" | cut -d: -f1)
[ "${NLINE}" -lt "${PLINE}" ] || fail "neutrinosdirectory (line ${NLINE}) must precede primariesdirectory (line ${PLINE})"
echo "  ok: grid-mode macro valid, ordering correct"

echo "=== 3. tar + stage to pnfs scratch ==="
# Deliberately NOT calling tar_wcsim.py: it packs the whole WCSim/ tree, which now includes a
# 178 MB WCSim/WCSim/.git and the 4.4 MB bt_artifacts_20ev/ A/B keep-dir. None of that is needed
# at runtime and all of it would be transferred to every one of ~251 worker nodes. Same staging
# destination and same three files as tar_wcsim.py, just with excludes.
INPUT_PATH="${PNFS_SCRATCH}/WCSim_grid/genie_samples/"
STAGE_TMP="$(mktemp -d)"
mkdir -p "${STAGE_TMP}/prov/WCSim"
python3 "${WCSIM_LOC}/AmBeNeutronsAnalysis/src/ambe/provenance.py" snapshot --tag WCSim.tar.gz \
    --out-file "${STAGE_TMP}/prov/WCSim/PROVENANCE.json"

tar -czf "${STAGE_TMP}/WCSim.tar.gz" -C "${WCSIM_LOC}" \
    --exclude='WCSim/WCSim/.git' \
    --exclude='WCSim/bt_artifacts_20ev' \
    --exclude='*.bak' \
    --exclude='__pycache__' \
    WCSim -C "${STAGE_TMP}/prov" WCSim/PROVENANCE.json
echo "  built $(du -h "${STAGE_TMP}/WCSim.tar.gz" | cut -f1) tarball"

mkdir -p "${INPUT_PATH}"

# dCache is write-once: creating a file is fine, writing over an existing one fails with
# "Operation not permitted", and only unlink-then-create works. So every re-stage must remove the
# old copy first -- without this the script succeeds exactly once and fails on every later run.
stage_file() {
  src="$1"; dst="$2"
  rm -f "${dst}"
  cp "${src}" "${dst}" || fail "could not stage ${dst}"
  src_sz=$(stat -c%s "${src}"); dst_sz=$(stat -c%s "${dst}")
  [ "${src_sz}" = "${dst_sz}" ] \
    || fail "staged ${dst} is ${dst_sz} bytes, source is ${src_sz} -- copy truncated"
}

stage_file "${STAGE_TMP}/WCSim.tar.gz"           "${INPUT_PATH}/WCSim.tar.gz"
stage_file "$(dirname "$0")/wcsim_container.sh"  "${INPUT_PATH}/wcsim_container.sh"
stage_file "$(dirname "$0")/run_job.sh"          "${INPUT_PATH}/run_job.sh"
echo "  staged to ${INPUT_PATH}"

echo "=== 4. verify the TARBALL's copy is grid mode ==="
# Content is read from the local copy (cheap); the staged /pnfs copy is confirmed by byte size,
# since dCache reads of a ~300 MB archive are slow and the two are a plain cp apart.
TARBALL="${STAGE_TMP}/WCSim.tar.gz"
[ -f "${TARBALL}" ] || fail "tarball not found at ${TARBALL}"
LOCAL_SZ=$(stat -c%s "${TARBALL}")
STAGED_SZ=$(stat -c%s "${INPUT_PATH}/WCSim.tar.gz")
[ "${LOCAL_SZ}" = "${STAGED_SZ}" ] \
  || fail "staged tarball size ${STAGED_SZ} != local ${LOCAL_SZ} -- the copy to pnfs was truncated"
echo "  ok: staged copy is ${STAGED_SZ} bytes, matches local"
TARRED_MAC=$(tar -xzOf "${TARBALL}" WCSim/build/macros/primaries_directory.mac)
echo "${TARRED_MAC}" | grep -qE '^/mygen/neutrinosdirectory[[:space:]]+\./gntp\.\*\.ghep\.root' \
  || fail "tarball's primaries_directory.mac is NOT in grid mode"
if echo "${TARRED_MAC}" | grep -qE '^/mygen/(neutrinos|primaries)directory[[:space:]]+/'; then
  fail "tarball's primaries_directory.mac still has an active absolute path"
fi
tar -xzOf "${TARBALL}" WCSim/build/WCSim.mac | grep -qE '^/WCSimIO/SaveTracksOnDemand[[:space:]]+true' \
  || fail "tarball's WCSim.mac does not set SaveTracksOnDemand true"
if tar -tzf "${TARBALL}" | grep -q '^WCSim/build/wcsim_0\.root$'; then
  fail "tarball contains a stale wcsim_0.root"
fi
echo "  ok: tarball verified (grid-mode primaries, SaveTracksOnDemand true, no stale output)"
echo "  tarball size: $(du -h "${TARBALL}" | cut -f1)"

# submit_wcsim_job.sh refuses to submit against a run_job.sh that predates the BEAMON argument,
# so make sure what we just staged actually has it.
grep -q 'BEAMON_ARG_SUPPORTED' "${INPUT_PATH}/run_job.sh" \
  || fail "staged run_job.sh has no BEAMON support -- it is not the copy from this repo"
echo "  ok: staged run_job.sh accepts the BEAMON argument"

echo "=== 5. restore local mode ==="
mv -f "${LOCAL_BACKUP}" "${MAC}"
[ "$(grep -cE '^/mygen/(neutrinos|primaries)directory[[:space:]]+/' "${MAC}")" = "2" ] \
  || fail "restore did not leave exactly 2 active absolute-path directives in ${MAC}"
grep -E '^/mygen/(neutrinos|primaries)directory' "${MAC}"
echo "  ok: ${MAC} restored to local absolute-path mode"

cat <<EOF

Staged the build to ${INPUT_PATH} -- it serves both volumes.
Everything below is per-job; nothing needs a re-stage.
Needs a valid token: htgettoken -i annie -a htvaultprod.fnal.gov

  # world, one file (RUN 0-4998):
  VOLUME=world PRODUCTION=productionv3 sh ${REPO_ROOT}/genie_samples/submit_wcsim_job.sh 0

  # tank fan-out (RUN 0-499):
  for i in \$(seq 1 250); do PRODUCTION=productionv3 sh ${REPO_ROOT}/genie_samples/submit_wcsim_job.sh \$i; done

  # override anything per job:
  BEAMON=8000 MEMORY=4000MB LIFETIME=12h DISK=6GB VOLUME=world \\
    PRODUCTION=productionv3 sh ${REPO_ROOT}/genie_samples/submit_wcsim_job.sh 0

EOF
