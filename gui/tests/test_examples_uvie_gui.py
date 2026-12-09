"""The UVIE example (../examples/uvie/) in the GUI, as its README says: the
DEMO documents UVIE derives from and UVIE's own file imported, then UVIE's file
downloaded from its settings with the ReferenceId column refreshed. It is the
file the CLI writes (examples/uvie/expected/)."""
from pathlib import Path

import pytest

from rm_sprint.models import Document, Project
from rm_sprint.services import importer

pytestmark = pytest.mark.rm

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
UVIE = EXAMPLES / "uvie"
TEMPLATE = "R-{Cat}-{N}/{Type}{Ver}"
# (label, level, file, run_import arguments): the README's import steps
STEPS = [
    ("MRD", 0, EXAMPLES / "documents" / "L0_MRD_mission_requirements.xlsx", {}),
    ("INS", 1, EXAMPLES / "documents" / "L1_INS_instrument_requirements_revB.xlsx",
     {"column_mappings": {"rationale": "Remarks"}}),
    ("DPU", 2, EXAMPLES / "documents" / "L2_DPU_subsystem_requirements.csv", {}),
    ("UVIE", 3, UVIE / "UVIE_software_requirements.csv_SEMICOLON",
     {"id_template": TEMPLATE, "column_mappings": {"cat": "skip", "n": "skip"}}),
]


def test_uvie_file_downloads_with_its_reference_column_refreshed(client, db):
    project = Project(code="UVIE", name="UVIE example")
    db.add(project)
    db.flush()
    for label, level, path, recipe in STEPS:
        doc = Document(project_id=project.id, label=label, hierarchy_level=level,
                       id_template=recipe.get("id_template", ""))
        db.add(doc)
        db.flush()
        stored = importer.save_upload(project, path.name, path.read_bytes())
        importer.run_import(db, project, doc, stored, original_filename=path.name, **recipe)
    db.commit()

    url = f"/projects/{project.slug}/documents/{doc.id}"
    assert 'name="column" value="ReferenceId"' in client.get(url + "/settings").text
    response = client.get(url + "/refreshed-source", params={"column": "ReferenceId"})
    assert response.status_code == 200
    expected = UVIE / "expected" / "UVIE_software_requirements_refreshed.csv_SEMICOLON"
    assert response.content == expected.read_bytes()
