"""Import flow: upload -> inspect/mapping -> run, plus document deletion.

PDFs take a detour between upload and mapping: import_inspect sends a PDF to
pdf_setup.html instead of straight to import_mapping.html, and the PDF-specific
routes below (pdf_page_image / import_pdf_preview / import_pdf_confirm) run the
page browser, live-preview and settings-confirmation steps of that detour before
handing off into the same import_mapping.html / import_run every other file type
uses. The PDF reader is the core's (processors/pdf_extract.py).
"""
import json
import re
from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Document, Requirement, project_row
from ..rm_bridge import InteractiveInputRequired, rm
from ..services import importer, supersession, tracing
from ..services.tracing import ordered_documents
from ..web import get_project_or_404, redirect, templates

router = APIRouter()


def _pdf_form(
    excluded_pages: str = Form(""),
    header_pt: float = Form(0),
    footer_pt: float = Form(0),
    scheme: str = Form("table"),
    table_index: int = Form(0),
    start_label: str = Form(""),
    end_label: str = Form(""),
    delimiter: str = Form(""),
    fields_json: str = Form(""),
    start_pattern: str = Form(""),
    body_field: str = Form(""),
    stop_pattern: str = Form(""),
) -> dict:
    """The PDF settings form, as the preview and the confirm step both post it."""
    return dict(locals())


def _meta_form(
    doc_mode: str = Form("new"),
    label: str = Form(""),
    title: str = Form(""),
    doc_code: str = Form(""),
    revision: str = Form(""),
    hierarchy_level: str = Form(""),
    source_kind: str = Form("third_party"),
    id_template: str = Form(""),
) -> dict:
    """The target document's fields, carried from the upload form to the mapping screen."""
    return dict(locals())


def _pdf_settings(page_count: int, form: dict) -> dict:
    pdf_extract = rm().pdf_extract
    settings_dict = {
        "scheme": form["scheme"],
        "excluded_pages": pdf_extract.parse_page_ranges(form["excluded_pages"], page_count),
        "header_pt": form["header_pt"],
        "footer_pt": form["footer_pt"],
        "table_index": form["table_index"],
    }
    if form["scheme"] == "keyword_line":
        settings_dict["start_label"] = form["start_label"] or pdf_extract.DEFAULT_START_LABEL
        settings_dict["end_label"] = form["end_label"] or pdf_extract.DEFAULT_END_LABEL
        settings_dict["delimiter"] = form["delimiter"] or pdf_extract.DEFAULT_DELIMITER
        try:
            fields = json.loads(form["fields_json"]) if form["fields_json"] else {}
        except ValueError:
            fields = {}
        settings_dict["fields"] = fields or dict(pdf_extract.DEFAULT_KEYWORD_FIELDS)
        # Advanced, optional: for a document with no per-field labels at all —
        # several values packed onto one line, e.g. "ABC-SPW-0001 / Created /
        # T" — see pdf_extract.extract_keyword_line's start_pattern/body_field/
        # stop_pattern for what each does. Leaving start_pattern blank keeps the
        # ordinary start_label/end_label behaviour.
        if form["start_pattern"].strip():
            settings_dict["start_pattern"] = form["start_pattern"].strip()
            settings_dict["body_field"] = form["body_field"].strip()
            settings_dict["stop_pattern"] = form["stop_pattern"].strip()
    return settings_dict


@router.get("/projects/{project_slug}/import")
def import_form(project_slug: str, request: Request, db: Session = Depends(get_db)):
    project = get_project_or_404(db, project_slug)
    return templates.TemplateResponse(
        request=request,
        name="import_form.html",
        context={"project": project, "documents": ordered_documents(project)},
    )


