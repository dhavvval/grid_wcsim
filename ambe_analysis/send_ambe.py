import os
import sys
import glob
import re

# Submit ambe feature-extraction grid jobs — ONE per ANNIEEvent_cc_neutrino_<N>.root.
#
# Each job runs the standalone Python pipeline (ambe mc process && ambe mc features)
# on its single input file and copies back <N>__cluster_features.parquet. The MVA is
# NOT run per-file — after all jobs return, concat the per-file feature parquets into
# one table on the login node and train the MVA ONCE (gather step). Per-file training
# would bias each model on a few-cluster slice.
#
# Smart resubmission:
#   default        : skip N whose <N>__cluster_features.parquet already exists
#   --all          : resubmit everything
#   <lo> <hi>      : restrict to N in [lo, hi]  (e.g. `send_ambe.py 0 4` test batch)
#
# Mirrors genie_analysis/send_analysis.py.

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import PNFS_PERSISTENT

ROOT_DIR = f"{PNFS_PERSISTENT}/output/genie_wcsim_tank/gridtest"
OUT_DIR  = f"{PNFS_PERSISTENT}/output/ambe_features"

def dir_nums(d, pattern):
    """File numbers matching pattern in directory d."""
    nums = set()
    regex = pattern.replace("*", r"(\d+)")
    for p in glob.glob(os.path.join(d, pattern)):
        m = re.fullmatch(regex, os.path.basename(p))
        if m:
            nums.add(int(m.group(1)))
    return nums

inputs = dir_nums(ROOT_DIR, "ANNIEEvent_cc_neutrino_*.root")
done   = dir_nums(OUT_DIR,  "ambe_*__cluster_features.parquet")

args = sys.argv[1:]
flag_all   = "--all" in args
range_args = [a for a in args if not a.startswith("--")]

print(f"\n--- ambe feature jobs ---")
print(f"input ROOT files in gridtest/: {len(inputs)}")
print(f"already done (feature parquet present): {len(done)}")
missing = inputs - done
print(f"missing: {len(missing)}")

if flag_all:
    final = sorted(inputs)
    print(f"\n[--all] resubmitting all {len(final)} jobs.")
else:
    final = sorted(missing)
    print(f"\n[default] submitting {len(final)} missing jobs.")

if len(range_args) == 2:
    lo, hi = int(range_args[0]), int(range_args[1])
    final = [n for n in final if lo <= n <= hi]
    print(f"(restricted to N in [{lo},{hi}] -> {len(final)} jobs)")

if not final:
    sys.exit("\nNothing to submit.")

ans = input("\nProceed with submission? [y/N]: ").strip().lower()
if ans != "y":
    sys.exit("aborted.")

print("\nSending job(s)...\n")
for n in final:
    print(f"\n########## N={n} ##########\n")
    os.system(f"sh submit_ambe_job.sh {n}")

print("\nJobs sent\n")
