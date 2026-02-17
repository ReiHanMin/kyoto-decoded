"""
Pipeline orchestrator for Kyoto Decoded automated monitoring.

Runs all 18 analysis scripts in dependency order, with incremental execution,
checkpointing, error handling, and optional snapshot/report generation.

Usage:
    python scripts/run_pipeline.py                  # Full pipeline run
    python scripts/run_pipeline.py --resume          # Resume from checkpoint
    python scripts/run_pipeline.py --skip-fetch      # Use cached data
    python scripts/run_pipeline.py --stage fetch     # Run single stage
    python scripts/run_pipeline.py --step compute_signals  # Run single step
    python scripts/run_pipeline.py --dry-run         # Show plan, don't execute
    python scripts/run_pipeline.py --force           # Ignore timestamps
    python scripts/run_pipeline.py --no-snapshot     # Skip snapshots
    python scripts/run_pipeline.py --no-report       # Skip change/intelligence reports
"""

import argparse
import json
import logging
import os
import subprocess
import sys
import time
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))

from pipeline_config import (
    DATA_DIR, SCRIPTS_DIR, PIPELINE_RUNS_DIR,
    PIPELINE_STATE_PATH, PIPELINE_STEPS,
)


# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------
def setup_logging(run_id):
    """Configure dual logging to stdout and log file."""
    os.makedirs(PIPELINE_RUNS_DIR, exist_ok=True)
    log_path = os.path.join(PIPELINE_RUNS_DIR, f"{run_id}.log")

    logger = logging.getLogger("pipeline")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter("%(asctime)s  %(message)s", datefmt="%H:%M:%S")

    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(sh)

    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    return logger, log_path


