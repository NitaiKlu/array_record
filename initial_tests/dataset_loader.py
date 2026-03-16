import os
from datasets import load_dataset
from tqdm import tqdm
import io

def fetch_wikitext(num_records):
    """
    Fetches the WikiText-103 dataset from HuggingFace.
    Returns a list of UTF-8 encoded bytes and the total byte size.
    """
    print(f"Loading WikiText-103... (Target: {num_records} records)")
    ds = load_dataset('Salesforce/wikitext', 'wikitext-103-raw-v1', split='train', streaming=True)
    
    records = []
    total_bytes = 0
    
    for item in tqdm(ds, desc="Downloading & Encoding Text", total=num_records):
        text = item['text']
        if text.strip():  # Skip empty lines
            enc = text.encode('utf-8')
            records.append(enc)
            total_bytes += len(enc)
            
            if len(records) >= num_records:
                break
                
    print(f"Loaded {len(records)} Text records ({total_bytes / (1024*1024):.2f} MB)")
    return records, total_bytes

def fetch_food101(num_records):
    """
    Fetches the Food-101 image dataset from HuggingFace.
    Returns a list of raw JPEG bytes and the total byte size.
    """
    print(f"Loading Food-101 Images... (Target: {num_records} records)")
    ds = load_dataset('food101', split='train', streaming=True)
    
    records = []
    total_bytes = 0
    
    for item in tqdm(ds, desc="Downloading & Encoding Images", total=num_records):
        img = item['image']
        
        # If it's a raw dict with bytes, use it directly to save compute
        if isinstance(img, dict) and 'bytes' in img:
            b = img['bytes']
        else:
            # Otherwise, use PIL to save standard JPEG bytes to memory buffer
            buf = io.BytesIO()
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.save(buf, format='JPEG')
            b = buf.getvalue()
            
        records.append(b)
        total_bytes += len(b)
        
        if len(records) >= num_records:
            break
            
    print(f"Loaded {len(records)} Image records ({total_bytes / (1024*1024):.2f} MB)")
    return records, total_bytes
