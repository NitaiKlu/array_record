# ArrayRecord Initial Tests Suite

## 1. Directory Overview
The `initial_tests` directory isolates the performance benchmarking workflows for ArrayRecord. It tests pure local-disk serialization performance spanning two different media types (Highly-compressible Text and Uncompressible JPEGs) across Random and Sequential read patterns.

### File Structure
- `run_benchmarks.py`: The main test orchestrator CLI script.
- `dataset_loader.py`: Downloader module responsible for fetching WikiText-103 and Food-101 bytes from HuggingFace.
- `profiler.py`: Houses the minimal `BenchmarkTimer` context manager calculating end-of-run averages for QPS and Throughput (`MB/s`).
- `requirements.txt`: Virtual environment dependencies.
- `data/`: An automatically generated folder storing the physical `.array_record` serialized chunk files written by the suite.

## 2. Test Architectures

The suite runs four isolated modes:

| Test ID | Data Type | Access Pattern | Configuration | Rationale |
| :-- | :-- | :-- | :-- | :-- |
| **A** | **Text** (WikiText) | **Random** | `group_size: 1`, `zstd: 3` | Point lookups require zeroing overhead. Large groups heavily penalize single indexing. ZSTD optimally compresses raw text without killing CPU. |
| **B** | **Text** (WikiText) | **Sequential** | `group_size: 256`, `zstd: 3` | Maximizes text compression via block density. Leverages ArrayRecord's C++ sequential `readahead_buffer` for pipeline throughput. |
| **C** | **Image** (Food101) | **Random** | `group_size: 1`, `uncompressed` | Images are naturally compressed. ZSTD yields 0% benefit but eats CPU cycles. Raw point-lookup minimizes latency. |
| **D** | **Image** (Food101) | **Sequential** | `group_size: 256`, `uncompressed` | Stores raw JPEGs sequentially in large chunks to absolutely saturate local NVMe drives. |

## 3. How to Run & Configure

1. Navigate to the directory and ensure the virtual environment is installed:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Execute the benchmarking suite:
   ```bash
   python run_benchmarks.py
   ```

### Command Line Arguments
The orchestrator leverages `argparse` to isolate components or run at scale:

*   **`--test {a, b, c, d, all}`** (Default: `all`) -> Select a specific test alphabet to run isolated.
*   **`--no-laptop`** -> By default, the suite runs in **Laptop Mode** (10k textual records, 1k images, 2MB read buffer, 2 CPUs, 2 test iterations). Passing `--no-laptop` escalates this to the **Full Scale Benchmark** (500k text, 100k images, 16MB read buffer, 8 CPUs, 5 test iterations) which is intended for heavy server/desktop profiling.
