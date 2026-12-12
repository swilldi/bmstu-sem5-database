#!/usr/bin/env python3
"""Show Track events from the NiFi application log with rejection reasons."""

import re
import sys
from collections import OrderedDict
from pathlib import PurePath


LOG_HEADER = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} ")
TRACK_MARKER = re.compile(r"-+TRACK_(RECEIVED|INSERTED|REJECTED|ARCHIVE_ERROR)-+\n?")
FLOWFILE_ID = re.compile(r"StandardFlowFileRecord\[uuid=([\w-]+),")
PROCESSOR_ERROR = re.compile(
    r"\b(?:WARN|ERROR)\b.*\b(ConvertRecord|SplitJson|ValidateJson|PutDatabaseRecord|PutFile)\[id="
)
ATTRIBUTE = re.compile(r"^Key: '([^']+)'\n[ \t]+Value: '(.*?)'(?=\nKey: |\Z)", re.M | re.S)
EXCEPTION = re.compile(r"^[\w.$]+(?:Exception|Error): ")


def log_records(lines):
    record = []
    for line in lines:
        if LOG_HEADER.match(line):
            if record:
                yield record
            record = [line]
        elif record:
            record.append(line)
            # Close Track events immediately so idle streams still show the last event.
            if len(record) > 2 and line == record[1] and TRACK_MARKER.fullmatch(line):
                yield record
                record = []
    if record:
        yield record


def processor_reason(processor, lines):
    detail = ""
    for line in lines:
        if line.startswith("Caused by: "):
            detail = line.removeprefix("Caused by: ").strip()
        elif not detail and EXCEPTION.match(line):
            detail = line.strip()
        elif detail and line.startswith(("Message: ", " at [Source:")):
            detail += " " + line.strip()
    return f"{processor}: {detail or 'ошибка обработки'}"


def rejection_reason(event, lines, diagnostic):
    if event == "REJECTED":
        attributes = dict(ATTRIBUTE.findall("".join(lines).rstrip("\n")))
        if attributes.get("RouteOnAttribute.Route") == "unmatched":
            extension = PurePath(attributes.get("source.filename", "")).suffix
            return f"Неподдерживаемое расширение {extension}" if extension else "Формат файла не распознан"
        validation = attributes.get("json.validation.errors") or attributes.get("putdatabaserecord.error")
        if validation:
            return validation
    return diagnostic or "Подробности об ошибке отсутствуют в журнале."


def show_track_logs(lines):
    diagnostics = OrderedDict()
    for record in log_records(lines):
        header = record[0]
        flowfile = FLOWFILE_ID.search(header)
        marker = TRACK_MARKER.fullmatch(record[1]) if len(record) > 2 else None
        if marker and "LogAttribute[id=" in header and record[-1] == record[1]:
            event = marker[1]
            if event in ("REJECTED", "ARCHIVE_ERROR"):
                diagnostic = diagnostics.pop(flowfile[1], "") if flowfile else ""
                reason = rejection_reason(event, record[2:-1], diagnostic)
                record.insert(2, f"Причина: {reason}\n")
            print("".join(record), end="", flush=True)
        elif flowfile and (processor := PROCESSOR_ERROR.search(header)):
            flowfile_id = flowfile[1]
            diagnostics[flowfile_id] = processor_reason(processor[1], record[1:])
            diagnostics.move_to_end(flowfile_id)
            if len(diagnostics) > 256:
                diagnostics.popitem(last=False)


if __name__ == "__main__":
    show_track_logs(sys.stdin)
