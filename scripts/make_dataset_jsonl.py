"""
Thin wrapper so you can call:

  python scripts/make_dataset_jsonl.py

which delegates to the implementation in make_dataset_json1.py.
"""

from make_dataset_json1 import main as _main  # type: ignore


def main() -> None:
    _main()


if __name__ == "__main__":
    main()
