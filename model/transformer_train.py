"""
Phase 5: fine-tune a transformer encoder (e.g. CodeBERT / GraphCodeBERT)
for 3-way classification: clean / style / bug.

Usage (example):
  python -m model.transformer_train --lang python --model microsoft/codebert-base
"""

import os
import argparse
from typing import Dict, Any

from datasets import load_dataset
from transformers import (
    AutoTokenizer,
    AutoModelForSequenceClassification,
    TrainingArguments,
    Trainer,
)

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATASETS = os.path.join(BASE, "datasets")
MODELS_DIR = os.path.join(BASE, "models")

LABELS = ["clean", "style", "bug"]
LABEL2ID = {l: i for i, l in enumerate(LABELS)}
ID2LABEL = {i: l for l, i in LABEL2ID.items()}


def build_dataset(lang: str):
    files = {
        "train": os.path.join(DATASETS, "train.jsonl"),
        "validation": os.path.join(DATASETS, "val.jsonl"),
        "test": os.path.join(DATASETS, "test.jsonl"),
    }
    data_files = {split: path for split, path in files.items() if os.path.exists(path)}
    if not data_files:
        raise SystemExit("No JSONL datasets found. Run Phase 2 builder first.")

    ds = load_dataset("json", data_files=data_files)
    # Filter by language
    ds = ds.filter(lambda ex: ex.get("lang") == lang)
    return ds


def tokenize_function(examples, tokenizer, max_length: int):
    return tokenizer(
        examples["code"],
        padding="max_length",
        truncation=True,
        max_length=max_length,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["python", "javascript"], required=True)
    ap.add_argument(
        "--model",
        default="microsoft/codebert-base",
        help="Model name or path (e.g. microsoft/codebert-base, microsoft/graphcodebert-base)",
    )
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--batch_size", type=int, default=8)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--max_length", type=int, default=256)
    args = ap.parse_args()

    lang = args.lang
    ds = build_dataset(lang)
    if len(ds["train"]) == 0:
        raise SystemExit(f"No training rows for lang={lang}")

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForSequenceClassification.from_pretrained(
        args.model,
        num_labels=len(LABELS),
        id2label=ID2LABEL,
        label2id=LABEL2ID,
    )

    def labeller(example: Dict[str, Any]):
        example["labels"] = LABEL2ID[example["label"]]
        return example

    ds = ds.map(labeller)
    ds = ds.map(
        lambda ex: tokenize_function(ex, tokenizer, args.max_length),
        batched=True,
    )
    ds = ds.remove_columns(
        [c for c in ds["train"].column_names if c not in {"input_ids", "attention_mask", "labels"}]
    )

    out_dir = os.path.join(MODELS_DIR, lang, "hf-cls")
    os.makedirs(out_dir, exist_ok=True)

    training_args = TrainingArguments(
        output_dir=out_dir,
        learning_rate=args.lr,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        num_train_epochs=args.epochs,
        weight_decay=0.01,
        evaluation_strategy="epoch",
        save_strategy="epoch",
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        logging_steps=50,
    )

    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=ds["train"],
        eval_dataset=ds.get("validation"),
        tokenizer=tokenizer,
    )

    trainer.train()
    trainer.save_model(out_dir)
    tokenizer.save_pretrained(out_dir)
    print(f"[OK] Saved transformer classifier for {lang} -> {out_dir}")


if __name__ == "__main__":
    main()

