#!/usr/bin/env python3
"""Generate the DEMO example documents in examples/documents/.

Everything here is invented: mission "DEMO", instrument "INS" and its
subsystems. The data is defined in this file so a review can read it; the
generated files are committed too, and tests/test_examples.py checks that this
script reproduces them.

    python examples/build_examples.py            # rewrite examples/documents/
    python examples/build_examples.py OUT_DIR    # write somewhere else

Each case the documents carry is listed in examples/README.md.
"""
import csv
import re
import sys
import textwrap
import zipfile
from datetime import datetime
from pathlib import Path

import pymupdf  # PyMuPDF, already a dependency (requirements.txt)
from openpyxl import Workbook

HERE = Path(__file__).resolve().parent
FIXED_TIME = datetime(2026, 1, 1)
CREATOR = "RM examples"

STANDARD_HEADERS = [
    "ParentID", "RequirementID", "Type", "SubType", "Title", "Definition", "Notes",
    "Remarks", "Responsibility", "SubSysApplicability", "Applicability", "Compliance",
    "ComplianceNotes", "Verification", "VerificationNotes", "ReferenceDocument",
    "OriginalESAIdentifier", "UpdatesMade",
]

# ── L0 mission requirements: xlsx, the 18 standard headers ───────────────────
# Numeric DOORS-style IDs in a column that also has empty rows, so a reader
# without dtype=str turns 1001 into 1001.0. None = an empty row.
MRD_ROWS = [
    (1001, "Observation time", "The DEMO mission shall observe each target field for at least 30 minutes per visit.", "A"),
    (1002, "Data latency", "The DEMO mission shall deliver all science data to the ground within 48 hours of acquisition.", "A"),
    (1003, "Thermal environment", "The DEMO payload shall be operable at interface temperatures between -20 °C and +50 °C.", "T"),
    None,
    (1004, "Commandability", "The DEMO payload shall be commandable from the ground during all mission phases.", "T"),
    (1005, "Time accuracy", "The DEMO payload shall time-tag science data with an accuracy of 1 ms or better.", "T"),
    (1006, "Radiation", "The DEMO payload shall tolerate single-event upsets without loss of stored data.", "A"),
    (1007, "Power", "The DEMO payload power consumption shall not exceed 45 W in any operating mode.", "A"),
    (1008, "Health monitoring", "The DEMO payload shall report its health status to the spacecraft at least once per second.", "T"),
    None,
    (1009, "[DELETED]", "The DEMO payload shall carry a calibration lamp.", "I"),
    (1010, "Mass", "The DEMO payload mass shall not exceed 25 kg.", "I"),
]

