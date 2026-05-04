# datasets/

Recorded camera frames for offline labelling and replay. Each run is written
into `run_<UTC-timestamp>/` by `tools/record_dataset.py`, with a
`manifest.jsonl` mapping frame ids to file names.

Not intended for version control — add `datasets/run_*` to `.gitignore` if you
record large captures.