@router.post("/projects/{project_slug}/import/inspect")
async def import_inspect(
    project_slug: str,
    request: Request,
    db: Session = Depends(get_db),
    file: UploadFile | None = File(None),
    stored_path: str = Form(""),
    sheet_name: str = Form(""),
    header_row: int | None = Form(None),
    meta: dict = Depends(_meta_form),
    batch: str = Form(""),
):
    project = get_project_or_404(db, project_slug)
    try:
        if file is not None and file.filename:
            content = await file.read()
            if not content:
                return redirect(f"/projects/{project.slug}/import", err="Uploaded file is empty")
            path = importer.save_upload(project, file.filename, content)
            original_filename = file.filename
        elif stored_path:
            path = importer.validate_stored_path(stored_path)
            original_filename = path.name
        else:
            return redirect(f"/projects/{project.slug}/import", err="Please choose a file")

        if importer.detect_kind(path) == "pdf":
            return _pdf_setup_page(request, project, path, original_filename, meta, batch)
        inspection = importer.inspect_file(path, *_layout(db, project, meta, sheet_name, header_row))
    except ValueError as exc:
        return redirect(f"/projects/{project.slug}/import", err=str(exc))

    return _mapping_page(request, project, inspection, original_filename, meta, batch,
                         _saved_mapping(db, project, meta, inspection))


def _layout(db: Session, project, meta: dict, sheet_name: str = "", header_row: int | None = None) -> tuple:
    """The sheet and header row to read a file by: as chosen on the page, else
    for an update the ones its document was imported with (a new issue of a
    workbook keeps its layout), else the first sheet with an ID column, row 1."""
    document = project_row(db, Document, meta["doc_mode"], project)
    return (sheet_name or (document.sheet_name if document else "") or None,
            header_row or (document.header_row if document else 1) or 1)


def _pdf_setup_page(request, project, path, original_filename, meta, batch):
    pdf_extract = rm().pdf_extract
    _width_pt, height_pt = pdf_extract.page_size(path)
    return templates.TemplateResponse(
        request=request,
        name="pdf_setup.html",
        context={
            "project": project,
            "stored_path": str(path),
            "original_filename": original_filename,
            "page_count": pdf_extract.page_count(path),
            "page_height_pt": height_pt,
            "meta": meta,
            "batch": batch,
            "default_fields_json": json.dumps(pdf_extract.DEFAULT_KEYWORD_FIELDS),
        },
    )


def _mapping_page(request, project, inspection, original_filename, meta, batch, saved_mapping):
    return templates.TemplateResponse(
        request=request,
        name="import_mapping.html",
        context={
            "project": project,
            "inspection": inspection,
            "original_filename": original_filename,
            "meta": meta,
            "batch": batch,
            "saved_mapping": saved_mapping,
        },
    )


def _saved_mapping(db: Session, project, meta: dict, inspection) -> dict:
    """An update starts from the mapping its document was imported with: a
    column the new file still has is offered with the earlier answer. An
    automatic column the stored mapping sends elsewhere (a re-map) moves from
    the suggestions to the columns to map, preselected with its stored target:
    the bulk import posts the columns to map, not the suggestions."""
    document = project_row(db, Document, meta["doc_mode"], project)
    saved = document.mapping_dict() if document else {}
    moved = {c for c, t in inspection.auto_mapping.items() if saved.get(c, t) != t}
    inspection.auto_mapping = {c: t for c, t in inspection.auto_mapping.items() if c not in moved}
    inspection.unmapped = [c for c in inspection.columns if c in moved or c in inspection.unmapped]
    return saved


@router.get("/projects/{project_slug}/import/pdf-page")
def import_pdf_page(
    project_slug: str,
    db: Session = Depends(get_db),
    stored_path: str = "",
    page: int = Query(0, ge=0),
    dpi: int = Query(110, ge=20, le=300),  # memory grows with dpi squared
):
    get_project_or_404(db, project_slug)
    try:
        path = importer.validate_stored_path(stored_path)
        png = rm().pdf_extract.render_page_png(path, page, dpi=dpi)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return Response(content=png, media_type="image/png")


@router.post("/projects/{project_slug}/import/pdf-preview")
async def import_pdf_preview(
    project_slug: str,
    request: Request,
    db: Session = Depends(get_db),
    stored_path: str = Form(...),
    pdf_form: dict = Depends(_pdf_form),
):
    get_project_or_404(db, project_slug)
    try:
        path = importer.validate_stored_path(stored_path)
        total_pages = rm().pdf_extract.page_count(path)
        settings_dict = _pdf_settings(total_pages, pdf_form)
        # Cap the preview to the first 5 included pages — this runs on every
        # settings tweak, so it stays fast even on a 139-page document; the
        # confirm step below runs the same function over every included page.
        included = [i for i in range(total_pages) if i not in settings_dict["excluded_pages"]]
        settings_dict["excluded_pages"] = [i for i in range(total_pages) if i not in included[:5]]
        columns, rows = rm().pdf_extract.extract(path, settings_dict)
        error = None
    except ValueError as exc:
        columns, rows, error = [], [], str(exc)

    return templates.TemplateResponse(
        request=request,
        name="_pdf_preview.html",
        context={"columns": columns, "rows": rows[:30], "row_count": len(rows), "error": error},
    )


