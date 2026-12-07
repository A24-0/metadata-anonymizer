from __future__ import annotations
import argparse
import json
import os
import sys
from typing import Sequence
from . import contract, registry
SUMMARY_COLUMN = 34

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='python -m app', description='Метаданные файлов по контракту «Кибер-ХиХ».')
    parser.add_argument('path', nargs='?', help='путь к файлу (jpg/png/pdf/docx)')
    parser.add_argument('--clean', action='store_true', help='ответ режима очистки, файл пишется в --out')
    parser.add_argument('--out', default=None, help='куда писать очищенный файл (для --clean)')
    parser.add_argument('--batch', default=None, metavar='КАТАЛОГ', help='пакетная очистка каталога')
    parser.add_argument('--out-dir', default=None, metavar='КАТАЛОГ', help='куда писать очищенные файлы (для --batch)')
    parser.add_argument('--report', default=None, metavar='ФАЙЛ', help='сводный JSON результатов пакетной очистки')
    parser.add_argument('--pretty', action='store_true', help='отформатировать JSON')
    parser.add_argument('--strict', action='store_true', help='проверить ответ валидатором контракта')
    return parser

def _iter_files(root: str) -> list[str]:
    found: list[str] = []
    for current, _dirs, files in os.walk(root):
        for name in files:
            found.append(os.path.join(current, name))
    return sorted(found)

def _summary_line(item: dict) -> str:
    counts = item['counts']
    head = f"{item['name'][:SUMMARY_COLUMN]:<{SUMMARY_COLUMN}} {item['format']:<5} found={counts[contract.FOUND]} not_found={counts[contract.NOT_FOUND]} removed={counts[contract.REMOVED]} error={counts[contract.ERROR]}"
    if item['warnings']:
        head += f" warnings={len(item['warnings'])}"
    if item['ok']:
        return f"{head}  -> {item['out_path']}"
    return f"{head}  ! {item['error']}"

def _print_batch(summary: dict) -> None:
    for item in summary['items']:
        print(_summary_line(item))
    totals = summary['totals']
    delta = totals['size_after'] - totals['size_before']
    print('итог: обработано {}, ошибок {}, очищено {}, размер до/после: {} -> {} байт ({:+d})'.format(totals['processed'], totals['failed'], totals['cleaned'], totals['size_before'], totals['size_after'], delta))

def _run_batch(args: argparse.Namespace) -> int:
    if not args.out_dir:
        print('--batch требует --out-dir', file=sys.stderr)
        return 2
    if not os.path.isdir(args.batch):
        print(f'каталог не найден: {args.batch}', file=sys.stderr)
        return 2
    paths = _iter_files(args.batch)
    if not paths:
        print(f'в каталоге нет файлов: {args.batch}', file=sys.stderr)
        return 2
    summary = registry.batch(paths, args.out_dir)
    _print_batch(summary)
    if args.report:
        with open(args.report, 'w', encoding='utf-8') as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)
            fh.write('\n')
        print(f'отчёт: {args.report}')
    return 0 if summary['totals']['failed'] == 0 else 1

def main(argv: Sequence[str] | None=None) -> int:
    args = build_parser().parse_args(argv)
    if args.batch:
        return _run_batch(args)
    if not args.path:
        print('укажите файл или --batch <каталог>', file=sys.stderr)
        return 2
    if not os.path.exists(args.path):
        print(f'файл не найден: {args.path}', file=sys.stderr)
        return 2
    result = registry.clean(args.path, out_path=args.out) if args.clean else registry.read(args.path)
    if args.strict:
        try:
            contract.validate_result(result)
        except contract.ContractError as exc:
            print(f'contract violation: {exc}', file=sys.stderr)
            return 1
    print(json.dumps(result, ensure_ascii=False, indent=2 if args.pretty else None))
    first = result['fields'][0]['status'] if result.get('fields') else None
    if first == contract.ERROR:
        return 2
    return 0
if __name__ == '__main__':
    raise SystemExit(main())
