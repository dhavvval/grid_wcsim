# AmBe_MC_toolchain

Runs the `BeamClusterAnalysisMC` **AmBe** toolchain (`ToolChainConfig_AmBe`) over the
AmBe neutron WCSim production on the FermiGrid, one job per (port/z label, chunk of
files), producing one `ANNIEEvent_MC_AmBe_*.root` ntuple per input file.

Companion to `AmBe_neutrons/`, which *generated* the WCSim files this reads.

---

## Quick start

```bash
cd /exp/annie/app/users/dajana/grid_wcsim/AmBe_MC_toolchain

# 1. Pack EB_BC_TA (+ the WCSim library) and stage it to pnfs scratch.
#    Re-run after ANY change to EB_BC_TA, its configfiles, or the worker scripts.
python3 tarball_create_script.py

# 2. Authenticate (interactive — only you can do this):
htgettoken -a htvaultprod.fnal.gov -i annie

# 3. TEST SMALL first — one job, three files:
python3 main.py --labels port1_z0QE_1.50 --max-jobs 1 --files-per-job 3

# 4. Watch it:
jobsub_q --user dajana

# 5. When the test ntuples look right, submit everything.
#    Files whose output already exists are skipped automatically.
python3 main.py
```

---

## The production

| | |
|---|---|
| Input | `/pnfs/annie/persistent/users/dajana/AmBe_Neutron_ExpSpecturm_WCSim/productionv2/QE_1.50/` |
| Layout | 25 directories (5 ports × 5 z positions), **50 physics files each** |
| Per file | `wcsim_<first>_<last>.root`, 1000 events, ~7 MB, plus a `wcsim_lappd_<first>_<last>.root` companion |
| Total | **1250 physics files** (+1250 LAPPD companions = the 2500 `.root` files on disk) |
| Output | `/pnfs/annie/persistent/users/dajana/output/AmBe_MC_toolchain/productionv2/QE_1.50/<label>/` — **one directory per port position**, mirroring the input layout, plus `label_map.txt` at the top |
| Cost | ~26 s of toolchain per file (measured), so ~25 min per 50-file job; 25 jobs total |

---

## Four things about this chain that broke the generic template

The sibling workflows (`submit_MC_toolchain`, `MC_GENIE_toolchain`) could not be used
as-is. Each of these was found by running the chain by hand before building anything.

### 1. `LoadWCSim` cannot read these filenames at all

`UserTools/LoadWCSim/LoadWCSim.cpp:543` hardcodes the prefix `"wcsim_0."` and parses
`<run>.<subrun>` out of the filename with `std::stoi`:

```cpp
std::string wcsim_prefix = "wcsim_0.";
wcsimfile.erase(0, wcsimfile.find(wcsim_prefix) + wcsim_prefix.length());
...
int wcsimfilenumber = std::stoi(wcsimfile, &sz);
```

The AmBe production names its files `wcsim_0_999.root` — underscores, no `wcsim_0.`
substring. `find` returns `npos`, `stoi` throws, and **`LoadWCSim` fails on every
single event**. With `error_level 0` / `attempt_recover 1` in `ToolChainConfig_AmBe`
the chain does not stop; it grinds through the whole file emitting an empty tree.
Verified: 120,895 consecutive `myLoadWCSim Failed to execute` before the run was
killed. This is equally broken on the login node — it is not a grid problem.

**Fix, without touching the C++:** `run_container_job.sh` symlinks each input to
`wcsim_0.<run>.<n>.root`, a name the parser accepts. That turns the bug into a
feature — we choose the run number, so every ntuple self-identifies its source
position (see the next section for the exact encoding). **Never reorder `LABELS`** in
`main.py` — appending is safe, reordering silently relabels ntuples already produced.

### 1b. `subrunNumber` in the output tree is always 0 — a second, separate bug

Do not use it. `LoadWCSim.cpp:612` sets `"SubrunNumber"`, while
`ANNIEEventTreeMaker.cpp:1246` reads `"SubRunNumber"`:

```cpp
// LoadWCSim.cpp:612
m_data->Stores.at("ANNIEEvent")->Set("SubrunNumber", SubrunNumber);
// ANNIEEventTreeMaker.cpp:1246
m_data->Stores["ANNIEEvent"]->Get("SubRunNumber", fSubrunNumber);
```

The `Get` fails silently and `fSubrunNumber` keeps the `0` it was initialised to at
line 781. `runNumber` is unaffected — both sides spell it `RunNumber`. Verified by
staging a file as `wcsim_0.7.23.root`: `runNumber` came back `7`, `subrunNumber` `0`.