@router.post("/projects/{project_slug}/import/pdf-confirm")
def import_pdf_confirm(
    project_slug: str,
    request: Request,
    db: Session = Depends(get_db),
    stored_path: str = Form(...),
    original_filename: str = Form(""),
    pdf_form: dict = Depends(_pdf_form),
    meta: dict = Depends(_meta_form),
    batch: str = Form(""),
):
    project = get_project_or_404(db, project_slug)
    try:
        path = importer.validate_stored_path(stored_path)
        total_pages = rm().pdf_extract.page_count(path)
        settings_dict = _pdf_settings(total_pages, pdf_form)
        inspection = importer.inspect_pdf(path, settings_dict)
    except ValueError as exc:
        return redirect(f"/projects/{project.slug}/import", err=str(exc))

    return _mapping_page(request, project, inspection, original_filename,
                         {**meta, "pdf_settings": json.dumps(settings_dict)}, batch,
                         _saved_mapping(db, project, meta, inspection))


@router.post("/projects/{project_slug}/import/preview")
def import_preview(
    project_slug: str,
    request: Request,
    db: Session = Depends(get_db),
    stored_path: str = Form(...),
    sheet_name: str = Form(""),
    header_row: int = Form(1),
    id_template: str = Form(""),
    pdf_settings: str = Form(""),
    src_cols: list[str] = Form([]),
    target_cols: list[str] = Form([]),
):
    """The mapping page's live preview: the first requirements as the import
    would read them with the settings on the page. Writes nothing."""
    get_project_or_404(db, project_slug)
    result, error = {}, None
    try:
        result = importer.preview(
            importer.validate_stored_path(stored_path),
            sheet_name=sheet_name or None,
            header_row=header_row,
            column_mappings={src: (target or "skip") for src, target in zip(src_cols, target_cols)} or None,
            id_template=id_template.strip() or None,
            pdf_settings=pdf_settings or None,
        )
    except InteractiveInputRequired:
        error = ("Some columns have no target on this page — after changing the sheet or the header row, "
                 "Re-analyze to map them.")
    except Exception as exc:  # what the import itself would stop with
        error = str(exc)
    return templates.TemplateResponse(
        request=request, name="_import_preview.html", context={**result, "error": error}
    )


class _RoomyRequest(Request):
    def form(self, *, max_files=1000, max_fields=100_000, max_part_size=1024 * 1024):
        return super().form(max_files=max_files, max_fields=max_fields, max_part_size=max_part_size)


