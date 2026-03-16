import argparse
import os
import numpy as np
from tqdm import tqdm
from array_record.python import array_record_module

from dataset_loader import fetch_wikitext, fetch_food101
from profiler import BenchmarkTimer, log_results

# Disable datasets parallelism warnings
os.environ["TOKENIZERS_PARALLELISM"] = "false"

DATA_DIR = "./data"

def assert_data_integrity(filepath, expected_first_record):
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"ArrayRecord file {filepath} not created!")
        
    reader = array_record_module.ArrayRecordReader(filepath)
    if reader.num_records() == 0:
        raise ValueError(f"ArrayRecord file {filepath} is empty!")
        
    # Read the first underlying chunk/record explicitly
    record = reader.read(0, 1)[0]
    if record != expected_first_record:
        raise ValueError(f"Integrity check failed! Read data does not match for {filepath}")
    print(f" Integrity check passed for {filepath}")

def run_test_a(data, total_bytes, num_records, epochs):
    """Test A: Text - Random Flow (group_size:1, zstd:3)"""
    print(f"\n--- Running Test A: Text Random Flow ---")
    filepath = os.path.join(DATA_DIR, "test_a_text_random.array_record")
    
    # 1. Write Phase
    if not os.path.exists(filepath):
        print(" Writing data...")
        writer = array_record_module.ArrayRecordWriter(filepath, 'group_size:1,zstd:3')
        for record in tqdm(data, desc="Writing"):
            writer.write(record)
        writer.close()
    
    assert_data_integrity(filepath, data[0])
    
    # Calculate sizes
    file_sz_mb = os.path.getsize(filepath) / (1024 * 1024)
    orig_mb = total_bytes / (1024 * 1024)
    comp_ratio = orig_mb / file_sz_mb if file_sz_mb > 0 else 0
    print(f" Storage: Original={orig_mb:.2f}MB, ArrayRecord={file_sz_mb:.2f}MB, Ratio={comp_ratio:.2fx}")

    fetch_count = max(1, int(num_records * 0.20)) # 20% lookup
    results_qps = []
    
    reader = array_record_module.ArrayRecordReader(filepath)
    
    print(" Warming up (unprofiled)...")
    warmup_n = max(1, int(num_records * 0.10))
    dummy_indices = [int(i) for i in np.random.choice(num_records, warmup_n, replace=False)]
    _ = reader.read(dummy_indices)

    # 3. Epoch Loop
    rng = np.random.default_rng(42)
    for epoch in range(epochs):
        indices = [int(i) for i in rng.choice(num_records, fetch_count, replace=False)]
        with BenchmarkTimer(f"Test A Epoch {epoch}", fetch_count) as timer:
            _ = reader.read(indices)
        
        results_qps.append(timer.qps)
        print(f" Epoch {epoch+1}/{epochs}: {timer.qps:.2f} QPS")
        
    return {"Test": "A (Text Random)", "Avg QPS": sum(results_qps) / len(results_qps), "Comp Ratio": comp_ratio}


def run_test_b(data, total_bytes, num_records, epochs, readahead_buffer, max_parallelism):
    """Test B: Text - Sequential Flow (group_size:256, zstd:3)"""
    print(f"\n--- Running Test B: Text Sequential Flow ---")
    filepath = os.path.join(DATA_DIR, "test_b_text_seq.array_record")
    
    if not os.path.exists(filepath):
        print(" Writing data...")
        writer = array_record_module.ArrayRecordWriter(filepath, 'group_size:256,zstd:3')
        for record in tqdm(data, desc="Writing"):
            writer.write(record)
        writer.close()
        
    assert_data_integrity(filepath, data[0])
    
    file_sz_mb = os.path.getsize(filepath) / (1024 * 1024)
    orig_mb = total_bytes / (1024 * 1024)
    comp_ratio = orig_mb / file_sz_mb if file_sz_mb > 0 else 0
    print(f" Storage: Original={orig_mb:.2f}MB, ArrayRecord={file_sz_mb:.2f}MB, Ratio={comp_ratio:.2fx}")

    results_qps = []
    results_mb = []
    
    # Optional unprofiled warmup not ideal for sequential, it ruins the standard cache mechanics 
    # of sequentially iterating from byte 0. We profile directly.

    for epoch in range(epochs):
        # We must re-instantiate the reader to reset the sequential read cursor to 0
        reader = array_record_module.ArrayRecordReader(filepath, f'readahead_buffer_size:{readahead_buffer},max_parallelism:{max_parallelism}')
        
        with BenchmarkTimer(f"Test B Epoch {epoch}", num_records, total_bytes) as timer:
            for _ in range(reader.num_records()):
                _ = reader.read()
                
        results_qps.append(timer.qps)
        results_mb.append(timer.throughput_mb_s)
        print(f" Epoch {epoch+1}/{epochs}: {timer.qps:.2f} QPS | {timer.throughput_mb_s:.2f} MB/s")

    return {"Test": "B (Text Sequential)", "Avg QPS": sum(results_qps) / len(results_qps), "Avg MB/s": sum(results_mb) / len(results_mb), "Comp Ratio": comp_ratio}
    

