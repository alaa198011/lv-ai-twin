# LV AI Twin: final simulation study

A digital twin of a low-voltage distribution feeder, used to compare phase-switching controllers: from fixed rules to AI-assisted control behind a safety verification gate. This repository holds the package that produced the final study (Part 1 and Part 2, seven controller levels, **1,960 paired test runs**). The code and settings are exactly as used for the final run. The results are not included; running the package regenerates them under `results/`.

- **Second-network validation:** https://github.com/alaa198011/lv-ai-twin-eu
- **Author:** Alaa A. Mashkor
- **Licence:** MIT (see `LICENSE`)

More documents: `CHANGES.md` (what changed), `DECISION_LIMITS.md` (verdict limits fixed before the run), `STUDY_PROTOCOL.md` (design and statistics).

**Requirements:** Debian 13 with Python 3.13, about 3 GB free disk, internet for setup only. No code edits or manual pilot needed.

---

## Quick summary

```bash
sudo apt install python3 python3-venv unzip      # once
git clone https://github.com/alaa198011/lv-ai-twin.git && cd lv-ai-twin
./1_setup.sh                                     # once, about 5–10 min, ends with "passed"
./2_quick_check.sh                               # about 15–30 min, ends with "ALL CHECKS PASSED"
./3_full_study.sh --background                   # the final study, about 3.5–7 h (see the time table)
```

The reports appear in `results/final_study/`.

---

## Step 0. Before you start

- **Debian packages.** Only these are needed:

  ```bash
  sudo apt update
  sudo apt install python3 python3-venv unzip
  ```

  Debian 13 ships Python 3.13, which is what the package was tested with. All Python packages (NumPy, pandas,
  SciPy, scikit-learn, matplotlib, PyYAML, pytest and the OpenDSS solver `opendssdirect.py`) are installed as
  ready-made wheels into a private `.venv` folder by `1_setup.sh`, so no compiler and no system-wide `pip` is used.
  You need an internet connection for that step only.
  Optional: `sudo apt install tmux` if you prefer to watch the run in a terminal that survives logging out.
- **Power.** Plug in the charger. The launchers ask the system not to suspend while the study runs (through
  `systemd-inhibit`). If they print a note that this was not possible, set *Settings → Power → Automatic Suspend* to
  off while plugged in.
- **Disk space.** About 3 GB free (Python packages plus results).
- **Folder.** Unzip somewhere in your home folder, for example `~/study/`. Avoid folders synced to a cloud drive.

## Step 1. Set up (once, about 5–10 min)

```bash
./1_setup.sh
```

It checks Python, creates `.venv`, installs the exact package versions in `requirements.txt` (including OpenDSS),
checks that OpenDSS loads, and runs the automatic tests. The last lines should say **`passed`** with no failures.

If a script says "Permission denied", run `chmod +x *.sh` once.

## Step 2. Quick check (about 15–30 min)

```bash
./2_quick_check.sh
```

This runs 9 cases × 2 seeds through all seven levels, trains small AI models, and writes both reports to
`results/quick_check/`. Its numbers are only a workflow check, not results. At the end you should see
**`RESULT: ALL CHECKS PASSED`**. If not, stop and check `results/quick_check/run_log.txt`.

## Step 3. The full study

```bash
./3_full_study.sh --background
```

`--background` keeps the study running after you close the terminal. It prints how to follow it:

```bash
tail -f run_study_full.out        # Ctrl+C stops watching, not the study
```

(Without `--background` it runs in the terminal window; closing the window then stops it.)

This one command runs everything in order: Part 1 pilot and test runs, estimator calibration and AI training (on
training and validation seeds only), offline AI evaluation, Part 2 pilot, Part 2 test runs for all five Part 2
levels, the final report, the final check, and the results package.

**Expected time.** The work is 1,960 test runs plus 200 pilot runs and model training: about **26 CPU-hours**
of single-core simulation, measured on this package's own pilot and quick check on a 4-core cloud machine (24-hour
episodes take about 22 s for Level 0/1 and 35–58 s for the Part 2 levels per run):

| Parallel workers | Typical laptop | Expected time |
|---|---|---|
| 4 | 4-core laptop | about 6–7 h |
| 6 | 6–8 core laptop | about 4.5–5 h |
| 8 (default on an i7 ZBook G11) | 8+ cores / 16+ threads | about 3.5–4 h |

A newer laptop CPU may be faster per core than the test machine; the progress line gives the real estimate after
about 15 minutes. Starting it in the evening and letting it run overnight is the simplest plan.

By default the runner uses (CPU threads − 2) workers, at most 8. Each worker needs about 0.3 GB of memory. To choose
yourself, add for example `--workers 6`. Using more workers than performance cores gives little extra speed.

