#!/usr/bin/env python3
"""LoRA SFT for an optional multilingual command-normalization model.

This model remains advisory. Runtime execution always uses commands.json and
the deterministic Task Orchestrator.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from torch.utils.data import Dataset
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, Trainer, TrainingArguments


class JsonlChatDataset(Dataset):
    def __init__(self, path: Path, tokenizer, max_length: int) -> None:
        self.rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.tokenizer = tokenizer
        self.max_length = max_length

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        text = self.tokenizer.apply_chat_template(self.rows[index]["messages"], tokenize=False, add_generation_prompt=False)
        encoded = self.tokenizer(text, truncation=True, max_length=self.max_length, padding="max_length", return_tensors="pt")
        input_ids = encoded["input_ids"][0]
        labels = input_ids.clone()
        labels[encoded["attention_mask"][0] == 0] = -100
        return {"input_ids": input_ids, "attention_mask": encoded["attention_mask"][0], "labels": labels}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="Qwen/Qwen2.5-0.5B-Instruct")
    parser.add_argument("--data", type=Path, default=Path("datasets/ginger_multilingual_commands"))
    parser.add_argument("--output", type=Path, default=Path("outputs/ginger-command-qwen-0.5b-lora"))
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--max-length", type=int, default=512)
    args = parser.parse_args()
    quantization = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_quant_type="nf4")
    tokenizer = AutoTokenizer.from_pretrained(args.model, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(args.model, device_map="auto", trust_remote_code=True, quantization_config=quantization)
    model = prepare_model_for_kbit_training(model)
    model = get_peft_model(model, LoraConfig(
        r=16, lora_alpha=32, lora_dropout=0.05, bias="none", task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    ))
    train = JsonlChatDataset(args.data / "train.jsonl", tokenizer, args.max_length)
    val = JsonlChatDataset(args.data / "val.jsonl", tokenizer, args.max_length)
    training = TrainingArguments(
        output_dir=str(args.output), num_train_epochs=args.epochs,
        per_device_train_batch_size=2, per_device_eval_batch_size=2,
        gradient_accumulation_steps=8, learning_rate=2e-4, warmup_ratio=0.05,
        logging_steps=5, eval_strategy="epoch", save_strategy="epoch",
        bf16=True, gradient_checkpointing=True, report_to="none", save_total_limit=2,
    )
    trainer = Trainer(model=model, args=training, train_dataset=train, eval_dataset=val)
    trainer.train()
    model.save_pretrained(args.output / "adapter")
    tokenizer.save_pretrained(args.output / "adapter")


if __name__ == "__main__":
    main()
