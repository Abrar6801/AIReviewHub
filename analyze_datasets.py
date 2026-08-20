import json
from pathlib import Path
from collections import Counter

def analyze_dataset(file_path):
    """Analyze a JSONL dataset file and return statistics."""
    data = []
    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                data.append(json.loads(line))
    
    # Calculate statistics
    total = len(data)
    langs = Counter(item['lang'] for item in data)
    labels = Counter(item['label'] for item in data)
    categories = Counter(item['category'] for item in data)
    severities = Counter(item['severity'] for item in data)
    
    # Bug types (from explanations)
    bug_types = []
    for item in data:
        if item['explanations']:
            bug_types.extend(item['explanations'])
    bug_type_counts = Counter(bug_types)
    
    return {
        'total': total,
        'langs': dict(langs),
        'labels': dict(labels),
        'categories': dict(categories),
        'severities': dict(severities),
        'bug_types': dict(bug_type_counts)
    }

def print_dataset_stats(name, stats):
    """Print statistics for a dataset."""
    print(f"\n{'='*70}")
    print(f"  {name.upper()} DATASET STATISTICS")
    print(f"{'='*70}")
    print(f"\nTotal samples: {stats['total']:,}")
    
    print(f"\n📊 Language Distribution:")
    for lang, count in sorted(stats['langs'].items()):
        pct = (count / stats['total']) * 100
        print(f"  • {lang:12s}: {count:6,} ({pct:5.2f}%)")
    
    print(f"\n🏷️  Label Distribution:")
    for label, count in sorted(stats['labels'].items()):
        pct = (count / stats['total']) * 100
        print(f"  • {label:12s}: {count:6,} ({pct:5.2f}%)")
    
    print(f"\n📁 Category Distribution:")
    for cat, count in sorted(stats['categories'].items()):
        pct = (count / stats['total']) * 100
        print(f"  • {cat:12s}: {count:6,} ({pct:5.2f}%)")
    
    print(f"\n⚠️  Severity Distribution:")
    for sev, count in sorted(stats['severities'].items()):
        pct = (count / stats['total']) * 100
        print(f"  • {sev:12s}: {count:6,} ({pct:5.2f}%)")
    
    if stats['bug_types']:
        print(f"\n🐛 Top Bug Types:")
        for bug_type, count in sorted(stats['bug_types'].items(), key=lambda x: x[1], reverse=True)[:5]:
            pct = (count / stats['total']) * 100
            print(f"  • {bug_type}")
            print(f"    Count: {count:,} ({pct:.2f}%)")

def main():
    """Main function to analyze all datasets."""
    datasets_dir = Path('datasets')
    
    print("\n" + "="*70)
    print("  AIREVIEWHUB DATASET ANALYSIS")
    print("="*70)
    print(f"\nDatasets directory: {datasets_dir.absolute()}")
    
    # Analyze each dataset
    datasets = {
        'Training': datasets_dir / 'train.jsonl',
        'Validation': datasets_dir / 'val.jsonl',
        'Test': datasets_dir / 'test.jsonl'
    }
    
    all_stats = {}
    for name, path in datasets.items():
        if path.exists():
            stats = analyze_dataset(path)
            all_stats[name] = stats
            print_dataset_stats(name, stats)
        else:
            print(f"\n⚠️  {name} dataset not found at: {path}")
    
    # Print summary
    print(f"\n{'='*70}")
    print("  OVERALL SUMMARY")
    print(f"{'='*70}")
    total_samples = sum(s['total'] for s in all_stats.values())
    print(f"\n📦 Total samples across all datasets: {total_samples:,}")
    
    print(f"\n📊 Dataset Split:")
    for name, stats in all_stats.items():
        pct = (stats['total'] / total_samples) * 100
        print(f"  • {name:12s}: {stats['total']:6,} ({pct:5.2f}%)")
    
    print(f"\n✅ Analysis complete!\n")

if __name__ == '__main__':
    main()