**Progress.** Every minute a line like this appears:

```
[progress] 640/2160 episode runs (30 %) [#########                     ] elapsed 52 min, ~124 min left
```

The time estimate settles after 10–20 minutes. Model training (a few minutes) is not in the count. Everything is
also written to `results/final_study/run_log.txt`.

## If the run is interrupted

```bash
./4_resume.sh --background        # continues the full study
./4_resume.sh quick               # continues the quick check
```

Finished runs are kept and skipped, and trained models are reused. Results are saved in batches of 20, so a
hard stop loses at most the last batch (under 20 runs, a few minutes of work on 4+ workers).

- Safe after **Ctrl + C**, `kill <process>`, a closed terminal, a crash, a power cut or a restart.
- A lock left by a stopped run is removed automatically. If it says another run is still active, a study is really
  still running: check with `pgrep -af run_study`.
- **Do not edit `config/` or `lvtwin/` between start and finish.** The runner fingerprints the code and settings and
  refuses to continue in the same folder if they changed, which protects the fixed protocol. If you deliberately
  change something, start a new folder: `.venv/bin/python run_study.py full --out results/final_study_v2`.
- Changing the number of workers between restarts is fine.

## Where the results appear

All in `results/final_study/`:

| File | What it is |
|---|---|
| **`REPORT.md`** | Final report: claims C1–C4 with verdicts (Holm-adjusted), targets from objectives §10, conclusions |
| **`PART1_REPORT.md`** | Part 1 baseline report (Level 0 vs Level 1) |
| `CHECK_RESULTS.txt` | Final check: every planned run finished and every expected output exists |
| `runs.csv`, `results_test_runs.csv` | One row per controller–episode, all metrics |
| `service_guardrails.csv` | Service and violation guardrails per case group (uses the 0.5 kWh margin) |
| `central_equivalence.json` | L2-C vs L2-U equivalence per stratum (cases 4–5 and 12–14), Holm-adjusted TOST |
| `gate_decisions_summary.csv`, `switching_checks.csv` | Gate decisions by scope, action and source; matched switching counts |
| `estimator_margin_coverage.csv` | Closed-loop estimator error against the gate margin (coverage, worst case) |
| `execution_safety.csv`, `case15_paired_safety.json` | Execution-time safety and the paired case-15 test (60 pairs) |
| `ai_eval_forecast.csv`, `ai_eval_overload.csv` | Offline AI evaluation on the held-out scenarios |
| `pilot/` | Pilot variance and sample-size estimates (provenance only) |
| `figures/`, `logs/`, `timeseries/` | Plots, per-decision logs and 1-minute traces (large) |

`.md` files open in any text editor. To repeat only the final check:

```bash
.venv/bin/python check_results.py full
```

## Packaged results

When the run finishes, `results_to_send_full.zip` (reports, tables, figures, manifests) and `results_logs_full.zip` (per-decision logs) appear next to this README. The 1-minute traces and the model binary stay on your machine.

## Commands without the launchers

The `.sh` files are thin wrappers. The same steps by hand:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest -q
.venv/bin/python run_study.py quick
.venv/bin/python run_study.py full --workers 6
```

`run_all.py` remains available for single stages (`--stage 1|2|3|pilot`).

## Study matrix

| Level | Policy and interface | Cases |
| --- | --- | --- |
| L0 | No control, direct ideal measurements | 1–11 |
| L1 | Conventional shedding, deferral and restoration, direct ideal measurements | 1–11 |
| L1-P2 | L1 with noisy measurements and simulated communication | 1–14 |
| L2-R | Heuristic phase switching with the calibrated electrical gate | 1–14 |
| L2 | AI-assisted phase switching with the calibrated electrical gate | 1–15 |
| L2-U | L2 candidate policy with electrical verification disabled (eligibility, interlocks, timing still active) | 1–15 |
| L2-C | Centralized reference: feeder-wide power-flow ranking of single-node transfers, electrical verification disabled | 1–14 |

Full mode: 24-hour episodes, 1 s steps, 20 test seeds per case for cases 1–14 and 60 paired seeds for case 15.
All paired levels use the same case and seed. Test seeds are the 1,900,000 series, independent of the archived
900,000-series study and of the 1,400,000-series pilot.

## Limits of what the simulation shows

The gate is a calibrated sensitivity model checked against a one-second plant simulation. It does not model
switching transients or certify safety. Raspberry Pi and ESP32-S3 timing, memory and power, real MQTT behaviour and
hardware fallback remain laboratory work. `DEVELOPMENT_NOTES.md` is kept for provenance.
