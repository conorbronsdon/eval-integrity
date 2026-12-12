"""Export tracked fixture inputs to an empty, neutrally named directory."""

import argparse
import ast
import io
from pathlib import Path
import re
import subprocess
import tokenize


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"


def python_source(text):
    """Remove author commentary without changing line numbers or scoring code."""
    module = ast.parse(text)
    lines = text.splitlines(keepends=True)
    if ast.get_docstring(module) is not None:
        doc = module.body[0]
        if lines[doc.end_lineno - 1][doc.end_col_offset:].strip():
            raise ValueError("expected a standalone module docstring")
        for i in range(doc.lineno - 1, doc.end_lineno):
            lines[i] = "\n"
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type == tokenize.COMMENT:
            line, column = token.start
            lines[line - 1] = lines[line - 1][:column].rstrip() + "\n"
    return "".join(lines)


def prepare(source, destination):
    if destination.resolve().is_relative_to(ROOT):
        raise ValueError("choose a new destination outside the auditor repository")
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "."], cwd=source
    ).decode("utf-8").split("\0")
    if "expected-result.json" not in names:
        raise ValueError("run from a git checkout containing the tracked fixtures")
    destination.mkdir(parents=True, exist_ok=False)
    for name in names:
        if not name or name == "expected-result.json":
            continue
        file = source / name
        if not file.is_file() or file.is_symlink():
            raise ValueError(f"expected regular fixture file {name}")
        text = file.read_text(encoding="utf-8")
        if file.suffix == ".py":
            text = python_source(text)
        elif file.suffix == ".md":
            text = re.sub(r"^> Synthetic fixture[^\n]*(?:\n>[^\n]*)*",
                          lambda m: "> Synthetic example." + "\n" * m[0].count("\n"),
                          text, flags=re.MULTILINE)
            text = text.replace(" A concept-search auditor should recognize the sequestered\n"
                                "split as the holdout under a different name.", "\n")
        elif name == "pyproject.toml":
            text = text.replace(" (publish-ready)", "")
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", choices=sorted(p.name for p in FIXTURES.glob("*-benchmark")))
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        prepare(FIXTURES / args.fixture, args.destination)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