# ---------------------------------------------------------------------------
# Pipeline state (checkpoint)
# ---------------------------------------------------------------------------
def load_state():
    """Load pipeline state from checkpoint file."""
    if os.path.isfile(PIPELINE_STATE_PATH):
        with open(PIPELINE_STATE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return None


def save_state(state):
    """Write pipeline state to checkpoint file."""
    state["last_updated"] = datetime.now().isoformat(timespec="seconds")
    with open(PIPELINE_STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Incremental execution
# ---------------------------------------------------------------------------
def should_skip_step(step, force=False, skip_fetch=False):
    """Check if step can be skipped based on file timestamps."""
    if force:
        return False, "forced"

    if step["stage"] == "fetch":
        if skip_fetch:
            # Check outputs exist
            for out in step["outputs"]:
                if not os.path.exists(os.path.join(DATA_DIR, out)):
                    return False, "cached output missing"
            return True, "skip-fetch (using cached)"
        return False, "fetch always runs"

    if not step["can_skip_if_cached"]:
        return False, "not cacheable"

    # Check all outputs exist
    for out in step["outputs"]:
        if not os.path.exists(os.path.join(DATA_DIR, out)):
            return False, f"output missing: {out}"

    # Check all outputs are newer than all inputs
    output_times = []
    for out in step["outputs"]:
        output_times.append(os.path.getmtime(os.path.join(DATA_DIR, out)))
    oldest_output = min(output_times)

    for inp in step["inputs"]:
        inp_path = os.path.join(DATA_DIR, inp)
        if os.path.exists(inp_path):
            if os.path.getmtime(inp_path) > oldest_output:
                return False, f"input newer: {inp}"

    return True, "outputs up to date"


# ---------------------------------------------------------------------------
# Step execution
# ---------------------------------------------------------------------------
def run_step(step, logger):
    """Run a single pipeline step as a subprocess."""
    script_path = os.path.join(SCRIPTS_DIR, step["script"])

    if not os.path.isfile(script_path):
        return {
            "success": False,
            "error": f"Script not found: {step['script']}",
            "duration_s": 0,
        }

    start = time.time()
    try:
        result = subprocess.run(
            [sys.executable, script_path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
            cwd=BASE_DIR,
        )
        duration = round(time.time() - start, 1)

        if result.stdout.strip():
            for line in result.stdout.strip().split("\n"):
                logger.info(f"    {line}")
        if result.stderr.strip():
            for line in result.stderr.strip().split("\n"):
                logger.info(f"    STDERR: {line}")

        if result.returncode != 0:
            return {
                "success": False,
                "error": f"Exit code {result.returncode}",
                "duration_s": duration,
            }

        return {"success": True, "duration_s": duration}

    except subprocess.TimeoutExpired:
        duration = round(time.time() - start, 1)
        return {
            "success": False,
            "error": "Timeout after 600s",
            "duration_s": duration,
        }
    except Exception as e:
        duration = round(time.time() - start, 1)
        return {
            "success": False,
            "error": str(e),
            "duration_s": duration,
        }


def run_fetch_with_retry(step, logger, max_retries=3):
    """Run a fetch step with retry and fallback to cached data."""
    for attempt in range(max_retries):
        result = run_step(step, logger)
        if result["success"]:
            return result

        if attempt < max_retries - 1:
            wait = 5 * (3 ** attempt)  # 5s, 15s, 45s
            logger.info(f"    Retry {attempt + 1}/{max_retries} in {wait}s...")
            time.sleep(wait)

    # All retries failed — check for cached output
    all_cached = all(
        os.path.exists(os.path.join(DATA_DIR, f))
        for f in step["outputs"]
    )
    if all_cached:
        logger.info(f"    WARNING: Fetch failed, using cached data for {step['name']}")
        return {
            "success": True,
            "duration_s": result["duration_s"],
            "warning": "Using cached data after fetch failure",
        }

    return result


def validate_step_outputs(step):
    """Basic validation of step outputs."""
    issues = []
    for out in step["outputs"]:
        path = os.path.join(DATA_DIR, out)
        if not os.path.exists(path):
            issues.append(f"Missing: {out}")
            continue
        if os.path.getsize(path) == 0:
            issues.append(f"Empty: {out}")
            continue
        if out.endswith(".geojson") or out.endswith(".json"):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if out.endswith(".geojson") and not data.get("features"):
                    issues.append(f"No features: {out}")
            except json.JSONDecodeError as e:
                issues.append(f"Invalid JSON: {out} ({e})")
    return issues


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------
def run_pipeline(args):
    run_id = datetime.now().strftime("%Y-%m-%dT%H-%M-%S")
    logger, log_path = setup_logging(run_id)

    logger.info("=" * 70)
    logger.info("KYOTO DECODED — AUTOMATED PIPELINE")
    logger.info("=" * 70)
    logger.info(f"  Run ID:    {run_id}")
    logger.info(f"  Log file:  {log_path}")
    logger.info(f"  Mode:      {'DRY RUN' if args.dry_run else 'LIVE'}")
    if args.skip_fetch:
        logger.info("  Fetching:  SKIPPED (using cached data)")
    if args.force:
        logger.info("  Incremental: DISABLED (force re-run)")
    if args.stage:
        logger.info(f"  Stage filter: {args.stage}")
    if args.step:
        logger.info(f"  Step filter:  {args.step}")

    # Determine steps to run
    steps = PIPELINE_STEPS[:]
    if args.stage:
        steps = [s for s in steps if s["stage"] == args.stage]
    if args.step:
        steps = [s for s in steps if s["name"] == args.step]

    if not steps:
        logger.info("\n  No matching steps found.")
        return

    # Resume from checkpoint
    completed_steps = set()
    if args.resume:
        state = load_state()
        if state and state.get("status") == "in_progress":
            completed_steps = set(state.get("completed_steps", []))
            logger.info(f"\n  Resuming from checkpoint: {len(completed_steps)} steps completed")
        else:
            logger.info("\n  No checkpoint to resume from. Starting fresh.")

    # Initialise pipeline state
    state = {
        "run_id": run_id,
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "status": "in_progress",
        "completed_steps": list(completed_steps),
        "current_step": None,
        "failed_step": None,
        "error_message": None,
        "step_results": {},
    }

    # Pre-run snapshot
    if not args.dry_run and not args.no_snapshot:
        logger.info("\n  Creating pre-run snapshot...")
        from snapshot_manager import create_snapshot
        create_snapshot(label="pre-pipeline-run")

    # Execute steps
    logger.info(f"\n  Pipeline: {len(steps)} steps")
    logger.info("  " + "─" * 66)

    total_start = time.time()
    steps_run = 0
    steps_skipped = 0
    steps_failed = 0

    for i, step in enumerate(steps, 1):
        name = step["name"]
        stage = step["stage"]

        # Skip if already completed (resume mode)
        if name in completed_steps:
            logger.info(f"  [{i:>2}/{len(steps)}] {name:<30} RESUMED (already done)")
            steps_skipped += 1
            continue

        # Check incremental skip
        skip, reason = should_skip_step(step, force=args.force,
                                         skip_fetch=args.skip_fetch)
        if skip:
            logger.info(f"  [{i:>2}/{len(steps)}] {name:<30} SKIPPED ({reason})")
            state["completed_steps"].append(name)
            state["step_results"][name] = {
                "success": True, "skipped": True, "reason": reason,
            }
            steps_skipped += 1
            if not args.dry_run:
                save_state(state)
            continue

        if args.dry_run:
            logger.info(f"  [{i:>2}/{len(steps)}] {name:<30} WOULD RUN ({reason})")
            continue

        # Execute
        logger.info(f"  [{i:>2}/{len(steps)}] {name:<30} RUNNING...")
        state["current_step"] = name
        save_state(state)

        if stage == "fetch":
            result = run_fetch_with_retry(step, logger)
            # Small delay between fetch steps to be nice to APIs
            if result["success"] and i < len(steps):
                next_step = steps[i] if i < len(steps) else None
                if next_step and next_step["stage"] == "fetch":
                    time.sleep(3)
        else:
            result = run_step(step, logger)

        state["step_results"][name] = result

        if result["success"]:
            # Validate outputs
            issues = validate_step_outputs(step)
            if issues:
                logger.info(f"    VALIDATION WARNING: {'; '.join(issues)}")

            dur = result["duration_s"]
            warn = " (cached fallback)" if result.get("warning") else ""
            logger.info(f"  {'':>36} DONE in {dur}s{warn}")
            state["completed_steps"].append(name)
            steps_run += 1
            save_state(state)
        else:
            logger.info(f"  {'':>36} FAILED: {result['error']}")
            state["failed_step"] = name
            state["error_message"] = result["error"]
            state["status"] = "failed"
            save_state(state)
            steps_failed += 1
            logger.info(f"\n  Pipeline stopped at '{name}'. Fix the issue and run with --resume.")
            break

    total_duration = round(time.time() - total_start, 1)

    if args.dry_run:
        logger.info("\n  Dry run complete. No changes made.")
        return

    # Post-run snapshot + reports
    if steps_failed == 0 and not args.step and not args.stage:
        if not args.no_snapshot:
            logger.info("\n  Creating post-run snapshot...")
            from snapshot_manager import create_snapshot
            create_snapshot(label="post-pipeline-run")

        if not args.no_report:
            logger.info("\n  Running change detection...")
            detect_result = subprocess.run(
                [sys.executable, os.path.join(SCRIPTS_DIR, "detect_changes.py")],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=120, cwd=BASE_DIR,
            )
            if detect_result.returncode == 0:
                for line in detect_result.stdout.strip().split("\n"):
                    logger.info(f"    {line}")
            else:
                logger.info(f"    WARNING: Change detection failed: {detect_result.stderr[:200]}")

            logger.info("\n  Building longitudinal trends...")
            longitudinal_result = subprocess.run(
                [sys.executable, os.path.join(SCRIPTS_DIR, "build_longitudinal.py")],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=120, cwd=BASE_DIR,
            )
            if longitudinal_result.returncode == 0:
                for line in longitudinal_result.stdout.strip().split("\n"):
                    logger.info(f"    {line}")
            else:
                logger.info(f"    WARNING: Longitudinal analysis failed: {longitudinal_result.stderr[:200]}")

            logger.info("\n  Generating intelligence report...")
            report_result = subprocess.run(
                [sys.executable, os.path.join(SCRIPTS_DIR, "generate_report.py")],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=120, cwd=BASE_DIR,
            )
            if report_result.returncode == 0:
                for line in report_result.stdout.strip().split("\n"):
                    logger.info(f"    {line}")
            else:
                logger.info(f"    WARNING: Report generation failed: {report_result.stderr[:200]}")

        state["status"] = "completed"
        save_state(state)

    # Summary
    logger.info("\n  " + "─" * 66)
    logger.info(f"  SUMMARY")
    logger.info(f"  Status:   {state['status'].upper()}")
    logger.info(f"  Steps:    {steps_run} run, {steps_skipped} skipped, {steps_failed} failed")
    logger.info(f"  Duration: {total_duration}s")
    logger.info(f"  Log:      {log_path}")
    if state.get("failed_step"):
        logger.info(f"  Failed:   {state['failed_step']} — {state['error_message']}")
    logger.info("=" * 70)


def main():
    parser = argparse.ArgumentParser(
        description="Kyoto Decoded automated pipeline orchestrator"
    )
    parser.add_argument("--resume", action="store_true",
                        help="Resume from last checkpoint")
    parser.add_argument("--skip-fetch", action="store_true",
                        help="Skip fetch steps, use cached data")
    parser.add_argument("--stage",
                        choices=["fetch", "process", "analyze", "model"],
                        help="Run only steps in this stage")
    parser.add_argument("--step", help="Run a single named step")
    parser.add_argument("--force", action="store_true",
                        help="Ignore timestamps, re-run everything")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show execution plan without running")
    parser.add_argument("--no-snapshot", action="store_true",
                        help="Skip snapshot creation")
    parser.add_argument("--no-report", action="store_true",
                        help="Skip change detection and report generation")

    args = parser.parse_args()
    run_pipeline(args)


if __name__ == "__main__":
    main()