# ── L1 instrument requirements: xlsx, non-standard headers ───────────────────
# "Rationale" has no alias (mapped by hand to Remarks); the others are aliases.
INS_HEADERS = ["Req ID", "Parent", "Title", "Text", "Rationale", "Applicability", "Compliance Status", "Ver.", "Comments"]
INS_REV_B = [
    ("INS-0001", 1001, "Frame cadence", "The INS shall acquire science frames at a cadence between 1 Hz and 10 Hz.", "Covers all target fields.", "Y", "C", "T", ""),
    ("INS-0002", "1002; 1004", "On-board storage", "The INS shall store at least 72 hours of science data on board.", "Bridges missed ground passes.", "Y", "C", "A", ""),
    ("INS-0003", "1005,1008", "Time distribution", "The INS shall distribute an on-board time reference to all of its units.", "", "Y", "C", "T", ""),
    ("INS-0004", "1004\n1006", "Telecommand execution", "The INS shall execute valid telecommands within 2 s of reception.", "", "Y", "PC", "T", ""),
    ("INS-0005", 1007, "Power budget", "The INS shall draw no more than 38 W from the spacecraft power bus.", "7 W margin to the mission limit.", "Y", "C", "A", ""),
    ("INS-0006", 1003, "Thermal range", "The INS shall meet its performance at interface temperatures between -20 °C and +50 °C.", "", "Y", "C", "T", ""),
    ("INS-0007", 1006, "Upset protection", "The INS shall protect stored science data against single-event upsets.", "", "Y", "C", "A", ""),
    ("INS-0008", 1009, "Calibration lamp", "The INS shall provide a lamp for in-flight flat-field calibration.", "", "Y", "NC", "I", ""),
    ("INS-0009", 1008, "Heater telemetry", "The INS shall report heater currents in housekeeping.", "", "Y", "C", "T", "deleted"),
    ("INS-0010", 1004, "Safe mode", "The INS shall provide a safe mode that is entered autonomously or by command.", "", "Y", "C", "T", "The manual entry command, deleted from an early draft, is back."),
    ("INS-0011", "INS-0010", "Door closure", "In safe mode the INS shall close its aperture door within 60 s.", "", "Y", "C\nC", "T", ""),
    ("INS-0012", "SW-TM-003", "Compression report", "The INS shall report the compression ratio used for each science frame.", "", "Y", "C", "I", ""),
    ("INS-0013", 1001, "Windowed readout", "The INS shall support a windowed detector readout mode.", "Optional mode, not used by DEMO.", "N", "C", "R", ""),
    ("INS-0014", 1008, "Health reporting", "The INS shall report its health status once per second.", "", "Y", "C", "T", ""),
    ("INS-0015", "ABC-A IRD 2001", "Data interface", "The INS shall implement the spacecraft data interface defined in the interface document.", "", "Y", "N/A", "R", ""),
    ("INS-0016", "SRD-0042", "Straylight", "The INS shall suppress straylight from the Sun to below 10⁻⁶ of the target signal.", "", "Y", "NA", "A", ""),
    ("INS-0017", "See operations concept", "Observation plans", "The INS shall accept observation plans of up to 500 commands.", "", "Y", "None", "T", ""),
]
# Revision A: older texts, INS-0007 under another parent, INS-0009 not yet
# deleted, INS-0013 not yet written, INS-0018 still there.
_REV_A_CHANGES = {
    "INS-0001": {"Text": "The INS shall acquire science frames at a cadence of 1 Hz."},
    "INS-0007": {"Parent": 1005},
    "INS-0009": {"Comments": ""},
    "INS-0014": {"Text": "The INS shall report its health status once every 2 seconds."},
}
INS_REV_A = [
    tuple(_REV_A_CHANGES.get(row[0], {}).get(col, value) for col, value in zip(INS_HEADERS, row))
    for row in INS_REV_B
    if row[0] != "INS-0013"
] + [("INS-0018", 1001, "Test pattern", "The INS shall provide a detector test pattern.", "", "Y", "C", "T", "")]

# ── L2 subsystem requirements: semicolon CSV, then its renamed successor ─────
ICU_HEADERS = ["RequirementID", "ParentID", "Title", "Definition", "Verification"]
ICU_ROWS = [
    ("ICU-0001", "INS-0001", "Detector readout", "The ICU shall read out the detector at up to 10 Hz.", "T"),
    ("ICU-0002", "INS-0002", "Mass memory", "The ICU shall provide 64 GB of mass memory.", "I"),
    ("ICU-0003", "INS-0003", "Time distribution", "The ICU shall distribute the on-board time to the detector electronics.", "T"),
    ("ICU-0004", "INS-0004", "Command routing", "The ICU shall decode telecommands and route them to the addressed unit.", "T"),
    ("ICU-0005", "INS-0007", "Memory protection", "The ICU shall protect the mass memory with an error detection and correction code.", "A"),
    ("ICU-0006", "INS-0010", "Safe mode trigger", "The ICU shall switch the instrument to safe mode on loss of spacecraft communication.", "T"),
]
# The DPU document replaces the ICU document: new title, file and ID prefix.
# UpdatesMade names the old identifier where one was carried over.
DPU_HEADERS = ["RequirementID", "ParentID", "Title", "Definition", "Verification", "UpdatesMade"]
DPU_ROWS = [
    ("DPU-0001", "INS-0001", "Detector readout", "The DPU shall read out the detector at cadences between 1 Hz and 10 Hz.", "T", "was ICU-0001"),
    ("DPU-0002", "INS-0002", "Mass memory", "The DPU shall provide 128 GB of mass memory.", "I", "was ICU-0002"),
    ("DPU-0003", "INS-0003", "Time distribution", "The DPU shall distribute the on-board time to the detector electronics.", "T", "was ICU-0003"),
    ("DPU-0004", "INS-0004", "Command routing", "The DPU shall decode telecommands and route them to the addressed unit.", "T", "was ICU-0004"),
    ("DPU-0005", "INS-0002", "Compression", "The DPU shall compress science frames losslessly before storage.", "T", ""),
    ("DPU-0005", "INS-0002", "Compression (copy)", "The DPU shall compress science frames losslessly before storage.", "T", ""),
    ("DPU-0006", "INS-0004", "Time-tagged commands", "The DPU shall execute time-tagged telecommands at their release time.", "T", ""),
    ("DPU-0007", "INS-0007", "Memory protection", "The DPU shall protect the mass memory with an error detection and correction code.", "A", ""),
    ("DPU-0008", "INS-0007 DPU-0008", "Memory scrubbing", "The DPU shall scrub the mass memory at least once per hour.", "T", ""),
    ("DPU-0009", "INS-0002", "Link termination", "The DPU shall terminate each data link with 100 Ω ± 10 % differential impedance.", "I", ""),
    ("DPU-OR-01", "INS-0002", "Recorder fill level", "The DPU shall keep the on-board recorder fill level below 90 %.", "T", ""),
    ("DPU-0010", "INS-0002", "Recorder partitions", "Deleted: the recorder is no longer partitioned.", "I", ""),
]

