#!/usr/bin/env python3
"""Generate the training documents in examples/training/ (docs/TRAINING.md).

An invented instrument, "DEMO", laid out the way real customer documents are:
each specification an xlsx with an Introduction, a Change Log and a
Requirements Table (ID, Source ID one level up, Title, Description, ...), and
the software team's own requirements in a csvsimple file whose IDs are built
from four columns. Requirements derived at a level say "Created" instead of a
parent, as in the ASW and software documents. Two findings real traces always
have are in it on purpose: a requirement nobody derives from yet, and a Source
ID with a typo.

    python examples/training/build_training.py            # rewrite examples/training/
    python examples/training/build_training.py OUT_DIR    # write somewhere else
"""
import sys
from pathlib import Path

from openpyxl import Workbook

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from build_examples import CREATOR, FIXED_TIME, _fix_xlsx_time  # noqa: E402

HEADERS = ["ID", "Source ID", "Title", "Description", "Comments", "Verification Method",
           "Statement of Compliance", "Comment on Compliance"]

# (ID, Source ID, Title, Description, Comments, Verification Method)
PRD = [
    ("PRD-0010", "", "Science frames", "The payload shall acquire science frames of the target field at a cadence of 1 s.", "", "T"),
    ("PRD-0020", "", "Fine guidance", "The payload shall provide the spacecraft with the target centroid at 10 Hz.", "", "T"),
    ("PRD-0030", "", "Health reporting", "The payload shall report its health to ground in housekeeping telemetry.", "", "T"),
    ("PRD-0040", "", "Commanding", "The payload shall be operable by time-tagged telecommands.", "", "T"),
    ("PRD-0050", "", "Power", "The payload shall draw no more than 45 W in any operating mode.", "", "A"),
    ("PRD-0060", "", "Lifetime", "The payload shall meet its performance for a mission lifetime of 4 years.", "", "A"),
]

INS = [
    ("R-INS-0010", "PRD-0010", "Frame acquisition", "The instrument shall read out the detector once per second.", "", "T"),
    ("R-INS-0020", "PRD-0010", "Exposure time", "The instrument shall support exposure times from 0.1 s to 1 s in steps of 0.1 s.", "", "T"),
    ("R-INS-0030", "PRD-0020", "Centroid output", "The instrument shall compute the target centroid from each guiding frame.", "", "T"),
    ("R-INS-0040", "PRD-0020", "Centroid latency", "The centroid shall reach the spacecraft within 100 ms of the end of the exposure.", "", "T"),
    ("R-INS-0050", "PRD-0030", "Housekeeping", "The instrument shall report voltages, currents and temperatures every 8 s.", "", "T"),
    ("R-INS-0060", "PRD-0030", "Events", "The instrument shall report every anomaly it detects as an event.", "", "T"),
    ("R-INS-0070", "PRD-0040", "Time-tagged commands", "The instrument shall execute time-tagged telecommands at their time tag within 10 ms.", "", "T"),
    ("R-INS-0080", "PRD-0050", "Power budget", "The instrument shall draw no more than 18 W in science mode.", "", "A"),
    ("R-INS-0090", "PRD-0060", "Detector annealing", "The instrument shall be able to anneal the detector at 300 K.", "", "R"),
    ("R-INS-0100", "PRD-0030, PRD-0040", "Safe mode", "The instrument shall enter safe mode on any unrecoverable anomaly.", "", "T"),
]

# The second issue: R-INS-0040 tightened, R-INS-0090 replaced by R-INS-0110.
INS_ISSUE_2 = [
    row if row[0] not in ("R-INS-0040", "R-INS-0090") else
    ("R-INS-0040", "PRD-0020", "Centroid latency", "The centroid shall reach the spacecraft within 50 ms of the end of the exposure.", "", "T")
    if row[0] == "R-INS-0040" else
    ("R-INS-0090", "PRD-0060", "Detector annealing", "The instrument shall be able to anneal the detector at 300 K.",
     "Deleted, replaced by R-INS-0110.", "R")
    for row in INS
] + [
    ("R-INS-0110", "PRD-0060", "Detector annealing", "The instrument shall be able to anneal the detector at 300 K for at least 12 h.", "Replaces R-INS-0090.", "T"),
]

