import ast
import pathlib
import sys


def strip_docstrings(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return tree


root = pathlib.Path(sys.argv[1])
count = 0
for path in sorted(root.rglob("*.py")):
    if "__pycache__" in path.parts:
        continue
    source = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source)
    except SyntaxError:
        continue
    out = ast.unparse(strip_docstrings(tree)).strip() + "\n"
    if out != source:
        path.write_text(out, encoding="utf-8")
        count += 1
print("переписано файлов:", count)
