# ArrayRecord Profiling Design Document

## Part 1: USE Method Background Profiler

### 1. Physical Resource Priorities

When profiling the `ArrayRecord` repository, an efficient data format system for ML/TensorFlow workloads, the physical resources must be prioritized based on how the application interacts with the underlying OS.

**Highly Relevant Physical Resources:**
- **Storage Devices (I/O):** Operations consist of heavy sequential reads and parallel writes of chunks. We need to measure SATA/NVMe drive performance.
- **CPU:** Decompressing/compressing data chunks (e.g., ZSTD, Snappy, LZ4) and computing checksums consumes significant compute cycles.
- **Memory (RAM):** Chunk buffering and pagecaching place a heavy load on memory allocators and kernel caches.

**Less Relevant Physical Resources:**
- **Interconnects (PCIe / QPI):** While data travels over PCIe to NVMe or NICs, bottlenecks are typically exposed first via Storage or Network Saturation metrics. We will exclude this from primary profiling unless deep-dive storage metrics point to a bus saturation issue.
- **Accelerators (GPUs/TPUs):** ArrayRecord is historically a data-loading and preprocessing library running on host CPUs, not directly executing on compute accelerators. 
- **Network:** Only relevant if ArrayRecord reads/writes from object storage or distributed file systems (GCS, AWS S3). We use a local file system for our tests.

### 2. Profiling Target Attachment Mechanism

The profiling tool needs a flexible way to "attach" to the software under test. To allow for continuous extraction without hardcoding paths, the tool will support three primary attachment modes:
1. **PID-Based Attachment (`--pid <PID>`):** The user provides the Process ID of an already running software process. The daemon will monitor `/proc/<PID>` and pass the `-p <PID>` flag to `perf` and `eBPF` tools. This is ideal for long-running services.
2. **Command Wrapping (`--cmd "<command>"`):** The profiling tool launches the software itself (e.g., `profiler --cmd "python train.py"`). The tool extracts the child process's PID programmatically, making it perfect for benchmarking short scripts or test suites from start to finish.
3. **System-Wide Profiling (`--all-cpus`):** No specific PID is targeted; the daemon intercepts system-wide metrics (e.g., using `perf record -a`). This is useful for capturing OS-level noise, page cache behaviors, or background IO threads that might not be directly nested under the ArrayRecord process tree.

### 3. USE Metrics Extraction Design

We will implement a background daemon (e.g., a Python script wrapping `perf` and bash tools) that periodically scrapes utilization, saturation, and error metrics across the critical components, saving them into a detailed JSON-lines log (`use_metrics.log`).

#### CPU
- **Utilization:** Scrape per-CPU usage. Tool: `mpstat 1` or `perf stat -a -e cycles,instructions`.
- **Saturation:** Measure thread scheduling delays and run queue length. Tool: `vmstat 1` (the `r` column) or `perf sched`.
- **Errors:** Machine check exceptions or throttling. Tool: `perf stat -a -e mce:machine_check_polling` or check `dmesg`/`/sys/devices/system/cpu/`.

#### Memory
- **Utilization:** Scrape available RAM vs Page Cache usage. Tool: `free -m` or `/proc/meminfo`.
- **Saturation:** Paging/Swapping and OOM events. Minor/Major page faults. Tool: `vmstat 1` (the `si`/`so` columns), `perf stat -e page-faults`.
- **Errors:** Failed allocations or OOM killer invocations. Tool: `dmesg | grep -i oom`.

#### Storage I/O
- **Utilization:** Disk busy time percentage. Tool: `iostat -xz 1` (`%util` column).
- **Saturation:** Block I/O wait queue length. Tool: `iostat -xz 1` (`aqu-sz` or `avgqu-sz`).
- **Errors:** I/O errors and aborted commands. Tool: Scrape `/sys/devices/.../ioerr_cnt` or `dmesg`.

#### Detailed Log Output Format
The agent will poll these continuously (e.g., 99 Hertz) and append to a centralized log formatted logically:

```json
{
  "timestamp": "2026-03-16T15:30:00Z",
  "resource": "cpu",
  "utilization": {"cpu0": 85.2, "cpu1": 42.1},
  "saturation": {"run_queue": 4},
  "errors": {"mce": 0}
}
```

---

### 4. Configuration and Hyper-parameters

The profiling script will be highly configurable via a YAML file or CLI arguments, adapting to different workloads and performance overhead tolerances:

- **`sampling_rate_hz` (Valid Range: 1 - 999):** 
  - *Purpose:* Determines how often stack traces and CPU metrics are sampled using `perf`. 
  - *Default:* `99` (Hertz). We use odd numbers to avoid lockstep sampling with system timers (e.g., periodic 100Hz interrupts). Higher rates yield better precision but increase CPU overhead and log file size.
