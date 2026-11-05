# AmBeWF: waveform-model AmBe MC chain for EB_BC_TA_pr/full (feature/PMTWaveformHits @ 31b21d6)

Copied 2026-10-29 from EB_BC_TA_work/pr_review/cfg/_p5_full (the set validated on Port 5 z0, 10/27), packed into the
tarball as <ta>/configfiles/AmBeWF/ by tarball_create_script.py --config-overlay. Differences from _p5_full:
UseDigitSmearedTime 0 (PMTWaveformSim jitter replaces the WCSim smear), TimeMergeWindow 50 / TimeMergeMinTime 2000 added (C++ NMS, user 10/29),
relative ClusterFinder OutputFile, CSV path, placeholder Input/Output files (config_AmBe.py rewrites them per file).
PMTMask = configfiles/LoadWCSim/DeadPMTIDs_p2v7.txt (15 documented PMTs, md5 bcc06961).

## Pass 2: dummy-trigger overlay in the data clock (`main.py --chain wf_dtho`)
ToolChainConfig_DTHO -> ToolsConfig_DTHO: the same chain plus DummyTriggerHitsOverlay after PhaseIIADCHitFinder, and
PMTWaveformSimConfig_dataclock (TimeShift 1074: MC hit times in the AmBe data clock, prompt light ~1,097 ns into the window).
DummyTriggerHitsOverlayConfig: TimeOffset 0 (overlay and MC share the data clock); OverlayFile is rewritten per job by
config_AmBe.py --overlay. Only BeamCluster_6256_dtho.root (LAPPD off, no LAPPD light leak; user 10/30) is used: the four-branch
copy of the BeamCluster_prfull_cppnms ntuple, packed by tarball_create_script.py --overlay-data.