This affects **any** MC processed with this chain, not just AmBe. It is a
one-character fix in `ANNIEEventTreeMaker.cpp` plus a rebuild, but this workflow
deliberately does not depend on it. Instead both coordinates are packed into
`runNumber`:

```
runNumber = label_index * 1000 + file_index        # port3_z50, file 12 -> 12012

label_index, file_index = divmod(runNumber, 1000)  # to decode
```

`label_index` is 1–25 in `LABELS` order, `file_index` is 0–49. `main.py` writes the
table to `label_map.txt` in the output directory so downstream analysis can decode
without importing anything.

### 2. All 25 directories contain the identical 50 filenames

Every label directory has its own `wcsim_0_999.root`. Outputs are kept in **one
directory per port position**:

```
output/AmBe_MC_toolchain/productionv2/QE_1.50/
├── label_map.txt
├── port1_z0QE_1.50/
│   ├── ANNIEEvent_MC_AmBe_port1_z0QE_1.50_0_999.root
│   └── ... 50 ntuples
├── port1_z50QE_1.50/
└── ... 25 directories
```

A job never mixes labels, so its whole output goes to one destination (jobsub's
`-d OUTPUT` takes a single directory) and the staged basenames cannot collide on the
worker either. The filenames keep the label anyway — redundant against the directory,
but it means nothing breaks the first time these get `hadd`ed or copied flat.

### 3. `libWCSimRoot.so` is not in EB_BC_TA

```
$ ldd EB_BC_TA/Analyse | grep -i wcsim
        libWCSimRoot.so => not found
```

`EB_BC_TA/ToolDAQ/WCSimLib/` is **empty**. On the login node the library resolves only
because `/exp/annie/app/users/dajana/WCSim/WCSim` is prepended to `LD_LIBRARY_PATH` by
hand; `Setup.sh` alone does not do it. Grid workers have no `/exp` mount.

This is the dangerous one: with the wrong library the job still *succeeds*, but
`BackTracker` loses `DirectParentID` and the ancestry comes back ~92% untraced. So:

- `tarball_create_script.py` ships `libWCSimRoot.so`, `WCSimRootDict_rdict.pcm` and
  `libWCSimRoot.rootmap` inside the tarball at `EB_BC_TA/WCSimLib/`, and refuses to
  build if they are missing.
- `run_container_job.sh` prepends that directory **and then re-runs `ldd`, aborting
  the job if the library is still unresolved.** Never remove that guard — a silent
  pass here costs a full reprocessing.

Remember the library must be built twice (once in the `wcsim` container for WCSim,
once in the `toolanalysis` container for `Analyse`); the one shipped here is the
toolanalysis-container build sitting in `WCSim/WCSim/`.

---

## Files

| File | Role |
|---|---|
| `main.py` | **Entry point.** Scans the 25 label dirs, assigns run/subrun, writes a per-job manifest, submits. Skip-done, `--dry-run`, `--labels`, `--max-jobs`. |
| `submit_grid_job.sh` | Wraps `jobsub_submit`; attaches the wcsim files, LAPPD companions and manifest |
| `grid_job.sh` | Worker: ifdh inputs → untar TA → `singularity exec` → ifdh outputs back |
| `run_container_job.sh` | Inside singularity: fix `LD_LIBRARY_PATH`, verify `ldd`, then loop the manifest running `Analyse` once per file |
| `config_AmBe.py` | Repoints three config directives at the current file (runs on the worker) |
| `tarball_create_script.py` | Packs `EB_BC_TA` + WCSim library, stages everything to pnfs scratch |
| `manifests/` | Per-job manifests written by `main.py` (git-ignored) |

Manifest format, one line per file:

```
run  file_index  file_range  physics_basename  lappd_basename  output_name
12000 0 0_999 wcsim_0_999.root wcsim_lappd_0_999.root ANNIEEvent_MC_AmBe_port3_z50QE_1.50_0_999.root
```

The login node is the single source of truth for the run-number mapping; the worker
re-derives nothing.

### What `config_AmBe.py` does — and deliberately does not do

It rewrites exactly three lines, leaving the rest of each file byte-identical:

| Config | Directive |
|---|---|
| `LoadWCSimConfig` | `InputFile` |
| `LoadWCSimLAPPDConfig` | `InputFile` |
| `ANNIEEventTreeMakerConfig` | `OutputFile` |

Unlike `MC_GENIE_toolchain/config_GENIE.py`, it does **not** regenerate the configs
from scratch. That keeps the physics settings exactly as tuned in `EB_BC_TA` — edit
the configs there and the change reaches the grid with no edit here. It aborts if a
directive is missing or appears more than once, rather than appending a second
`InputFile` that would silently run the wrong file.

---

## Things to check before you scale up

