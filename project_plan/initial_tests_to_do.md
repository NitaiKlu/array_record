# Implementation To-Do List: ArrayRecord Initial Tests

Based on the `initial_test_plan.md`, this checklist provides specific, actionable steps for implementing the performance benchmarks.

## Phase 1: Environment Setup & Tooling
- [ ] **Step 1.1**: Create a `requirements.txt` file containing the necessary packages:
  - `array_record`
  - `datasets` (for HuggingFace downloads)
  - `numpy` (for random index generation)
  - `tqdm` (for progress bars)
- [ ] **Step 1.2**: Create and activate a Python virtual environment, then run `pip install -r requirements.txt`.
- [ ] **Step 1.3**: Set up the initial file scaffolding:
  - `dataset_loader.py`
  - `profiler.py`
  - `run_benchmarks.py`
  - A directory `data/` for local cache (ensure `.gitignore` ignores large data files).

## Phase 2: Implement the Data Loader Module (`dataset_loader.py`)
- [ ] **Step 2.1**: Implement `fetch_wikitext_103(num_records)`:
  - Use `datasets.load_dataset('Salesforce/wikitext', 'wikitext-103-raw-v1', split='train')`.
  - Filter out completely empty lines.
  - Encode text records to raw UTF-8 `bytes`.
  - Truncate or limit the dataset to exactly `num_records` (**500,000** normally, or **10,000** in laptop mode).
  - Return: A list/generator of `bytes` and the `total_original_bytes` (sum of lengths).
- [ ] **Step 2.2**: Implement `fetch_food101(num_records)`:
  - Use `datasets.load_dataset('food101', split='train')`.
  - Extract the raw, pre-compressed JPEG data as `bytes`.
  - Truncate or limit the dataset to exactly `num_records` (**100,000** normally, or **1,000** in laptop mode).
  - Return: A list/generator of `bytes` and the `total_original_bytes`.

## Phase 3: Implement the Slim Profiling Module (`profiler.py`)
- [ ] **Step 3.1**: Create a context manager (`BenchmarkTimer`) wrapping:
  - `time.perf_counter()` to precisely measure elapsed time for the enclosed block.
  - Calculation logic: Input the record count to compute **QPS** (records/sec), and processed bytes to calculate **Throughput (MB/s)**.
- [ ] **Step 3.2**: Create a `log_results()` function:
  - Format the final output metrics nicely into the terminal.
  - Compute the averages across all epochs at the end of the test run.

## Phase 4: Implement the Benchmark Runners (`run_benchmarks.py`)
- [ ] **Step 4.1**: Implement Test A: Text - Random Flow (`group_size:1, zstd:3`)
  - **Write**: Initialize `ArrayRecordWriter(path, 'group_size:1,zstd:3')`. Write the Text data. Record the final file size locally to calculate *Storage Efficiency*.
  - **Read**: Use `numpy.random.choice()` to pick unique integer indices amounting to **20% of the dataset size**.
  - **Read Profiled**: Instantiate `ArrayRecordReader`. Call `reader.read(random_indices_list)`. Wrap this specific call in the `BenchmarkTimer`.
- [ ] **Step 4.2**: Implement Test B: Text - Sequential Flow (`group_size:256, zstd:3`)
  - **Write**: Initialize `ArrayRecordWriter(path, 'group_size:256,zstd:3')`. Write Text data.
  - **Read**: Initialize `ArrayRecordReader` with `readahead_buffer_size:16M,max_parallelism:8` for full scale, or `readahead_buffer_size:2M,max_parallelism:2` for laptop mode.
  - **Read Profiled**: Write a `for _ in range(num_records): reader.read()` loop. Wrap the loop in `BenchmarkTimer`.
- [ ] **Step 4.3**: Implement Test C: Image - Random Flow (`group_size:1, uncompressed`)
  - **Write**: Initialize `ArrayRecordWriter(path, 'group_size:1,uncompressed')`. Write Image JPEGs.
  - **Read**: Use `numpy` to generate **20% of unique integers**.
  - **Read Profiled**: Open `ArrayRecordReader`, call batch lookup, wrap in profile timer.
- [ ] **Step 4.4**: Implement Test D: Image - Sequential Flow (`group_size:256, uncompressed`)
  - **Write**: Initialize `ArrayRecordWriter(path, 'group_size:256,uncompressed')`. Write Image JPEGs.
  - **Read Profiled**: Re-use the configured read-ahead buffer with `ArrayRecordReader`; sequentially iterate and time the read block.

## Phase 5: Test Execution and Report Orchestration
- [ ] **Step 5.1**: Implement `main()` in `run_benchmarks.py` using `argparse`. Support an `--laptop` flag (defaulting to True) to inject the laptop-mode scale limits.
- [ ] **Step 5.2**: Add an unprofiled "warm-up" parameter (run the first 10% records of each test once) to avoid skewing initial I/O readings or caching initialization.
- [ ] **Step 5.3**: Construct an "Epoch Loop". Run the profiled read segments of Tests A, B, C, and D for **2 iterations** (laptop mode) or **5 iterations** (full scale).
- [ ] **Step 5.4**: Aggregate the results (Averages across the runs) and compile an automated Markdown summary report mapping QPS, MB/s, and Compression Ratio to each Configuration.