ICU = [
    ("R-ICU-0010", "R-INS-0010", "Detector readout", "The ICU shall start a detector readout on every 1 s cadence tick.", "", "T"),
    ("R-ICU-0020", "R-INS-0020", "Exposure control", "The ICU shall set the exposure time commanded by the software.", "", "T"),
    ("R-ICU-0030", "R-INS-0030", "Centroid computation", "The ICU shall provide the processing for the centroid computation.", "", "A"),
    ("R-ICU-0040", "R-INS-0030, R-INS-0040", "Spacecraft interface", "The ICU shall send the centroid to the spacecraft over the MIL-STD-1553 bus.", "", "T"),
    ("R-ICU-0050", "R-INS-0050", "Housekeeping acquisition", "The ICU shall sample all housekeeping channels every second.", "", "T"),
    ("R-ICU-0060", "R-INS-0060", "Event packets", "The ICU shall send events as PUS service 5 packets.", "", "T"),
    ("R-ICU-0070", "R-INS-0070", "On-board time", "The ICU shall keep on-board time synchronised to the spacecraft time within 1 ms.", "", "T"),
    ("R-ICU-0080", "R-INS-0080", "Power switching", "The ICU shall switch the detector supply with a latching relay.", "Hardware only.", "I"),
    ("R-ICU-0090", "R-INS-0100", "Watchdog", "The ICU shall reset the processor when the watchdog is not serviced for 2 s.", "", "T"),
    ("R-ICU-0100", "R-INS-0100", "Memory scrubbing", "The ICU shall correct single-bit errors in its working memory.", "", "T"),
]

ASW = [
    ("R-ASW-0010", "R-ICU-0010", "Readout scheduling", "The software shall command a detector readout at every cadence tick.", "", "T"),
    ("R-ASW-0020", "R-ICU-0020, R-INS-0020", "Exposure commanding", "The software shall accept exposure times from 0.1 s to 1 s and reject any other.", "", "T"),
    ("R-ASW-0030", "R-ICU-0030", "Centroid algorithm", "The software shall compute the centroid with a weighted centre of gravity.", "", "T"),
    ("R-ASW-0040", "R-ICU-0040", "Centroid packet", "The software shall send the centroid within 20 ms of its computation.", "", "T"),
    ("R-ASW-0050", "R-ICU-0050", "Housekeeping collection", "The software shall collect all housekeeping channels every second.", "", "T"),
    ("R-ASW-0060", "R-ICU-0050, R-INS-0050", "Housekeeping packet", "The software shall send a housekeeping packet every 8 s.", "", "T"),
    ("R-ASW-0070", "R-ICU-0060", "Event generation", "The software shall raise an event for every out-of-limit housekeeping value.", "", "T"),
    ("R-ASW-0080", "R-ICU-0070", "Time synchronisation", "The software shall synchronise on-board time on every spacecraft time message.", "", "T"),
    ("R-ASW-0090", "R-ICU-0070, R-INS-0070", "Time-tagged schedule", "The software shall hold at least 256 time-tagged telecommands.", "", "T"),
    ("R-ASW-0100", "R-ICU-0090", "Watchdog servicing", "The software shall service the watchdog every 500 ms.", "", "T"),
    ("R-ASW-0110", "R-ICU-0090, R-INS-0100", "Safe mode transition", "The software shall switch to safe mode within 1 s of an unrecoverable anomaly.", "", "T"),
    ("R-ASW-0120", "R-ICU-0110", "Memory scrub task", "The software shall scrub the whole working memory every 10 minutes.", "", "T"),  # typo: R-ICU-0100
    ("R-ASW-0130", "Created", "Boot self-test", "The software shall test the processor and its working memory at every boot.", "Derived by the software supplier.", "T"),
]

# The software team's own file: csvsimple, ID = R-{Cat}-{N}/{Type}{Ver}
FSW_HEADERS = ["Cat", "N", "Type", "Ver", "ShortText", "Text", "Comment", "CloseOut", "Test", "CodeTrace",
               "TopLevelReq", "ReferenceId"]
