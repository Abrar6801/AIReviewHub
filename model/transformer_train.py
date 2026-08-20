"""
Phase 5: fine-tune a transformer encoder (CodeBERT / GraphCodeBERT)
for 3-way classification: clean / style / bug.

Usage:
  python -m model.transformer_train --lang python --model microsoft/codebert-base
"""

import os
import argparse
import json
from typing import Dict, Any

import numpy as np
from datasets import load_dataset
from sklearn.utils.class_weight import compute_class_weight
from transformers import (
    AutoTokenizer,
    AutoModelForSequenceClassification,
    TrainingArguments,
    Trainer,
    EarlyStoppingCallback,
)

# Optional torch for weighted loss
try:
    import torch
    import torch.nn as nn
    _TORCH_AVAILABLE = True
except Exception:
    torch = None  # type: ignore
    nn = None  # type: ignore
    _TORCH_AVAILABLE = False

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATASETS_DIR = os.path.join(BASE, "datasets")
MODELS_DIR = os.path.join(BASE, "models")

# Labels are derived from the training split rather than hardcoded.
#
# A hardcoded ["clean", "style", "bug"] is what produced the phantom `style`
# class: the label vanished from the data when a file-writing bug made flake8
# flag every file (see docs/DECISIONS.md), but the constant stayed, so models
# were built with a three-way head whose middle class had zero examples and
# every macro-F1 was averaged over a class that could never be predicted.
DEFAULT_LABELS = ["clean", "style", "bug"]


def labels_from_rows(rows, fallback=None):
    """Return the label set actually present, in a stable order."""
    present = {r["label"] for r in rows if r.get("label")}
    ordered = [lbl for lbl in DEFAULT_LABELS if lbl in present]
    ordered += sorted(present - set(ordered))
    if not ordered:
        return list(fallback or DEFAULT_LABELS)
    return ordered


LABELS = list(DEFAULT_LABELS)  # replaced in main() once the data is loaded
LABEL2ID = {label: i for i, label in enumerate(LABELS)}
ID2LABEL = {i: label for label, i in LABEL2ID.items()}


class WeightedLossTrainer(Trainer):
    """Trainer subclass that applies per-class weights + label smoothing."""

    def __init__(self, *args, class_weights=None, label_smoothing: float = 0.1, **kwargs):
        super().__init__(*args, **kwargs)
        self._class_weights = class_weights
        self._label_smoothing = label_smoothing

    def compute_loss(self, model, inputs, return_outputs=False, **kwargs):
        labels = inputs.get("labels")
        outputs = model(**inputs)
        logits = outputs.logits

        if self._class_weights is not None and _TORCH_AVAILABLE:
            weights = torch.tensor(self._class_weights, dtype=torch.float).to(logits.device)  # type: ignore
            loss_fct = nn.CrossEntropyLoss(weight=weights, label_smoothing=self._label_smoothing)  # type: ignore
        elif _TORCH_AVAILABLE:
            loss_fct = nn.CrossEntropyLoss(label_smoothing=self._label_smoothing)  # type: ignore
        else:
            # Fallback to default HF loss (no smoothing)
            return super().compute_loss(model, inputs, return_outputs=return_outputs, **kwargs)

        loss = loss_fct(logits.view(-1, model.config.num_labels), labels.view(-1))
        return (loss, outputs) if return_outputs else loss


def compute_metrics(eval_pred):
    from sklearn.metrics import f1_score, precision_recall_fscore_support
    logits, labels = eval_pred
    preds = np.argmax(logits, axis=-1)
    f1_macro = f1_score(labels, preds, average="macro", zero_division=0)
    prec, rec, f1, _ = precision_recall_fscore_support(labels, preds, average="macro", zero_division=0)
    return {
        "f1_macro": float(f1_macro),
        "precision_macro": float(prec),
        "recall_macro": float(rec),
    }


def build_dataset(lang: str):
    files = {
        "train": os.path.join(DATASETS_DIR, "train.jsonl"),
        "validation": os.path.join(DATASETS_DIR, "val.jsonl"),
        "test": os.path.join(DATASETS_DIR, "test.jsonl"),
    }
    data_files = {split: path for split, path in files.items() if os.path.exists(path)}
    if not data_files:
        raise SystemExit("No JSONL datasets found. Run the dataset builder first.")
    ds = load_dataset("json", data_files=data_files)
    ds = ds.filter(lambda ex: ex.get("lang") == lang)
    return ds


