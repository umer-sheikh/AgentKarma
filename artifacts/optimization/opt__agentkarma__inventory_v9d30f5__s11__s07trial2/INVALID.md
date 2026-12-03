# INVALID run (kept for audit)

Probe replays in this run were executed WITHOUT the benchmark tool registry (bug fixed 2026-12-04, commit after 7d4575d):
replayed agents had no tools, their requests did not match recordings, and they fabricated record ids.
Any probe-based decision here (probe_rejected) is not valid evidence. s07trial2 was additionally stopped manually.
