"""
Phase 5 (explanations): fine-tune a seq2seq model (e.g. CodeT5)
to generate short natural-language explanations for findings.

Usage (example):
  python -m model.transformer_train_explainer --lang python --model Salesforce/codet5-small
"""

import os
import argparse
from typing import Dict, Any

from datasets import load_dataset
from transformers import (
    AutoTokenizer,
    AutoModelForSeq2SeqLM,
    TrainingArguments,
    Trainer,
)

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATASETS = os.path.join(BASE, "datasets")
MODELS_DIR = os.path.join(BASE, "models")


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
    ds = ds.filter(lambda ex: ex.get("lang") == lang)
    return ds


def target_text(example: Dict[str, Any]) -> str:
    label = example.get("label")
    expls = example.get("explanations") or []
    if label == "bug":
        base = "bug: " + (expls[0] if expls else "Possible logic or boundary issue in the code.")
    elif label == "style":
        base = "style: " + (expls[0] if expls else "Stylistic issues that reduce readability or consistency.")
    else:
        base = "clean: No major issues detected; code looks reasonable."
    return base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["python", "javascript"], required=True)
    ap.add_argument(
        "--model",
        default="Salesforce/codet5-small",
        help="Seq2seq model name or path (e.g. Salesforce/codet5-small)",
    )
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--batch_size", type=int, default=4)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--max_source_length", type=int, default=256)
    ap.add_argument("--max_target_length", type=int, default=64)
    args = ap.parse_args()

    lang = args.lang
    ds = build_dataset(lang)
    if len(ds["train"]) == 0:
        raise SystemExit(f"No training rows for lang={lang}")

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForSeq2SeqLM.from_pretrained(args.model)

    def mapper(example: Dict[str, Any]):
        source = example["code"]
        target = target_text(example)
        model_inputs = tokenizer(
            source,
            max_length=args.max_source_length,
            padding="max_length",
            truncation=True,
        )
        labels = tokenizer(
            text_target=target,
            max_length=args.max_target_length,
            padding="max_length",
            truncation=True,
        )
        model_inputs["labels"] = labels["input_ids"]
        return model_inputs

    ds = ds.map(mapper, batched=False)
    keep_cols = [c for c in ds["train"].column_names if c in {"input_ids", "attention_mask", "labels"}]
    ds = ds.remove_columns([c for c in ds["train"].column_names if c not in keep_cols])

    out_dir = os.path.join(MODELS_DIR, lang, "hf-explainer")
    os.makedirs(out_dir, exist_ok=True)

    training_args = TrainingArguments(
        output_dir=out_dir,
        learning_rate=args.lr,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        num_train_epochs=args.epochs,
        weight_decay=0.01,
        eval_strategy="epoch",
        save_strategy="epoch",
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        logging_steps=50,
        save_safetensors=False,  # avoid Windows mmap issues
        save_total_limit=2,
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
    print(f"[OK] Saved transformer explainer for {lang} -> {out_dir}")


if __name__ == "__main__":
    main()