# ── L2 power requirements: PDF with a ruled table (two pages) ────────────────
PSU_HEADERS = ["ID", "Parent", "Text", "Verification"]
PSU_PAGES = [
    [
        ("PSU-01", "INS-0005", "The PSU shall supply the INS with a regulated 28 V ± 1 V bus.", "T"),
        ("PSU-02", "INS-0005", "The PSU shall limit the inrush current to 3 A for at most 10 ms.", "T"),
        ("PSU-03", "INS-0007", "The PSU shall protect each secondary output against overcurrent.", "T"),
    ],
    [
        ("PSU-04", "INS-0003, INS-0005", "The PSU shall synchronise its converters to a clock derived from the on-board time reference.", "R"),
        ("PSU-05", "INS-0005", "The PSU shall report its output voltages and currents in housekeeping.", "T"),
    ],
]

# ── L2 detector readout requirements: PDF, keyword-line layout (two pages) ───
# (ID, Source, definition lines, verification, compliance). DET-005's second
# definition line holds "APID : ..." — a keyword inside the text. The last
# block reuses an INS identifier: a duplicate across documents.
DET_PAGES = [
    [
        ("DET-001", "INS-0001", ["The DET shall digitise each detector pixel with a resolution of 16 bit."], "Test", "C"),
        ("DET-002", "INS-0003", ["The DET shall time-stamp each detector frame with a resolution of 10 µs."], "Test", "C"),
        ("DET-003", "DPU-0004", ["The DET shall execute configuration commands received from the DPU."], "Test", "C"),
    ],
    [
        ("DET-004", "INS-0005", ["The DET shall consume less than 6 W in all operating modes."], "Analysis", "PC"),
        ("DET-005", "INS-0001", ["The DET shall report its status in housekeeping packets with", "APID : 0x1A3 at a rate of 1 Hz."], "Test", "C"),
        ("INS-0005", "1007", ["The INS shall draw no more than 38 W from the spacecraft power bus."], "Analysis", "C"),
    ],
]

# ── L2 thermal requirements: comma-delimited CSV, cp1252-encoded ─────────────
THM_HEADERS = ["RequirementID", "ParentID", "Title", "Definition", "Verification"]
THM_ROWS = [
    ("THM-01", "INS-0006", "Detector temperature", "The THM shall keep the detector at -40 °C ± 0.5 °C during science operations.", "T"),
    ("THM-or-02", "INS-0006", "Operating range", "The THM shall keep the electronics within their operating range of -20 °C to +50 °C.", "T"),
    ("THM-03", "INS-0005", "Heater power", "The THM heater power shall not exceed 4 W.", "A"),
    ("THM-04", "XY-B INS 0006", "Temperature accuracy", "The THM shall measure the detector temperature with an accuracy of 0.1 °C (Maßtoleranz).", "T"),
    ("THM-and-05", "INS-0006", "Radiator sizing", "The THM shall size the radiator for the hot operational case.", "A"),
]