class _ReviewRoute(APIRoute):
    """The review page posts a field per conflict and per change. Starlette
    stops a form at 1000 fields, fewer than a revision of a large document has."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def route(request: Request):
            return await handler(_RoomyRequest(request.scope, request.receive))

        return route


async def _posted(request: Request):
    """The form as FastAPI parsed it: the review's decisions are posted under
    names that depend on the plan (Item.decision_name)."""
    return await request.form()


STALE_REVIEW = "The document changed since the review — decide the highlighted items."


def import_run(
    project_slug: str,
    request: Request,
    db: Session = Depends(get_db),
    stored_path: str = Form(...),
    original_filename: str = Form(""),
    sheet_name: str = Form(""),
    header_row: int = Form(1),
    doc_mode: str = Form("new"),
    label: str = Form(""),
    title: str = Form(""),
    doc_code: str = Form(""),
    revision: str = Form(""),
    hierarchy_level: int | None = Form(None),
    source_kind: str = Form("third_party"),
    id_template: str = Form(""),
    src_cols: list[str] = Form([]),
    target_cols: list[str] = Form([]),
    orig_id_source: str = Form(""),
    orig_id_template: str = Form(""),
    id_change_ack: str = Form(""),
    pdf_settings: str = Form(""),
    reviewed: str = Form(""),
    offered: list[str] = Form([]),  # every plain change the review page listed
    take: list[str] = Form([]),  # those still ticked
    batch: str = Form(""),  # JSON {"queue", "done"} while a bulk import runs (_run_batch)
    form=Depends(_posted),
):
    """Phase 1 plans the import and, for an update, shows the review page;
    nothing is written. Phase 2 (``reviewed``) plans again and applies it with
    the posted decisions, or shows the review again if one is missing."""
    project = get_project_or_404(db, project_slug)

    def fail(err):
        return _bail(request, db, project, batch, label or original_filename, err)

    try:
        path = importer.validate_stored_path(stored_path)
    except ValueError as exc:
        return fail(str(exc))

    # Resolve target document
    new = doc_mode == "new"
    if new:
        label = label.strip() or Path(original_filename or path.name).stem
        if db.query(Document).filter_by(project_id=project.id, label=label).first():
            return fail(f"Document '{label}' already exists — pick it under 'update existing' instead")
        # added to the session only when the import is applied
        document = Document(
            project_id=project.id,
            label=label,
            title=title.strip(),
            doc_code=doc_code.strip(),
            revision=revision.strip(),
            hierarchy_level=hierarchy_level,
            source_kind=source_kind,
        )
    else:
        document = project_row(db, Document, doc_mode, project)
        if document is None:
            return fail("Unknown document selected")

    column_mappings = {
        src: (target or "skip") for src, target in zip(src_cols, target_cols)
    }

    # A re-map that moves the identifier does not correct the document, it
    # replaces it: req_key is the sync key, so every existing requirement stops
    # matching, is marked deleted, and its links and annotations are orphaned.
    # The form states the count and asks for an acknowledgement; enforcing it
    # here rather than in a dialog means a stale or scripted post can't skip it.
    identity_changed = False
    if orig_id_source or orig_id_template:
        new_id_source = next(
            (src for src, tgt in zip(src_cols, target_cols) if tgt == "RequirementID"), ""
        )
        identity_changed = (
            new_id_source != orig_id_source or id_template.strip() != orig_id_template
        )
        if identity_changed and id_change_ack != "1":
            return redirect(
                f"/projects/{project.slug}/documents/{document.id}/remap",
                err="This changes the RequirementID mapping, which replaces the document's "
                "requirements — tick the acknowledgement to confirm.",
            )

    try:
        plan = importer.plan_import(
            db,
            project,
            document,
            path,
            sheet_name=sheet_name or None,
            header_row=header_row,
            column_mappings=column_mappings or None,
            id_template=id_template.strip() or None,
            original_filename=original_filename,
            pdf_settings=pdf_settings or None,
            replacing_ids=identity_changed,
        )
        decisions = {(c.req_key, c.field): form.get(c.decision_name) for c in plan.conflicts}
        unticked = set(offered) - set(take)
        undecided = plan.undecided(decisions) if reviewed == "1" else []
        # a change the page did not list (it came up since) is not applied unseen
        unseen = {c.token for c in plan.changes} - set(offered) if reviewed == "1" else set()
        # A new document is created at once unless an ID it holds belongs to
        # another document; an update is reviewed unless it changes nothing.
        first_look = reviewed != "1" and (plan.conflicts if new else plan.conflicts or plan.changes)
        if undecided or unseen or first_look:
            resend = [
                ("stored_path", stored_path), ("original_filename", original_filename),
                ("sheet_name", sheet_name), ("header_row", header_row), ("doc_mode", doc_mode), ("label", label), ("title", title),
                ("doc_code", doc_code), ("revision", revision),
                ("hierarchy_level", "" if hierarchy_level is None else hierarchy_level),
                ("source_kind", source_kind), ("id_template", id_template),
                ("orig_id_source", orig_id_source), ("orig_id_template", orig_id_template),
                ("id_change_ack", id_change_ack), ("pdf_settings", pdf_settings), ("batch", batch),
                *[("src_cols", src) for src in src_cols], *[("target_cols", tgt) for tgt in target_cols],
            ]
            return templates.TemplateResponse(
                request=request,
                name="import_review.html",
                context={
                    "project": project, "document": document, "plan": plan, "resend": resend,
                    "original_filename": original_filename or path.name,
                    "message": STALE_REVIEW if undecided or unseen else "",
                    "chosen": decisions, "unticked": unticked, "unseen": unseen,
                    # a re-map started on the document's Settings page
                    "cancel": f"/projects/{project.slug}/documents/{document.id}/settings"
                    if orig_id_source or orig_id_template else f"/projects/{project.slug}/import",
                    "undecided": {c.decision_name for c in undecided},
                    "batch": batch,
                },
            )
        if not new and revision.strip():
            document.revision = revision.strip()
        summary = importer.apply_plan(db, project, plan, decisions, unticked)
    except InteractiveInputRequired:
        db.rollback()  # never the library's terminal prompt: it means nothing here
        return fail(
            "The import needs a choice the mapping screen did not provide — check the sheet "
            "and the column mapping. Nothing was changed."
        )
    except Exception as exc:  # surface RM parsing errors to the user
        db.rollback()
        return fail(f"Import failed: {exc}")

    if batch:
        state = json.loads(batch)
        state["done"].append({"label": document.label, "id": document.id, "summary": asdict(summary)})
        return _run_batch(request, db, project, state)
    return templates.TemplateResponse(
        request=request,
        name="import_summary.html",
        context={"project": project, "document": document, "summary": summary},
    )


router.add_api_route(
    "/projects/{project_slug}/import/run", import_run, methods=["POST"], route_class_override=_ReviewRoute
)


# ---- Bulk import: choose the files once, confirm one list, then each file runs
# in turn. A file stops the queue only where it needs the user (a PDF's setup,
# a column without a target, a review); the queue rides along those pages in a
# hidden "batch" field and resumes when the file is applied or skipped.

_REVISION = re.compile(
    r"[ _-](?:i(\d+)r(\d+)|(?:i|iss\.?\s?|issue\s?|rev\.?\s?|v)(\d+(?:\.\d+)*[a-z]?))(?=[ _.-]|$)", re.I
)
_DOC_CODE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+){2,}")


def guess_target(filename: str, documents: list) -> dict:
    """The list row for a file: an issue tag in the name ("_i4.2", "_I2R2" for
    2.2, "Iss 8.0", "v1.1") is its revision, a leading document code ("DEMO-INST-RS-001")
    its label. A document with that code or label is updated, else one is made."""
    stem = filename.removesuffix(".csv_SEMICOLON") if filename.endswith(".csv_SEMICOLON") else Path(filename).stem
    found = _REVISION.search(stem)
    revision = "" if not found else f"{found[1]}.{found[2]}" if found[1] else found[3]
    code = (_DOC_CODE.match(stem) or [""])[0]
    label = code or (stem[: found.start()] + stem[found.end():] if found else stem).strip(" _-")
    existing = next((d for d in documents if (code and d.doc_code == code) or d.label == label), None)
    if existing:
        return {"doc_mode": str(existing.id), "label": existing.label, "doc_code": existing.doc_code,
                "hierarchy_level": "" if existing.hierarchy_level is None else str(existing.hierarchy_level),
                "revision": revision, "source_kind": existing.source_kind, "id_template": existing.id_template}
    return {"doc_mode": "new", "label": label, "doc_code": code, "hierarchy_level": "",
            "revision": revision, "source_kind": "third_party", "id_template": ""}


@router.post("/projects/{project_slug}/import/batch")
async def import_batch(
    project_slug: str, request: Request, db: Session = Depends(get_db), files: list[UploadFile] = File([])
):
    project = get_project_or_404(db, project_slug)
    documents = ordered_documents(project)
    rows = []
    for upload in files:
        content = await upload.read()
        if not upload.filename or not content:
            continue
        name = Path(upload.filename).name
        path = importer.save_upload(project, name, content)
        rows.append({"stored_path": str(path), "original_filename": name, **guess_target(name, documents)})
    if not rows:
        return redirect(f"/projects/{project.slug}/import", err="Please choose one or more files")
    return templates.TemplateResponse(
        request=request, name="import_batch.html",
        context={"project": project, "documents": documents, "rows": rows},
    )


@router.post("/projects/{project_slug}/import/batch/run")
def import_batch_run(
    project_slug: str,
    request: Request,
    db: Session = Depends(get_db),
    stored_path: list[str] = Form([]),
    original_filename: list[str] = Form([]),
    doc_mode: list[str] = Form([]),
    label: list[str] = Form([]),
    hierarchy_level: list[str] = Form([]),
    revision: list[str] = Form([]),
):
    project = get_project_or_404(db, project_slug)
    queue = []
    for path, name, mode, lab, level, rev in zip(
        stored_path, original_filename, doc_mode, label, hierarchy_level, revision
    ):
        if mode == "skip":
            continue
        existing = project_row(db, Document, mode, project) if mode != "new" else None
        queue.append({
            "stored_path": path, "original_filename": name, "doc_mode": mode,
            "label": existing.label if existing else lab.strip(),
            "revision": rev.strip(),
            "hierarchy_level": level.strip() if existing is None  # an update keeps its document's level
            else "" if existing.hierarchy_level is None else str(existing.hierarchy_level),
            "doc_code": existing.doc_code if existing else (_DOC_CODE.match(name) or [""])[0],
            "source_kind": existing.source_kind if existing else "third_party",
            "id_template": existing.id_template if existing else "",
        })
    # the top of the hierarchy first, files without a level last; an issue after the one before it
    queue.sort(key=lambda i: (int(i["hierarchy_level"]) if i["hierarchy_level"].isdigit() else 99,
                              i["original_filename"]))
    return _run_batch(request, db, project, {"queue": queue, "done": []})


def _batch_skip(project_slug: str, request: Request, db: Session = Depends(get_db),
                batch: str = Form(...), label: str = Form(""), original_filename: str = Form("")):
    project = get_project_or_404(db, project_slug)
    return _bail(request, db, project, batch, label or original_filename, "skipped, not imported")


router.add_api_route(
    "/projects/{project_slug}/import/batch/skip", _batch_skip, methods=["POST"], route_class_override=_ReviewRoute
)


def _bail(request, db, project, batch, label, err):
    """A file that cannot be imported: alone, back to the import page with the
    message; in a bulk import, noted for the summary and the next file runs."""
    if not batch:
        return redirect(f"/projects/{project.slug}/import", err=err)
    state = json.loads(batch)
    state["done"].append({"label": label, "error": err})
    return _run_batch(request, db, project, state)


def _run_batch(request, db, project, state: dict):
    # one request imports several files: what the last one wrote (a new
    # document in project.documents) must be read again, not from the session
    db.expire_all()
    if not state["queue"]:
        return templates.TemplateResponse(
            request=request, name="import_batch_done.html", context={"project": project, "done": state["done"]}
        )
    item = state["queue"].pop(0)
    batch = json.dumps(state)
    if item["doc_mode"] == "new":  # an earlier file of the list made it: this one is its next issue
        made = db.query(Document).filter_by(project_id=project.id, label=item["label"]).first()
        if made:
            item = {**item, "doc_mode": str(made.id), "id_template": made.id_template}
    meta = {"doc_mode": item["doc_mode"], "label": item["label"], "title": "", "doc_code": item["doc_code"],
            "revision": item["revision"], "hierarchy_level": item["hierarchy_level"],
            "source_kind": item["source_kind"], "id_template": item["id_template"]}
    name = item["original_filename"]
    try:
        path = importer.validate_stored_path(item["stored_path"])
        if importer.detect_kind(path) == "pdf":
            return _pdf_setup_page(request, project, path, name, meta, batch)
        inspection = importer.inspect_file(path, *_layout(db, project, meta))
    except ValueError as exc:
        return _bail(request, db, project, batch, item["label"] or name, str(exc))

    saved = _saved_mapping(db, project, meta, inspection)
    chosen = {c: saved[c] for c in inspection.unmapped if saved.get(c)}
    has_id = "RequirementID" in [*inspection.auto_mapping.values(), *chosen.values()] or meta["id_template"]
    if len(chosen) < len(inspection.unmapped) or not has_id:
        return _mapping_page(request, project, inspection, name, meta, batch, saved)
    return import_run(
        project.slug, request, db, stored_path=str(path), original_filename=name,
        sheet_name=inspection.sheet_name or "", header_row=inspection.header_row,
        doc_mode=meta["doc_mode"], label=meta["label"], title="",
        doc_code=meta["doc_code"], revision=meta["revision"],
        hierarchy_level=int(meta["hierarchy_level"]) if meta["hierarchy_level"].isdigit() else None,
        source_kind=meta["source_kind"], id_template=meta["id_template"],
        src_cols=list(chosen), target_cols=list(chosen.values()), orig_id_source="", orig_id_template="",
        id_change_ack="", pdf_settings="", reviewed="", offered=[], take=[], batch=batch, form={},
    )


@router.get("/projects/{project_slug}/documents/{document_id}/settings")
def document_settings_form(
    project_slug: str, document_id: int, request: Request, db: Session = Depends(get_db)
):
    project = get_project_or_404(db, project_slug)
    document = project_row(db, Document, document_id, project)
    if document is None:
        return redirect(f"/projects/{project.slug}", err="Unknown document")
    refill_column = None  # no reference fill: nothing stored, or a PDF
    if document.stored_path and Path(document.stored_path).suffix.lower() != ".pdf":
        refill_column = importer.recipe_column(document, "ParentID")
    return templates.TemplateResponse(
        request=request,
        name="document_settings.html",
        context={
            "project": project,
            "document": document,
            "others": [d for d in ordered_documents(project) if d.id != document.id],
            "refill_column": refill_column,
        },
    )


@router.get("/projects/{project_slug}/documents/{document_id}/refreshed-source")
def document_refreshed_source(
    project_slug: str, document_id: int, column: str = "", db: Session = Depends(get_db)
):
    """The file this document was imported from, in its own format, with
    ``column`` refreshed from the trace (the core's reference fill), as a
    download. The stored file is not changed."""
    project = get_project_or_404(db, project_slug)
    document = project_row(db, Document, document_id, project)
    if document is None:
        return redirect(f"/projects/{project.slug}", err="Unknown document")
    try:
        path = importer.validate_stored_path(document.stored_path)
        content = rm().refill_source(
            path,
            column,
            tracing.reference_cells(db, document),
            sheet=document.sheet_name or None,
            id_template=document.id_template or None,
            header_row=document.header_row or 1,
            # without a template, the IDs come from the column the import took them from
            id_column=None if document.id_template else importer.recipe_column(document, "RequirementID") or None,
        )
    except (ValueError, OSError) as exc:
        # the core names the stored, timestamped copy; the user knows the upload
        message, stored = str(exc), Path(document.stored_path).name
        if stored and document.original_filename:
            message = message.replace(stored, document.original_filename)
        return redirect(
            f"/projects/{project.slug}/documents/{document.id}/settings",
            err=f"Cannot write the source back: {message}",
        )
    name = Path(document.original_filename or path.name)
    filename = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{name.stem}_refreshed{name.suffix}")
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/projects/{project_slug}/documents/{document_id}/remap")
def document_remap_form(
    project_slug: str,
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
    sheet_name: str = "",
    header_row: int | None = Query(None, ge=1),
):
    """Re-open the column mapping for an already-imported document.

    Re-inspects the file the document was imported from, prefilled with the
    recipe that produced its current rows, so a mapping mistake can be corrected
    against the source rather than patched by hand row by row.
    """
    project = get_project_or_404(db, project_slug)
    document = project_row(db, Document, document_id, project)
    if document is None:
        return redirect(f"/projects/{project.slug}", err="Unknown document")
    if not document.stored_path:
        return redirect(
            f"/projects/{project.slug}/documents/{document.id}/settings",
            err=f"'{document.label}' was not created by importing a file — nothing to re-map",
        )
    try:
        path = importer.validate_stored_path(document.stored_path)
        if importer.detect_kind(path) == "pdf":
            # inspect_file has no PDF support (see pdf_setup.html for the real
            # PDF flow), and re-running the generic remap form against it would
            # silently re-extract with default settings — none of this
            # document's saved page range/crop/scheme — and mark every real
            # requirement removed. Not supported yet; refuse rather than corrupt.
            return redirect(
                f"/projects/{project.slug}/documents/{document.id}/settings",
                err=f"'{document.label}' was imported from a PDF — re-mapping it here "
                "isn't supported yet. Re-import as a new document to change its settings.",
            )
        inspection = importer.inspect_file(
            path, sheet_name=sheet_name or document.sheet_name or None,
            header_row=header_row or document.header_row or 1,
        )
    except ValueError as exc:
        return redirect(
            f"/projects/{project.slug}/documents/{document.id}/settings",
            err=f"Cannot re-read the source file: {exc}",
        )

    return templates.TemplateResponse(
        request=request,
        name="import_mapping.html",
        context={
            "project": project,
            "inspection": inspection,
            "original_filename": document.original_filename or path.name,
            "remap_document": document,
            "saved_mapping": document.mapping_dict(),
            "req_count": db.query(Requirement)
            .filter_by(document_id=document.id, status="active")
            .count(),
            "meta": {
                "doc_mode": str(document.id),
                "label": document.label,
                "title": document.title,
                "doc_code": document.doc_code,
                "revision": document.revision,
                "hierarchy_level": "" if document.hierarchy_level is None else document.hierarchy_level,
                "source_kind": document.source_kind,
                "id_template": document.id_template,
            },
        },
    )


@router.post("/projects/{project_slug}/documents/{document_id}/settings")
def document_settings_save(
    project_slug: str,
    document_id: int,
    db: Session = Depends(get_db),
    label: str = Form(...),
    title: str = Form(""),
    doc_code: str = Form(""),
    revision: str = Form(""),
    hierarchy_level: int | None = Form(None),
    source_kind: str = Form("third_party"),
    superseded_by: str = Form(""),
):
    project = get_project_or_404(db, project_slug)
    document = project_row(db, Document, document_id, project)
    if document is None:
        return redirect(f"/projects/{project.slug}", err="Unknown document")
    label = label.strip()
    if not label:
        return redirect(
            f"/projects/{project.slug}/documents/{document.id}/settings",
            err="Label must not be empty",
        )
    clash = (
        db.query(Document)
        .filter(Document.project_id == project.id, Document.label == label, Document.id != document.id)
        .first()
    )
    if clash:
        return redirect(
            f"/projects/{project.slug}/documents/{document.id}/settings",
            err=f"Another document is already labelled '{label}'",
        )
    successor = project_row(db, Document, superseded_by, project) if superseded_by.strip() else None
    if superseded_by.strip() and successor is None:
        return redirect(f"/projects/{project.slug}/documents/{document.id}/settings", err="Unknown successor document")
    document.label = label
    document.title = title.strip()
    document.doc_code = doc_code.strip()
    document.revision = revision.strip()
    relevelled = hierarchy_level != document.hierarchy_level
    document.hierarchy_level = hierarchy_level
    document.source_kind = source_kind
    try:
        withdrawn = supersession.set_superseded(db, document, successor)
    except ValueError as exc:
        db.rollback()
        return redirect(f"/projects/{project.slug}/documents/{document.id}/settings", err=str(exc))
    if relevelled:  # which references reach a deeper level is judged by the levels
        db.flush()
        importer.rebuild_links(db, project)
    db.commit()
    message = f"Settings of '{label}' saved"
    if withdrawn:
        message += (
            f" — superseded by '{successor.label}', {withdrawn} requirement(s) withdrawn"
            if successor else f" — no longer superseded, {withdrawn} requirement(s) restored"
        )
    return redirect(f"/projects/{project.slug}", msg=message)


@router.post("/projects/{project_slug}/documents/{document_id}/delete")
def delete_document(project_slug: str, document_id: int, db: Session = Depends(get_db)):
    project = get_project_or_404(db, project_slug)
    document = project_row(db, Document, document_id, project)
    if document is None:
        return redirect(f"/projects/{project.slug}", err="Unknown document")
    label = document.label
    # What this document superseded has no successor any more.
    for other in db.query(Document).filter_by(superseded_by_id=document.id):
        supersession.set_superseded(db, other, None)
    db.delete(document)
    db.flush()
    importer.rebuild_links(db, project)
    db.commit()
    return redirect(f"/projects/{project.slug}", msg=f"Document '{label}' deleted")
