# Profiler Implementation To-Do List

This document breaks down the implementation of the profiling design (from `profiling.md`) into granular, actionable tasks.

## Phase 1: Project Setup and Configuration Parsing
- [ ] **1.1 Create the main execution entrypoint**
  - Create `profiler.py` (or equivalent shell script) to serve as the main controller.
  - Implement an argument parser (using `argparse` in Python) to accept CLI inputs.
- [ ] **1.2 Parse configuration hyper-parameters**
  - Implement parsing for `--sampling_rate_hz` (default 99, validate range 1-999).
  - Implement parsing for `--use_polling_interval_sec` (default 10.0, validate range 0.1-100).
  - Implement parsing for `--output_dir` (default `./profiling_results_<timestamp>/`).
  - Implement parsing for `--profiling_duration_sec` (default 0).
  - Implement a flag for `--enable_ebpf_io` (default True).
- [ ] **1.3 Create the environment and output directory**
  - Ensure the script validates that required system tools (`perf`, `mpstat`, `vmstat`, `iostat`) are installed on the host.
  - Write a function to create the `output_dir` directory before any profiling begins.

## Phase 2: Target Attachment Mechanism
- [ ] **2.1 Implement PID-Based Attachment (`--pid`)**
  - Ensure the script verifies the PID exists in `/proc/<PID>`.
  - Save the target PID state to be passed to polling tools.
- [ ] **2.2 Implement Command Wrapping (`--cmd`)**
  - Use `subprocess.Popen` to launch the provided command as a background child.
  - Extract the child process's PID programmatically and feed it into the target PID state.
- [ ] **2.3 Implement System-Wide Profiling (`--all-cpus`)**
  - Add logic to skip PID checks if this flag is specified, meaning `-a` will be used in `perf` instead of `-p <PID>`.

## Phase 3: USE Metrics Data Extraction Daemon
- [ ] **3.1 Set up the background thread/process for background scraping**
  - Create an asynchronous loop or a dedicated Python `Thread` that wakes up based on `use_polling_interval_sec`.
- [ ] **3.2 Implement CPU Metric Scraping**
  - *Utilization*: Run `mpstat 1 1` or read `/proc/stat` and extract the values.
  - *Saturation*: Run `vmstat 1 2` and parse the 'r' column (run queue length) from the second line.
  - *Errors*: Run validation on `dmesg` or check `/sys/devices/system/cpu/` for machine check anomalies.
- [ ] **3.3 Implement Memory Metric Scraping**
  - *Utilization*: Read from `/proc/meminfo` or `free -m` to parse 'MemAvailable' and 'Cached'.
  - *Saturation*: Run `vmstat 1 2` and parse 'si' and 'so' (swap in/out).
  - *Errors*: Run `dmesg | grep -i oom` and count occurrences.
- [ ] **3.4 Implement Storage I/O Metric Scraping**
  - *Utilization*: Run `iostat -xz 1 2` and parse the `%util` column for the primary drive.
  - *Saturation*: Parse the `aqu-sz` or `avgqu-sz` column from the same `iostat` output.
  - *Errors*: Read the error counters from `/sys/devices/.../ioerr_cnt` or dmesg if supported.
- [ ] **3.5 Aggregate and Write Output**
  - Structure the gathered block of data into the JSON-lines schema.
  - Append to `<output_dir>/use_metrics.log`.

## Phase 4: High-Frequency Profiling (The Visualization Pipeline Source)
- [ ] **4.1 Launch eBPF target (if enabled)**
  - If `--enable_ebpf_io` is true, launch the `bpftrace` command as a background subprocess.
  - Pipe its stdout directly to `<output_dir>/io_latency_hist.txt`.
- [ ] **4.2 Launch `perf record`**
  - Construct the `perf record` bash command dynamically based on the configuration:
    - `-F <sampling_rate_hz>`
    - `-a` or `-p <PID>`
    - `-g`
    - `-o <output_dir>/perf.data`
    - `-- sleep <profiling_duration_sec>` (if duration is > 0)
  - Execute `perf record` via `subprocess.Popen` in the background.

## Phase 5: Termination and Visualization Generation
- [ ] **5.1 Graceful Cleanup**
  - If duration was 0, listen for `SIGINT` (CTRL+C) or wait for the `--cmd` child process to terminate.
  - Kill the `perf` and `bpftrace` subprocesses gracefully (send `SIGINT`).
  - Join the USE metrics parsing thread.
- [ ] **5.2 Generate Flame Graphs**
  - Verify `perf.data` exists.
  - Run `perf script -i <output_dir>/perf.data > <output_dir>/out.perf`.
  - Download or locate `stackcollapse-perf.pl` and execute it on `out.perf` to create `out.folded`.
  - Download or locate `flamegraph.pl` and execute it on `out.folded` > `<output_dir>/array_record_cpu.svg`.
- [ ] **5.3 Setup FlameScope formatting**
  - Copy or link the raw `out.perf` output into the FlameScope web UI's target examples folder so the user can interactively query the sub-second heat map.
- [ ] **5.4 Generate Frequency Trails (Optional)**
  - If eBPF was enabled, parse the contents of `<output_dir>/io_latency_hist.txt`.
  - Load the histogram data points into a Python visualization script (using `matplotlib` or similar) to stagger and plot the waterfall density graphs.
  - Save the resulting image as `<output_dir>/io_frequency_trails.png`.
