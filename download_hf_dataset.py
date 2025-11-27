from datasets import load_dataset
import os
from tqdm import tqdm

BASE_DIR = "data"

def save_code(lang, hf_lang, count=1000):
    # Add trust_remote_code=True here 👇
    dataset = load_dataset("code_search_net", hf_lang, trust_remote_code=True)
    out_dir = os.path.join(BASE_DIR, f"{lang}_code")
    os.makedirs(out_dir, exist_ok=True)

    idx = 0
    for item in tqdm(dataset["train"]):
        code = item.get("func_code_string") or item.get("code")
        if code:
            idx += 1
            file_path = os.path.join(out_dir, f"{lang}_{idx:05d}.txt")
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(code)

        if idx >= count:
            break

if __name__ == "__main__":
    save_code("python", "python", count=10000)
    save_code("javascript", "javascript", count=10000)
    print("Dataset download complete!")
