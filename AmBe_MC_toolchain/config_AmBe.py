#!/usr/bin/env python3
"""Point the BeamClusterAnalysisMC AmBe toolchain at one WCSim file.

Runs ON THE GRID WORKER, from inside the ToolAnalysis directory, once per
input file. Rewrites exactly three lines across three config files:

    LoadWCSimConfig          InputFile   -> the physics wcsim file
    LoadWCSimLAPPDConfig     InputFile   -> its wcsim_lappd_ companion
    ANNIEEventTreeMakerConfig OutputFile -> a per-file, collision-free name

Everything else in those files is left byte-identical. We deliberately do NOT
regenerate the configs from scratch (the way MC_GENIE_toolchain/config_GENIE.py
does) so that the physics settings stay exactly what Dajana tuned on the login
node -- edit the configs in EB_BC_TA and the change propagates to the grid with
no edit here.

usage: config_AmBe.py [--config-dir DIR] [--overlay FILE] <wcsim_file> <lappd_file> <output_file> [<pmt_mask_file>]

With a 4th argument, LoadWCSimConfig PMTMask is also repointed. --config-dir selects
the config set (default configfiles/BeamClusterAnalysisMC; the waveform chain uses
configfiles/AmBeWF). --overlay FILE repoints DummyTriggerHitsOverlayConfig OverlayFile
(pass-2 chain only).
"""

import sys
import os

CONFIG_DIR = "configfiles/BeamClusterAnalysisMC"

# (config file, directive) -> the value comes from argv
TARGETS = [
    ("LoadWCSimConfig", "InputFile"),
    ("LoadWCSimLAPPDConfig", "InputFile"),
    ("ANNIEEventTreeMakerConfig", "OutputFile"),
]


def set_directive(path, key, value):
    """Replace the single active `key <value>` line in an ANNIE config file.

    Commented-out variants (these configs carry a long history of them) are
    left alone. Fails loudly rather than silently appending: a config that
    quietly grew a second InputFile would run on the wrong file.
    """
    with open(path) as f:
        lines = f.readlines()

    hits = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("#") or not stripped:
            continue
        if stripped.split()[0] == key:
            hits.append(i)

    if len(hits) != 1:
        raise SystemExit(
            "config_AmBe.py: expected exactly 1 active '%s' line in %s, found %d"
            % (key, path, len(hits))
        )

    lines[hits[0]] = "%s %s\n" % (key, value)
    with open(path, "w") as f:
        f.writelines(lines)

    print("  %-26s %s -> %s" % (os.path.basename(path), key, value))


def main():
    values = sys.argv[1:]
    config_dir = CONFIG_DIR
    if "--config-dir" in values:
        i = values.index("--config-dir")
        config_dir = values[i + 1]
        del values[i:i + 2]
    overlay = None
    if "--overlay" in values:
        i = values.index("--overlay")
        overlay = values[i + 1]
        del values[i:i + 2]
    if len(values) not in (3, 4):
        raise SystemExit(__doc__)

    targets = list(TARGETS)
    if len(values) == 4:
        targets.append(("LoadWCSimConfig", "PMTMask"))
    if overlay is not None:
        targets.append(("DummyTriggerHitsOverlayConfig", "OverlayFile"))
        values.append(overlay)

    for (cfg, key), value in zip(targets, values):
        path = os.path.join(config_dir, cfg)
        if not os.path.isfile(path):
            raise SystemExit("config_AmBe.py: missing config file %s" % path)
        set_directive(path, key, value)


main()
