import os, glob, random, re
from tqdm import tqdm

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(BASE, "data", "javascript_code")
DST = os.path.join(BASE, "data", "js_code_buggy")
random.seed(42)


def loose_equality(code: str) -> str:
    """Replace === with == to introduce type-coercion bugs."""
    return re.sub(r"===\s*", "== ", code, count=1)


def negated_condition(code: str) -> str:
    """Negate the first if-condition to invert logic."""
    return re.sub(r"\bif\s*\(\s*([^!][^)]*)\)", r"if (!(\1))", code, count=1)


def off_by_one_length(code: str) -> str:
    """Change `< arr.length` to `<= arr.length` for off-by-one."""
    return re.sub(r"<\s*(\w+)\.length\b", r"<= \1.length", code, count=1)


def var_instead_of_let(code: str) -> str:
    """Replace let/const with var to introduce hoisting issues."""
    patched = re.sub(r"\bconst\b", "var", code, count=1)
    if patched == code:
        patched = re.sub(r"\blet\b", "var", code, count=1)
    return patched


def missing_return(code: str) -> str:
    """Remove the first standalone `return` statement."""
    return re.sub(r"\n(\s*)return\s+[^;{}\n]+;", r"\n\1// return removed", code, count=1)


def wrong_array_method(code: str) -> str:
    """Replace .indexOf with .includes or vice-versa."""
    if ".indexOf(" in code:
        return code.replace(".indexOf(", ".includes(", 1)
    if ".includes(" in code:
        return code.replace(".includes(", ".indexOf(", 1)
    return code


def parseInt_missing_radix(code: str) -> str:
    """Remove radix from parseInt to make it ambiguous."""
    return re.sub(r"parseInt\(([^,)]+),\s*10\)", r"parseInt(\1)", code, count=1)


def async_missing_await(code: str) -> str:
    """Remove `await` from the first async call."""
    return re.sub(r"\bawait\s+(\w+\s*\()", r"\1", code, count=1)


TRANSFORMS = [
    loose_equality,
    negated_condition,
    off_by_one_length,
    var_instead_of_let,
    missing_return,
    wrong_array_method,
    parseInt_missing_radix,
    async_missing_await,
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

    for fp in tqdm(sampled, desc="Inject JS bugs"):
        try:
            code = open(fp, "r", encoding="utf-8", errors="ignore").read()
        except OSError:
            continue

        transform = random.choice(TRANSFORMS)
        new_code = transform(code)
        if new_code == code:
            transform = random.choice(TRANSFORMS)
            new_code = transform(code)

        tag = transform.__name__.upper()
        new_code += f"\n// BUG_FEATURE {tag}\n"

        out = os.path.join(DST, os.path.basename(fp).replace(".txt", "_buggy.txt"))
        with open(out, "w", encoding="utf-8") as f:
            f.write(new_code)
        used += 1

    print(f"Created {used} buggy JS files -> {DST}")


if __name__ == "__main__":
    main()