**`myLoadWCSimLAPPD` is not in the factory.** The chain logs
`WARNING!!! Tool='myLoadWCSimLAPPD' Does Not Exist in factory!!!` and continues.
`EB_BC_TA` was built for backtracking and that tool was not compiled in. It is
currently harmless — every LAPPD branch in `ANNIEEventTreeMakerConfig`
(`LAPPDData_fill`, `LAPPD_MC_fill`, `LAPPD_Waveform_fill`, …) is `0`, so the tool
contributes nothing to the tree. The LAPPD companion files are still staged and wired
up so that turning it on is a rebuild away, not a rewrite. If you want LAPPD
information, rebuild `EB_BC_TA` naming the toolchain you actually run, then re-run
`tarball_create_script.py`.

**`myDigitBuilder` fails on every event** (1000/1000 in the validation run). The tree
is still produced and populated because nothing the AmBe chain outputs depends on
`RecoDigits` — `TankReco_fill`, `Reco_fill` and `RecoDebug_fill` are all `0`. Worth
understanding before trusting anything reco-derived, but not a blocker for the
cluster + ancestry ntuples this workflow produces.

**`trueNeutrons` comes back as the `-9999` sentinel** on every event, i.e. unfilled.
Use the `DirectParent_*` branches for neutron truth, not `trueNeutrons`.

---

## dCache will not overwrite — three places it bites

Every one of these was hit for real, not anticipated.

1. **Anything the worker needs must be staged to pnfs, not `/exp`.** jobsub silently
   drops a `-f` whose source is on `/exp` — no error at submission, no error in the
   job. The first test job got its root files, both scripts and the tarball but not
   the manifest, and died with `FATAL: no manifest found in /srv`. `main.py` now
   stages manifests to `MANIFEST_STAGE_DIR` on pnfs scratch and attaches that path.

2. **The container logfile name must be unique per submission.** `logfile_<tag>.txt`
   is the same name on every attempt, so a resubmission cannot overwrite the previous
   one — the *first* attempt's log survives and sits next to fresh, healthy ntuples,
   which is a genuinely misleading combination. `JOBSUBJOBID` is now part of the name.

3. **`--redo` deletes the existing ntuple before resubmitting.** Otherwise the job
   runs the whole toolchain and then fails on the write.

The general rule: `open(path, 'w')` on an existing dCache file raises
`PermissionError`, it does not truncate. `rm` first, always.

---

## Validation (2026-09-10)

Everything below was run on the gpvm before the first grid submission.

**Single file, chain run by hand** (`port1_z0QE_1.50/wcsim_0_999.root`, 1000 events,
26 s):

```
events                    1000
events with >=1 cluster    882
total clusters             892
clusterTime               8 .. 66163 ns  (median 17189)
DirectParent hits        14956  in 896 events
NeutronAncestorClass     {1: 14797, 3: 159}   -- no untraced hits
```

**Full worker path simulated locally** — tarball unpacked into a bind-mounted fake
`/srv`, exec bits stripped to mimic `ifdh cp`, `run_container_job.sh` run inside the
toolanalysis container over a real 2-file manifest:

```
libWCSimRoot.so => /srv/EB_BC_TA/WCSimLib/libWCSimRoot.so     <- from the tarball
run=12000 file_index=0 range=0_999        OK (1322943 bytes)
run=12001 file_index=1 range=1000_1999    OK (1341795 bytes)
produced 2 outputs, 0 failures

ANNIEEvent_MC_AmBe_port3_z50QE_1.50_0_999.root      runNumber=12000 -> label 12, file 0
ANNIEEvent_MC_AmBe_port3_z50QE_1.50_1000_1999.root  runNumber=12001 -> label 12, file 1
```

**Real grid test job** (`86608363.0@jobsub01.fnal.gov`, 3 files, ~7 min end to end).
All three ntuples landed in `port1_z0QE_1.50/` and decode correctly:

```
ANNIEEvent_MC_AmBe_port1_z0QE_1.50_0_999.root      run=1000 (label 1, file 0)  1000 evts  892 clusters  14956 DPhits
ANNIEEvent_MC_AmBe_port1_z0QE_1.50_1000_1999.root  run=1001 (label 1, file 1)  1000 evts  853 clusters  14617 DPhits
ANNIEEvent_MC_AmBe_port1_z0QE_1.50_2000_2999.root  run=1002 (label 1, file 2)  1000 evts  905 clusters  15573 DPhits
```

File 0 reproduces the login-node reference above exactly (892 clusters, 14956
DirectParent hits), so the grid path and the interactive path agree.

**Full production submitted** the same day: 25 jobs, 1247 files (the 3 test files
skipped automatically).