- **`use_polling_interval_sec` (Valid Range: 0.1 - 10):**
  - *Purpose:* The frequency at which the script queries OS system counters (like `/proc/meminfo`, `vmstat`) to output block USE metrics.
  - *Default:* `1.0` seconds. Values below 1s (e.g., `0.1s`) offer high resolution micro-burst detection but create massive json-lines files.
- **`output_dir`:**
  - *Purpose:* The directory path where the raw `.perf` data, the `use_metrics.log`, and the generated `.svg` graphs are stored.
  - *Default:* `./profiling_results_<timestamp>/`
- **`profiling_duration_sec` (Valid Range: 0 - unlimited):**
  - *Purpose:* How long the daemon should run before automatically gracefully shutting down, generating reports, and exiting. `0` indicates running until the attached PID exits or a manual `CTRL+C`.
- **`target_pid` / `target_cmd`:**
  - *Purpose:* As discussed in Section 2, specifies the exact process tree to isolate the metrics. 
- **`enable_ebpf_io` (Boolean):**
  - *Purpose:* Whether to initialize the `bpftrace`/`bcc` scripts for micro-latency tracking (Frequency Trails). Requires root/sudo capabilities. *Default:* `false`.

---

## Part 2: Automated Performance Visualization Pipeline

To correlate ArrayRecord performance anomalies with actual code paths, we will design an automated tool (e.g., a bash/Python pipeline) that consumes both the coarse-grained USE metric logs and high-frequency `perf` profiles. 

The program pipeline executes three distinct visualization workflows:

### 1. Flame Graphs (CPU Hotspots)
**Purpose:** Understand exactly which ArrayRecord C++/Python functions are consuming CPU cycles during high Utilization phases.

**Design & Execution:**
1. **Profiling:** The automated script runs `perf record -F 99 -a -g -- sleep 60` to sample stack traces across all CPUs at 99 Hertz for 60 seconds (or targets the specific ArrayRecord `PID`).
2. **Processing:** The script executes:
   ```bash
   perf script > out.perf
   ./stackcollapse-perf.pl out.perf > out.folded
   ./flamegraph.pl out.folded > array_record_cpu.svg
   ```
3. **Analysis:** The resulting interactive SVG allows engineers to spot bottlenecks (e.g., `snappy::Compress` or `memcpy`) by looking at the widest boxes at the top of the flames.

### 2. Flame Scope (Subsecond Perturbations)
**Purpose:** Identify periodic stalls, variance, or micro-bursts of CPU usage that get washed out in a standard Flame Graph. For example, if ArrayRecord stutters every 5 seconds due to a blocked thread or GC, Flame Scope reveals it.

**Design & Execution:**
1. **Profiling:** The script runs `perf record -F 49 -a -g -- sleep 300` to capture a longer 5-minute profile at a slightly lower frequency.
2. **Processing:** The script converts the profile via `perf script` and feeds the raw text into the FlameScope tool's input directory.
   ```bash
   perf script > /path/to/flamescope/examples/array_record.perf
   ```
3. **Visualization:** FlameScope generates a subsecond-offset heat map UI. By plotting 1-second columns containing 20ms slices, we can spot patterns:
   - *Intense red horizontal lines:* A single active thread blocking others.
   - *Periodic vertical dark columns:* Background batch-flush tasks executing every 'N' seconds.
4. **Targeted Flame Graphs:** The system will automatically let the user select the anomalous 1-second burst from the heat map to generate a micro-Flame Graph just for that moment in time.

### 3. Frequency Trails (Latency Distributions)
**Purpose:** Understand latency outliers for Storage I/O. When ArrayRecord reads chunks, average latency hides the tail latencies (outliers) that causes throughput degradation.

**Design & Execution:**
1. **Profiling:** Instead of `perf`, the script will utilize eBPF (e.g., `bpftrace` or `biolatency` from `bcc-tools`) to capture a histogram of block device I/O latency distribution per second.
   ```bash
   bpftrace -e 'tracepoint:block:block_rq_issue { @start[args->dev, args->sector] = nsecs; } tracepoint:block:block_rq_complete /@start[args->dev, args->sector]/ { @usecs = hist((nsecs - @start[args->dev, args->sector]) / 1000); delete(@start[args->dev, args->sector]); }'
   ```
2. **Processing Data:** The tool extracts this histogram data (e.g., counts of I/O operations taking 1ms, 5ms, 10ms, etc.).
3. **Visualization (Frequency Trails):**
   - We plot a staggering, overlapping plot of these density trails (similar to waterfall plots).
   - If the trail is near zero, no line is drawn.
   - We can identify disk cache hits (spikes near 0ms) and actual rotational/NVMe latency (spikes near 1-5ms). Extreme tail outliers appear clearly as bumps far to the right. 
   - We plot multiple traces (e.g. one for each second of the ArrayRecord job) to see how the distribution changes when sequential read buffers are exhausted.