FSW = [
    ("ACQ", "01", "F", "1", "Readout timer", "The software shall raise the readout command from the 1 Hz timer interrupt.", "", "", "UT-ACQ-01", "acq_timer.c", "R-ICU-0010", "R-ASW-0010"),
    ("ACQ", "02", "F", "1", "Exposure handler", "The software shall range-check the exposure time of every exposure command.", "", "", "UT-ACQ-02", "acq_cmd.c", "R-ICU-0020", "R-ASW-0020, R-ICU-0020"),
    ("CEN", "01", "F", "1", "Centre of gravity", "The software shall compute the weighted centre of gravity of the guiding window.", "", "", "UT-CEN-01", "cen_cog.c", "R-ICU-0030", "R-ASW-0030"),
    ("CEN", "02", "F", "1", "Centroid output", "The software shall write the centroid to the 1553 subaddress 5.", "", "", "IT-CEN-02", "cen_out.c", "R-ICU-0040", "R-ASW-0040"),
    ("HK", "01", "F", "1", "Housekeeping sampling", "The software shall sample the 24 housekeeping channels from the 1 Hz task.", "", "", "UT-HK-01", "hk_sample.c", "R-ICU-0050", "R-ASW-0050"),
    ("HK", "02", "F", "1", "Housekeeping report", "The software shall build PUS service 3 packets from the latest samples.", "", "", "UT-HK-02", "hk_report.c", "R-ICU-0050", "R-ASW-0060"),
    ("EVT", "01", "F", "1", "Limit monitoring", "The software shall compare each housekeeping sample with its limits.", "", "", "UT-EVT-01", "evt_limits.c", "R-ICU-0060", "R-ASW-0070"),
    ("TIM", "01", "F", "2", "Time update", "The software shall set on-board time from the spacecraft time message.", "", "", "IT-TIM-01", "tim_sync.c", "R-ICU-0070", "R-ASW-0080, R-ASW-0090"),
    ("MON", "01", "F", "1", "Watchdog kick", "The software shall service the watchdog from the lowest-priority task.", "", "", "UT-MON-01", "mon_wd.c", "R-ICU-0090", "R-ASW-0100"),
    ("MON", "02", "F", "1", "Safe mode entry", "The software shall stop all science tasks before it enters safe mode.", "", "", "IT-MON-02", "mon_safe.c", "R-ICU-0090", "R-ASW-0110"),
    ("DET", "01", "F", "1", "Annealing heater", "The software shall regulate the annealing heater to 300 K within 2 K.", "", "", "UT-DET-01", "det_anneal.c", "R-INS-0090", "R-INS-0090"),
    ("MEM", "01", "F", "1", "Scrub task", "The software shall read and rewrite 64 KiB of working memory per second.", "", "", "UT-MEM-01", "mem_scrub.c", "R-ICU-0100", "R-ASW-0120"),
    ("BOOT", "02", "F", "1", "Memory test", "The software shall run a march test over the working memory before it starts the application.", "", "", "UT-BOOT-02", "boot_ram.c", "", "R-ASW-0130"),
    ("BOOT", "01", "F", "1", "Image checksum", "The software shall verify the checksum of its image before it starts.", "Derived by the software team.", "", "UT-BOOT-01", "boot_crc.c", "", "Created"),
]

DOCUMENTS = {
    # file name: (title, issue, change log, rows)
    "DEMO-PL-RS-001_i3.0_Payload_Requirements_Document.xlsx":
        ("DEMO Payload Requirements Document", "3.0", [("3.0", "2026-03-02", "PRD-0050 power raised to 45 W")], PRD),
    "DEMO-INST-RS-001_i2.0_Instrument_Requirements_Specification.xlsx":
        ("DEMO Instrument Requirements Specification", "2.0", [("2.0", "2026-04-15", "Exposure time range added")], INS),
    "DEMO-INST-RS-004_i1.1_ICU_Requirements_Specification.xlsx":
        ("DEMO ICU Requirements Specification", "1.1", [("1.1", "2026-05-20", "Memory scrubbing added")], ICU),
    "DEMO-INST-RS-015_i1.0_ASW_Requirements_Specification.xlsx":
        ("DEMO Application Software Requirements Specification", "1.0", [("1.0", "2026-06-01", "First issue")], ASW),
    "issue2/DEMO-INST-RS-001_i2.1_Instrument_Requirements_Specification.xlsx":
        ("DEMO Instrument Requirements Specification", "2.1",
         [("2.0", "2026-04-15", "Exposure time range added"),
          ("2.1", "2026-09-10", "R-INS-0040 latency 50 ms; R-INS-0090 replaced by R-INS-0110")], INS_ISSUE_2),
}
FSW_FILE = "DEMO-SW-RS-001_v1.2_Flight_Software_Requirements.csv_SEMICOLON"


def write_spec(path: Path, title: str, issue: str, changes: list, rows: list) -> None:
    wb = Workbook()
    intro = wb.active
    intro.title = "Introduction"
    for line in (title, f"Issue {issue}", "", "This document is part of the DEMO training set. All content is invented."):
        intro.append([line])
    log = wb.create_sheet("Change Log")
    log.append(["Issue", "Date", "Change"])
    for change in changes:
        log.append(list(change))
    table = wb.create_sheet("Requirements Table")
    table.append(HEADERS)
    for row in rows:
        table.append([v or None for v in row] + [None, None])
    wb.properties.creator = CREATOR
    wb.properties.lastModifiedBy = None
    wb.properties.created = FIXED_TIME
    wb.save(path)
    _fix_xlsx_time(path)


def csvsimple_cell(value: str) -> str:
    return "{" + value + "}" if ";" in value else value


def build(target: Path) -> list:
    for name, (title, issue, changes, rows) in DOCUMENTS.items():
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        write_spec(target / name, title, issue, changes, rows)
    lines = [";".join(FSW_HEADERS)] + [";".join(csvsimple_cell(v) for v in row) for row in FSW]
    (target / FSW_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [*DOCUMENTS, FSW_FILE]


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    for name in build(out):
        print(out / name)