# ── L3 software requirements: .csv_SEMICOLON, csvsimple brace format ────────
# RequirementID comes from the ID template SW-{Area}-{Num}; Num keeps its
# leading zeros. Braces group a field; TM-005 has a ';' inside its braces.
ASW_HEADER = "Area;Num;Title;Text;Parent;Verification"
ASW_REV_B = [
    "TM;001;Frame acquisition;The ASW shall acquire detector frames at the commanded cadence.;DPU-0001;T",
    "TM;002;Frame storage;The ASW shall write each science frame to mass memory within 0.5 s.;DPU-0002 ICU-0002;T",
    "TM;003;Frame compression;The ASW shall compress science frames with the commanded algorithm.;DPU-0005;T",
    "TM;004;Frame time stamp;The ASW shall time-stamp each science frame with a resolution of ≤ 10 µs.;ICU-0003;T",
    "TM;005;Compression modes;{The ASW shall support three compression modes: none; lossless; near-lossless.};DPU-0005;T",
    "TC;001;Command check;The ASW shall verify the checksum of each received telecommand.;DPU-0004;T",
    "TC;002;Time-tagged commands;The ASW shall release time-tagged telecommands within 1 s of their release time.; DPU-0006 ;T",
    "TC;003;Unknown APID;{The ASW shall reject telecommands addressed to an unknown APID.};DPU-0004;T",
    "HK;001;Housekeeping collection;The ASW shall collect all housekeeping parameters once per second.;DPU-0006 SW-HK-002;T",
    "HK;002;Housekeeping packet;The ASW shall pack the collected parameters into one housekeeping packet.;SW-HK-001;T",
    "HK;003;Heater control;The ASW shall control the detector heater with a dead band of 0.2 °C.;THM-or-02 and THM-and-05;T",
    "HK;004;Time status;The ASW shall report the time synchronisation status in housekeeping.;dpu-0003;T",
    "MM;001;Error correction;The ASW shall correct single-bit errors when reading the mass memory.;ICU-0005;T",
    "MM;002;Recorder limit;The ASW shall stop recording when the recorder fill level exceeds 90 %.;DPU-OR-01 DPU-0010;T",
    "SM;001;Communication loss;The ASW shall enter safe mode after 60 s without spacecraft communication.;ICU-0006;T",
]
# Revision A still names the ICU identifiers and lacks HK-004 and MM-002.
_REV_A_PARENTS = {
    "TM;001": "ICU-0001", "TM;002": "ICU-0002", "TM;003": "ICU-0002", "TM;005": "ICU-0002",
    "TC;001": "ICU-0004", "TC;002": "ICU-0004", "TC;003": "ICU-0004", "HK;001": "ICU-0004 SW-HK-002",
}


def _rev_a_line(line: str) -> str:
    fields = line.split(";")
    key = ";".join(fields[:2])
    if key not in _REV_A_PARENTS:
        return line
    fields[-2] = _REV_A_PARENTS[key]
    return ";".join(fields)


ASW_REV_A = [_rev_a_line(line) for line in ASW_REV_B if not line.startswith(("HK;004", "MM;002"))]

# ── Extra links: operations requirements tracing to several levels ───────────
# The last header is the number 1 (a review-round column), not a string.
OPS_HEADERS = ["RequirementID", "ParentID", "Title", "Definition", 1]
OPS_ROWS = [
    ("OPS-001", 1002, "Pass planning", "Operations shall plan ground station passes so that science data reach the ground within 48 hours.", "ok"),
    ("OPS-002", "INS-0006", "Temperature monitoring", "Operations shall check the INS interface temperatures during every ground pass.", ""),
    ("OPS-003", "DPU-0002", "Memory monitoring", "Operations shall check the mass memory fill level at least once per day.", "ok"),
    ("OPS-004", "SW-TC-002", "Command uplink", "Operations shall uplink time-tagged command sequences at least 24 hours ahead.", ""),
    ("OPS-005", "INS-0004, SW-TC-001", "Command verification", "Operations shall verify the execution of every critical telecommand.", ""),
]


# ── writers ──────────────────────────────────────────────────────────────────

def write_xlsx(path: Path, sheet: str, headers: list, rows: list) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(headers)
    for row in rows:
        ws.append([None if v == "" else v for v in row] if row else [])
    wb.properties.creator = CREATOR
    wb.properties.lastModifiedBy = None
    wb.properties.created = FIXED_TIME
    wb.save(path)
    _fix_xlsx_time(path)


def _fix_xlsx_time(path: Path) -> None:
    """openpyxl stamps docProps "modified" and every zip entry with the time of
    saving; both are set to FIXED_TIME so a rebuild reproduces the same bytes."""
    with zipfile.ZipFile(path) as zin:
        entries = [(info, zin.read(info)) for info in zin.infolist()]
    stamp = FIXED_TIME.strftime("%Y-%m-%dT%H:%M:%SZ")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zout:
        for info, data in entries:
            if info.filename == "docProps/core.xml":
                data = re.sub(rb"(<dcterms:modified[^>]*>)[^<]*", rb"\g<1>" + stamp.encode(), data)
            zout.writestr(zipfile.ZipInfo(info.filename, FIXED_TIME.timetuple()[:6]), data,
                          compress_type=zipfile.ZIP_DEFLATED)


def write_csv(path: Path, headers: list, rows: list, delimiter: str, encoding: str) -> None:
    with path.open("w", encoding=encoding, newline="") as fh:
        writer = csv.writer(fh, delimiter=delimiter, lineterminator="\n")
        writer.writerow(headers)
        writer.writerows(rows)


