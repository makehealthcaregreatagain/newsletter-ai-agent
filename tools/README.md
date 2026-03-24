# Tools

Python scripts for deterministic execution. Each script does one thing reliably.

## Conventions
- All scripts read credentials from `.env` via `python-dotenv`
- Scripts accept arguments via CLI or config dict at the top
- Output to `.tmp/` for intermediate files, or directly to cloud services for final deliverables
- Exit with non-zero code on failure so the agent knows to retry/fix

## Scripts
(populated as tools are built)