def run_test_c(data, total_bytes, num_records, epochs):
    """Test C: Image - Random Flow (group_size:1, uncompressed)"""
    print(f"\n--- Running Test C: Image Random Flow ---")
    filepath = os.path.join(DATA_DIR, "test_c_image_random.array_record")
    
    if not os.path.exists(filepath):
        print(" Writing data...")
        writer = array_record_module.ArrayRecordWriter(filepath, 'group_size:1,uncompressed')
        for record in tqdm(data, desc="Writing"):
            writer.write(record)
        writer.close()
        
    assert_data_integrity(filepath, data[0])
    
    file_sz_mb = os.path.getsize(filepath) / (1024 * 1024)
    orig_mb = total_bytes / (1024 * 1024)
    comp_ratio = orig_mb / file_sz_mb if file_sz_mb > 0 else 0
    print(f" Storage: Original={orig_mb:.2f}MB, ArrayRecord={file_sz_mb:.2f}MB, Ratio={comp_ratio:.2fx}")

    fetch_count = max(1, int(num_records * 0.20))
    results_qps = []
    reader = array_record_module.ArrayRecordReader(filepath)
    
    print(" Warming up (unprofiled)...")
    warmup_n = max(1, int(num_records * 0.10))
    dummy_indices = [int(i) for i in np.random.choice(num_records, warmup_n, replace=False)]
    _ = reader.read(dummy_indices)

    rng = np.random.default_rng(42)
    for epoch in range(epochs):
        indices = [int(i) for i in rng.choice(num_records, fetch_count, replace=False)]
        fetched_bytes = sum(len(data[i]) for i in indices)
        
        with BenchmarkTimer(f"Test C Epoch {epoch}", fetch_count, fetched_bytes) as timer:
            _ = reader.read(indices)
            
        results_qps.append(timer.qps)
        print(f" Epoch {epoch+1}/{epochs}: {timer.qps:.2f} QPS | {timer.throughput_mb_s:.2f} MB/s")

    return {"Test": "C (Image Random)", "Avg QPS": sum(results_qps)/len(results_qps), "Comp Ratio": comp_ratio}


def run_test_d(data, total_bytes, num_records, epochs, readahead_buffer, max_parallelism):
    """Test D: Image - Sequential Flow (group_size:256, uncompressed)"""
    print(f"\n--- Running Test D: Image Sequential Flow ---")
    filepath = os.path.join(DATA_DIR, "test_d_image_seq.array_record")
    
    if not os.path.exists(filepath):
        print(" Writing data...")
        writer = array_record_module.ArrayRecordWriter(filepath, 'group_size:256,uncompressed')
        for record in tqdm(data, desc="Writing"):
            writer.write(record)
        writer.close()
        
    assert_data_integrity(filepath, data[0])
    
    file_sz_mb = os.path.getsize(filepath) / (1024 * 1024)
    orig_mb = total_bytes / (1024 * 1024)
    comp_ratio = orig_mb / file_sz_mb if file_sz_mb > 0 else 0
    print(f" Storage: Original={orig_mb:.2f}MB, ArrayRecord={file_sz_mb:.2f}MB, Ratio={comp_ratio:.2fx}")

    results_qps = []
    results_mb = []
    
    for epoch in range(epochs):
        reader = array_record_module.ArrayRecordReader(filepath, f'readahead_buffer_size:{readahead_buffer},max_parallelism:{max_parallelism}')
        
        with BenchmarkTimer(f"Test D Epoch {epoch}", num_records, total_bytes) as timer:
            for _ in range(reader.num_records()):
                _ = reader.read()
                
        results_qps.append(timer.qps)
        results_mb.append(timer.throughput_mb_s)
        print(f" Epoch {epoch+1}/{epochs}: {timer.qps:.2f} QPS | {timer.throughput_mb_s:.2f} MB/s")

    return {"Test": "D (Image Sequential)", "Avg QPS": sum(results_qps)/len(results_qps), "Avg MB/s": sum(results_mb)/len(results_mb), "Comp Ratio": comp_ratio}


def main():
    parser = argparse.ArgumentParser(description="ArrayRecord Performance Benchmark Suite")
    parser.add_argument('--test', type=str, choices=['a', 'b', 'c', 'd', 'all'], default='all', 
                        help='Which test to run (a: Text Random, b: Text Seq, c: Image Random, d: Image Seq)')
    
    # Laptop Mode configurations vs Full Scale
    parser.add_argument('--no-laptop', action='store_true', default=False, 
                        help='Disable laptop mode and run full scale benchmarks (500k text, 100k img, 5 epochs)')

    args = parser.parse_args()
    os.makedirs(DATA_DIR, exist_ok=True)
    
    # Configuration switching based on laptop mode
    is_laptop = not args.no_laptop
    print(f"=== ArrayRecord Benchmark Suite [LAPTOP MODE: {is_laptop}] ===")
    
    if is_laptop:
        text_num = 10000
        image_num = 1000
        epochs = 2
        readahead_buf = 2 * 1024 * 1024  # 2MB
        readahead_par = 2
    else:
        text_num = 500000
        image_num = 100000
        epochs = 5
        readahead_buf = 16 * 1024 * 1024 # 16MB
        readahead_par = 8

    reports = []
    
    # --- TEXT TESTS (A, B) ---
    if args.test in ['a', 'b', 'all']:
        text_data, text_bytes = fetch_wikitext(text_num)
        if args.test in ['a', 'all']:
            reports.append(run_test_a(text_data, text_bytes, len(text_data), epochs))
        if args.test in ['b', 'all']:
            reports.append(run_test_b(text_data, text_bytes, len(text_data), epochs, readahead_buf, readahead_par))
            
    # --- IMAGE TESTS (C, D) ---
    if args.test in ['c', 'd', 'all']:
        img_data, img_bytes = fetch_food101(image_num)
        if args.test in ['c', 'all']:
            reports.append(run_test_c(img_data, img_bytes, len(img_data), epochs))
        if args.test in ['d', 'all']:
            reports.append(run_test_d(img_data, img_bytes, len(img_data), epochs, readahead_buf, readahead_par))

    # Print Report
    log_results(reports)

if __name__ == "__main__":
    main()