def _save_pdf(doc, path: Path, title: str) -> None:
    doc.set_metadata({
        "title": title, "author": "", "subject": "", "keywords": "",
        "creator": CREATOR, "producer": CREATOR,
        "creationDate": "D:20260101000000Z", "modDate": "D:20260101000000Z",
    })
    doc.save(path, garbage=4, deflate=True, no_new_id=True)


def _page(doc, title: str, number: int, total: int):
    """A page with a running header and footer (cut away by header_pt/footer_pt)."""
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 40), title, fontsize=9)
    page.insert_text((50, 815), f"Page {number} of {total}", fontsize=9)
    return page


def write_keyword_pdf(path: Path, title: str, pages: list) -> None:
    doc = pymupdf.open()
    for number, blocks in enumerate(pages, 1):
        page = _page(doc, title, number, len(pages))
        y = 90
        for req_id, source, definition, verification, compliance in blocks:
            lines = [f"ID : {req_id}", "Object Type : Requirement", *definition,
                     f"Source : {source}", f"Verification Method : {verification}",
                     f"Compliance : {compliance}", "Subsystem Allocation : DET",
                     "Justification & Comments :", "Compliance Comment :"]
            for line in lines:
                page.insert_text((50, y), line, fontsize=10)
                y += 14
            y += 14
    _save_pdf(doc, path, title)


def write_table_pdf(path: Path, title: str, headers: list, pages: list) -> None:
    widths = [70, 110, 270, 70]
    chars = [12, 20, 52, 12]  # wrap width per column at 9 pt
    doc = pymupdf.open()
    for number, rows in enumerate(pages, 1):
        page = _page(doc, title, number, len(pages))
        y = 80
        for row in [headers, *rows]:
            cells = [textwrap.wrap(str(value), width) for value, width in zip(row, chars)]
            height = 6 + 12 * max(len(c) for c in cells)
            x = 40
            for lines, width in zip(cells, widths):
                page.draw_rect(pymupdf.Rect(x, y, x + width, y + height), color=(0, 0, 0), width=0.8)
                for i, line in enumerate(lines):
                    page.insert_text((x + 3, y + 12 + 12 * i), line, fontsize=9)
                x += width
            y += height
    _save_pdf(doc, path, title)


def build(out_dir: Path) -> list:
    """Write every example document into ``out_dir``; returns the file names."""
    out_dir.mkdir(parents=True, exist_ok=True)
    mrd_rows = [
        None if row is None else
        {"RequirementID": row[0], "Type": "Requirement", "Title": row[1], "Definition": row[2], "Verification": row[3]}
        for row in MRD_ROWS
    ]
    files = {
        "L0_MRD_mission_requirements.xlsx": lambda p: write_xlsx(
            p, "MRD", STANDARD_HEADERS,
            [[r.get(h, "") for h in STANDARD_HEADERS] if r else None for r in mrd_rows]),
        "L1_INS_instrument_requirements_revA.xlsx": lambda p: write_xlsx(p, "INS", INS_HEADERS, INS_REV_A),
        "L1_INS_instrument_requirements_revB.xlsx": lambda p: write_xlsx(p, "INS", INS_HEADERS, INS_REV_B),
        "L2_ICU_subsystem_requirements.csv": lambda p: write_csv(p, ICU_HEADERS, ICU_ROWS, ";", "utf-8"),
        "L2_DPU_subsystem_requirements.csv": lambda p: write_csv(p, DPU_HEADERS, DPU_ROWS, ";", "utf-8"),
        "L2_PSU_power_requirements.pdf": lambda p: write_table_pdf(
            p, "DEMO-INS-PSU-RS  Power Supply Unit Requirements  Issue 1", PSU_HEADERS, PSU_PAGES),
        "L2_DET_detector_readout_requirements.pdf": lambda p: write_keyword_pdf(
            p, "DEMO-INS-DET-RS  Detector Readout Requirements  Issue 1", DET_PAGES),
        "L2_THM_thermal_requirements.csv": lambda p: write_csv(p, THM_HEADERS, THM_ROWS, ",", "cp1252"),
        "L3_ASW_software_requirements_revA.csv_SEMICOLON": lambda p: p.write_text(
            "\n".join([ASW_HEADER, *ASW_REV_A]) + "\n", encoding="utf-8"),
        "L3_ASW_software_requirements_revB.csv_SEMICOLON": lambda p: p.write_text(
            "\n".join([ASW_HEADER, *ASW_REV_B]) + "\n", encoding="utf-8"),
        "OPS_operations_requirements.xlsx": lambda p: write_xlsx(p, "OPS", OPS_HEADERS, OPS_ROWS),
    }
    for name, write in files.items():
        write(out_dir / name)
    return sorted(files)


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "documents"
    for name in build(target):
        print(target / name)
