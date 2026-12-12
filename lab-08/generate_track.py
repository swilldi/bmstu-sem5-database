#!/usr/bin/env python3
"""Generate input files and rejection cases for the Track flow in Apache NiFi."""

import argparse
import csv
import itertools
import json
import os
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path


LAB_DIR = Path(__file__).resolve().parent
INPUT_DIR = LAB_DIR.parent / "nifi" / "input"
TEMPLATE = LAB_DIR / "demo_data" / "track.json"
FORMATS = ("csv", "json", "xml")
FIELDS = ("name", "country", "length_km", "track_type", "opened_year")
DEFAULT_INTERVAL_SECONDS = 5 * 60
ERROR_KINDS = ("type", "format", "data")
FIELD_ERRORS = {
    "type": (("length_km", "не число"), ("opened_year", "не год"), ("opened_year", 2020.5)),
    "data": (("length_km", 0.1), ("track_type", "unknown"), ("opened_year", 1899)),
}
FORMAT_ERRORS = {
    "csv": ",".join(FIELDS) + '\n"Незакрытая кавычка\n',
    "json": ",".join(FIELDS) + "\nДемо трасса,Россия,2.5,oval,2020\n",
    "xml": "<tracks><track>\n",
}


def write_tracks(output, file_format, records):
    if file_format == "csv":
        writer = csv.DictWriter(output, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)
    elif file_format == "json":
        json.dump(records, output, ensure_ascii=False, indent=2)
        output.write("\n")
    elif file_format == "yaml":
        for record in records:
            # JSON scalar literals are also valid YAML 1.2 scalars.
            fields = [f"{field}: {json.dumps(record[field], ensure_ascii=False)}" for field in FIELDS]
            output.write("- " + "\n  ".join(fields) + "\n")
    else:
        root = ET.Element("tracks")
        for record in records:
            track = ET.SubElement(root, "track")
            for field in FIELDS:
                ET.SubElement(track, field).text = str(record[field])
        tree = ET.ElementTree(root)
        ET.indent(tree)
        tree.write(output, encoding="unicode", xml_declaration=True)
        output.write("\n")


def publish(input_dir, file_format, template, error_kind=None):
    file_id = uuid.uuid4().hex
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    error_suffix = f"_bad-{error_kind}" if error_kind else ""
    destination = input_dir / f"{file_id}_track_{timestamp}_pid{os.getpid()}{error_suffix}.{file_format}"
    records = [
        {**track, "name": f"{track['name']} [{file_id}:{index}]"}
        for index, track in enumerate(template, start=1)
    ]
    if error_kind in FIELD_ERRORS:
        for record, (field, value) in zip(records, itertools.cycle(FIELD_ERRORS[error_kind])):
            record[field] = value

    # GetFile ignores hidden files. Publish the complete file with an atomic rename.
    staged = destination.with_name(f".{destination.name}.tmp")
    output = staged.open("x", encoding="utf-8", newline="")
    try:
        with output:
            if error_kind == "format":
                output.write(FORMAT_ERRORS[file_format])
            else:
                write_tracks(output, file_format, records)
        staged.replace(destination)
    finally:
        staged.unlink(missing_ok=True)

    details = "проверка формата" if error_kind == "format" else f"строк {len(records)}"
    note = " (ожидается отклонение)" if error_kind else ""
    print(f"{destination.name} — {details}{note}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Генерация файлов для потока Track в NiFi.")
    parser.add_argument("--input-dir", type=Path, default=INPUT_DIR, help=f"Папка назначения (по умолчанию {INPUT_DIR}).")
    parser.add_argument("--watch", action="store_true", help="Создавать файлы периодически, чередуя форматы.")
    parser.add_argument(
        "--interval",
        type=int,
        metavar="СЕКУНДЫ",
        help=f"Интервал для --watch (по умолчанию {DEFAULT_INTERVAL_SECONDS} секунд).",
    )
    error_modes = parser.add_mutually_exclusive_group()
    error_modes.add_argument("--with-error", action="store_true", help="Добавить один JSON с неверной длиной трассы.")
    error_modes.add_argument(
        "--all-errors",
        action="store_true",
        help="Проверять ошибки типов, формата, данных и неподдерживаемое расширение YAML.",
    )
    args = parser.parse_args()
    if args.watch and args.with_error:
        parser.error("--with-error доступен только для разовой демонстрации")
    interval = DEFAULT_INTERVAL_SECONDS
    if args.interval is not None:
        if not args.watch:
            parser.error("--interval используется вместе с --watch")
        if args.interval <= 0:
            parser.error("--interval должен быть больше нуля")
        interval = args.interval

    template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    args.input_dir.mkdir(parents=True, exist_ok=True)
    print(f"Входная папка NiFi — {args.input_dir.resolve()}", flush=True)

    jobs = [(file_format, None) for file_format in FORMATS]
    if args.all_errors:
        # Keep the format rotation and cover every format and error combination.
        jobs = [
            (file_format, ERROR_KINDS[(offset + index) % len(ERROR_KINDS)])
            for offset in range(len(ERROR_KINDS))
            for index, file_format in enumerate(FORMATS)
        ]
        jobs.insert(0, ("yaml", "extension"))

    if args.watch:
        try:
            for file_format, error_kind in itertools.cycle(jobs):
                publish(args.input_dir, file_format, template, error_kind=error_kind)
                time.sleep(interval)
        except KeyboardInterrupt:
            print("\nГенерация остановлена.")
        return

    for file_format, error_kind in jobs:
        publish(args.input_dir, file_format, template, error_kind=error_kind)
    if args.with_error:
        publish(args.input_dir, "json", template[:1], error_kind="data")


if __name__ == "__main__":
    main()
