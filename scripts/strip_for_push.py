import ast
import pathlib
import shutil

SRC = pathlib.Path.home() / "Documents/kiber-hih-day1"
DST = pathlib.Path.home() / "Documents/kiber-hih-day1/../.kiber_push_build/app"


def strip_docstrings(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return tree


def main():
    if DST.exists():
        shutil.rmtree(DST)
    DST.mkdir(parents=True)
    for src in sorted((SRC / "app").glob("*.py")):
        tree = strip_docstrings(ast.parse(src.read_text(encoding="utf-8")))
        (DST / src.name).write_text(ast.unparse(tree).strip() + "\n", encoding="utf-8")
    print(sorted(p.name for p in DST.iterdir()))


if __name__ == "__main__":
    main()
