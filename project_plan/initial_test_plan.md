# ArrayRecord Initial Test Plan

## 1. Overview
The goal of this test plan is to establish a rigorous methodology for evaluating the performance of the ArrayRecord serialization format under basic access patterns. We will profile writing to and reading from `ArrayRecord` files on a **local disk** (e.g., NVMe SSD) utilizing two distinct data types: Text and pre-compressed Image data.

---

## 2. Test Configurations & Rationale

### 2.1 Data Types & Selected Compression Algorithms
Based on the ArrayRecord architectural characteristics (per `core_concepts.md`), the single optimal compression configuration has been selected for each test track:

1.  **Textual Data**: **`zstd:3`**
    *   *Rationale*: Text is highly compressible. Zstandard (zstd) at level 3 is the default in ArrayRecord and offers an optimal balance between high compression ratio (saving disk space and I/O operations) and fast decompression speed, preventing CPU bottlenecks during read operations.
2.  **Image Data (JPEG/PNG)**: **`uncompressed`**
    *   *Rationale*: JPEG and PNG formats are inherently pre-compressed using format-specific algorithms. Applying a generic compression routine (like zstd or brotli) on top of them consumes heavy CPU cycles but yields marginal-to-zero reduction in file size. Storing them `uncompressed` bypasses unnecessary CPU overhead and relies purely on RAW disk I/O, which is the most performant approach for natively compressed media.

### 2.2 Access Patterns & Rationale
The core workflow involves populating the `ArrayRecord` file (Write Phase) and profiling its data retrieval (Read Phase).

*   **Random Access Workflow**:
    *   **Write Config**: `group_size:1`
        *   *Rationale*: Crucial for random point-lookups. Ensures we decompress exactly and only the record we requested without wasting CPU cycles decompressing neighboring items.
*   **Sequential Access Workflow**:
    *   **Write Config**: `group_size:256`
        *   *Rationale*: Consolidates records into larger chunks, drastically maximizing the compression ratio and amortizing I/O costs across bulk lookups.
    *   **Read Config**: `readahead_buffer_size:16777216, max_parallelism:8`
        *   *Rationale*: Sequential reading is 100% predictable. Employing read-ahead features buffers up to 16MB of data using 8 dedicated C++ background threads. This ensures the decompression pipeline is continuously feeding the main Python thread, masking synchronous I/O blocks perfectly.

---

## 3. Dataset Selection

To ensure realistic, scalable, and computationally reproducible tests, the following publicly available datasets will be utilized (easily fetched via the HuggingFace `datasets` library).

### 3.1 Text Dataset: WikiText-103 (`alesforce/wikitext`)
*   **Description**: A collection of over 100 million tokens extracted from verified "Good" and "Featured" articles on Wikipedia.
*   **Characteristics**: Real-world, variable-length text records with diverse vocabulary. Highly compressible.
*   **Scale**: The `train` split contains ~1.8 million records (hundreds of MBs). Large enough to overwhelm native OS RAM caching and provide stable, isolated I/O metrics across iterations.

### 3.2 Image Dataset: Food-101 (`food101`)
*   **Description**: A dataset containing 101 food categories, with 101,000 images in total.
*   **Characteristics**: Images are natively stored in JPEG format. Colorful, high-entropy, and fully pre-compressed.
*   **Scale**: The dataset is roughly 5GB. Writing 100,000 records of standard image sizes will push the NVMe drive to demonstrate pure I/O bounds without CPU compression interference.

### 3.3 Scale Configurations (Laptop Mode)
To allow for rapid development and testing on constrained hardware, the suite must support a configurable `--laptop` mode flag, which should be **enabled by default**.

*   **Laptop Mode (Default)**:
    *   Text Records: 10,000
    *   Image Records: 1,000
    *   Sequential Read-Ahead: 2MB (with `max_parallelism: 2`)
    *   Measured Epochs: 2
*   **Full Scale Mode** (`--no-laptop`):
    *   Text Records: 500,000
    *   Image Records: 100,000
    *   Sequential Read-Ahead: 16MB (with `max_parallelism: 8`)
    *   Measured Epochs: 5

---

## 4. Test Architecture & Implementation

Running the experiments requires three primary modules: **Data Preparation**, **Workload Execution (Writer/Reader)**, and **Profiling/Telemetry**.

### 4.1 Module 1: The Data Loader
A Python module (`dataset_loader.py`) that utilizes the `datasets` library to pull the selected datasets and format them into an iterable stream of pure `bytes` (e.g., UTF-8 encoding strings, or yielding raw JPEG bytes). Pre-caching these to disk is mandatory so that remote download latencies do not pollute local ArrayRecord I/O measurements.

### 4.2 Module 2: The Benchmark Runners
We will implement a parameterized Python test suite (e.g., `run_benchmarks.py`) combining the Data, Compressors, and Access options into **4 core tests**:

1.  **Test A: Text - Random Flow**
    *   *Write*: Init `ArrayRecordWriter` with `'group_size:1, zstd:3'`. Write the Text records (10k or 500k).
    *   *Read*: Generate random distinct indices using `numpy.random` (20% of the dataset size). Fetch records using batched lookup `reader.read(random_indices_list)`.
2.  **Test B: Text - Sequential Flow**
    *   *Write*: Init `ArrayRecordWriter` with `'group_size:256, zstd:3'`. Write the Text records.
    *   *Read*: Init `ArrayRecordReader` with the configured `readahead_buffer_size` and `max_parallelism` (based on Laptop mode). Process linearly via a standard loop calling `reader.read()`.
3.  **Test C: Image - Random Flow**
    *   *Write*: Init `ArrayRecordWriter` with `'group_size:1, uncompressed'`. Write Image records (1k or 100k).
    *   *Read*: Fetch random indices (20% sample) using batched lookups.
4.  **Test D: Image - Sequential Flow**
    *   *Write*: Init `ArrayRecordWriter` with `'group_size:256, uncompressed'`. Write the Image records.
    *   *Read*: Linear sequential block read using the configured read-ahead buffer.

### 4.3 Module 3: Profiling & Performance Counters
We need a standardized profiling wrapper to consistently log and print:
*   **QPS (Queries Per Second)**: Primary read metric (records / seconds).
*   **Throughput (MB/s)**: Primary write metric (Total bytes processed / seconds).
*   **Storage Efficiency**: Final `.array_record` file size (MB) vs raw unencoded data size (MB).
*   **Hardware Counters**: Utilizing the `psutil` and `time.perf_counter` libraries to capture CPU utilization (identifying decompression choke points) and memory RAM consumption (validating the `in_memory` index footprint during random lookups).

### 4.4 Execution Steps
1.  **Setup**: Install requirements (`pip install datasets numpy psutil`).
2.  **Dataset Pre-fetch**: Ensure data exists locally.
3.  **Warm-up Run**: Execute each pipeline iteration once (unmeasured) to initialize Python objects and warm up OS disk controllers.
4.  **Measured Epochs**: Execute each pipeline 5 times. Aggregate average QPS, MB/s, and Peak Memory metrics to establish a reliable baseline.
5.  **Telemetry Review**: Check if CPU utilization maxed out on Test A/B, or if NVMe disk I/O maxed out on Test C/D.
