import os, glob, random, re
from tqdm import tqdm

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(BASE, "data", "python_code_valid")
DST = os.path.join(BASE, "data", "python_code_buggy")
random.seed(42)


def off_by_one_range(code: str) -> str:
    """range(n) -> range(n - 1): skips last element."""
    return re.sub(r"range\(\s*([a-zA-Z_][\w]*)\s*\)", r"range(\1 - 1)", code, count=1)


def wrong_comparison(code: str) -> str:
    """Flip >= to > or <= to < in the first comparison found."""
    code = re.sub(r">=\s*", "> ", code, count=1)
    code = re.sub(r"<=\s*", "< ", code, count=1)
    return code


def integer_division_bug(code: str) -> str:
    """Replace // with / to introduce float-index bugs."""
    return re.sub(r"//", "/", code, count=1)


def wrong_return_none(code: str) -> str:
    """Replace `return result` or `return found` with `return None`."""
    patched = re.sub(r"\breturn\s+(result|found|answer|output|res)\b", "return None", code, count=1)
    return patched if patched != code else code


def mutable_default_arg(code: str) -> str:
    """Add `=[]` to the first function parameter to introduce mutable default."""
    return re.sub(
        r"(def\s+\w+\s*\()([a-zA-Z_]\w*)(\s*\))",
        r"\1\2=[]\3",
        code,
        count=1,
    )


def swapped_variables(code: str) -> str:
    """Swap two variable names on the right-hand side of the first assignment."""
    m = re.search(r"(\w+)\s*=\s*(\w+)\s*\+\s*(\w+)", code)
    if m and m.group(2) != m.group(3):
        patched = code[: m.start(2)] + m.group(3) + code[m.end(2) : m.start(3)] + m.group(2) + code[m.end(3) :]
        return patched
    return code


def wrong_string_method(code: str) -> str:
    """Replace .split() with .strip() or vice-versa."""
    if ".split()" in code:
        return code.replace(".split()", ".strip()", 1)
    if ".strip()" in code:
        return code.replace(".strip()", ".split()", 1)
    return code


def exception_swallow(code: str) -> str:
    """Replace `except Exception as e:` with bare `except: pass`."""
    return re.sub(
        r"except\s+\w+(?:\s+as\s+\w+)?\s*:",
        "except:\n        pass\n        #",
        code,
        count=1,
    )


TRANSFORMS = [
    off_by_one_range,
    wrong_comparison,
    integer_division_bug,
    wrong_return_none,
    mutable_default_arg,
    swapped_variables,
    wrong_string_method,
    exception_swallow,
]


def main():
    os.makedirs(DST, exist_ok=True)
    files = glob.glob(os.path.join(SRC, "*.txt"))
    if not files:
        print(f"[WARN] No source files found in {SRC}")
        return

    target = max(1000, int(len(files) * 0.4))
    sampled = random.sample(files, min(target, len(files)))
    used = 0

    for fp in tqdm(sampled, desc="Inject PY bugs"):
        try:
            code = open(fp, "r", encoding="utf-8", errors="ignore").read()
        except OSError:
            continue

        transform = random.choice(TRANSFORMS)
        new_code = transform(code)
        if new_code == code:
            # Try another transform if first one didn't change anything
            transform = random.choice(TRANSFORMS)
            new_code = transform(code)

        tag = transform.__name__.upper()
        new_code += f"\n# BUG_FEATURE {tag}\n"

        out = os.path.join(DST, os.path.basename(fp).replace(".txt", "_buggy.txt"))
        with open(out, "w", encoding="utf-8") as f:
            f.write(new_code)
        used += 1

    print(f"Created {used} buggy Python files -> {DST}")


if __name__ == "__main__":
    main()