def tokenize_fn(examples, tokenizer, max_length: int):
    return tokenizer(
        examples["code"],
        padding="max_length",
        truncation=True,
        max_length=max_length,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["python", "javascript"], required=True)
    ap.add_argument("--model", default="microsoft/codebert-base")
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--batch_size", type=int, default=8)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--max_length", type=int, default=256)
    ap.add_argument("--warmup_ratio", type=float, default=0.1)
    ap.add_argument("--label_smoothing", type=float, default=0.1)
    ap.add_argument("--no_class_weights", action="store_true")
    args = ap.parse_args()

    lang = args.lang
    ds = build_dataset(lang)
    if len(ds["train"]) == 0:
        raise SystemExit(f"No training rows for lang={lang}")

    # Fix the label set to what the data actually contains, so the head is not
    # built with a class that has no examples.
    global LABELS, LABEL2ID, ID2LABEL
    with open(os.path.join(DATASETS_DIR, "train.jsonl"), encoding="utf-8") as fh:
        train_rows = [json.loads(line) for line in fh if line.strip()]
    LABELS = labels_from_rows([r for r in train_rows if r.get("lang") == lang])
    LABEL2ID = {label: i for i, label in enumerate(LABELS)}
    ID2LABEL = {i: label for label, i in LABEL2ID.items()}
    print(f"[INFO] label set from data: {LABELS}")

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
    ds = ds.map(lambda ex: tokenize_fn(ex, tokenizer, args.max_length), batched=True)
    keep_cols = {"input_ids", "attention_mask", "labels"}
    ds = ds.remove_columns([c for c in ds["train"].column_names if c not in keep_cols])

    # Per-class weights from training distribution
    class_weights = None
    if not args.no_class_weights:
        train_labels = np.array([ex["labels"] for ex in ds["train"]])
        unique_labels = np.unique(train_labels)
        cw = compute_class_weight("balanced", classes=unique_labels, y=train_labels)
        # Ensure weights array has length == num_labels, default to 1.0 for missing classes
        class_weights = np.ones(len(LABELS))
        for idx, cls_idx in enumerate(unique_labels):
            class_weights[cls_idx] = cw[idx]
        weights_display = {LABELS[i]: round(class_weights[i], 3) for i in range(len(LABELS))}
        print(f"[INFO] Class weights: {weights_display}")

    out_dir = os.path.join(MODELS_DIR, lang, "hf-cls")
    os.makedirs(out_dir, exist_ok=True)

    total_steps = (len(ds["train"]) // args.batch_size) * args.epochs
    warmup_steps = int(total_steps * args.warmup_ratio)

    training_args = TrainingArguments(
        output_dir=out_dir,
        learning_rate=args.lr,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        num_train_epochs=args.epochs,
        weight_decay=0.01,
        warmup_steps=warmup_steps,
        eval_strategy="epoch",
        save_strategy="epoch",
        load_best_model_at_end=True,
        metric_for_best_model="f1_macro",
        greater_is_better=True,
        logging_steps=50,
        save_total_limit=2,
        report_to="none",
    )

    trainer = WeightedLossTrainer(
        model=model,
        args=training_args,
        train_dataset=ds["train"],
        eval_dataset=ds.get("validation"),
        tokenizer=tokenizer,
        compute_metrics=compute_metrics,
        class_weights=class_weights,
        label_smoothing=args.label_smoothing,
        callbacks=[EarlyStoppingCallback(early_stopping_patience=2)],
    )

    trainer.train()
    trainer.save_model(out_dir)
    tokenizer.save_pretrained(out_dir)

    # Save training config alongside model
    config_path = os.path.join(out_dir, "training_config.json")
    with open(config_path, "w") as f:
        json.dump(vars(args), f, indent=2)

    print(f"[OK] Saved transformer classifier for {lang} -> {out_dir}")


if __name__ == "__main__":
    main()
