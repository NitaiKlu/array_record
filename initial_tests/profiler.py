import time

class BenchmarkTimer:
    """
    A slim profiling context manager that measures execution time using time.perf_counter().
    Automatically calculates QPS and MB/s upon block exit.
    """
    def __init__(self, name, num_records, total_bytes=None):
        self.name = name
        self.num_records = num_records
        self.total_bytes = total_bytes
        self.start_time = None
        self.end_time = None
        self.qps = 0.0
        self.throughput_mb_s = 0.0

    def __enter__(self):
        self.start_time = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.end_time = time.perf_counter()
        elapsed = self.end_time - self.start_time
        
        # Avoid division by zero on instantly returning mocks
        if elapsed > 0:
            self.qps = self.num_records / elapsed
            if self.total_bytes:
                 self.throughput_mb_s = (self.total_bytes / (1024 * 1024)) / elapsed

        return False # don't suppress exceptions


def log_results(reports):
    """
    Aggregates the epoch-level runs and formats an automated Markdown-like table
    or summary of QPS, MB/s, and Compression Ratio to the console.
    """
    print("\n" + "="*70)
    print(" "*25 + "BENCHMARK SUMMARY")
    print("="*70)
    
    for report in reports:
        print(f"Test Configuration : {report['Test']}")
        print(f"  Compression Ratio: {report['Comp Ratio']:.2f}x")
        print(f"  Average QPS      : {report['Avg QPS']:.2f} records/sec")
        if 'Avg MB/s' in report:
            print(f"  Average Throughput: {report['Avg MB/s']:.2f} MB/s")
        print("-" * 70)
