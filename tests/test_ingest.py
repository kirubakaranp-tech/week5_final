from pathlib import Path

from docx import Document

from ingestion import vector_store
from ingestion.ingest import find_documents, ingest_all
from tests.helpers import needs_ocr

REQUIRED = ["source", "page_or_section", "created", "last_synced_at", "allowed_roles"]


def change_handbook(config):
    path = Path(config["data_folder"]) / "employee_handbook.docx"
    document = Document(path)
    document.add_paragraph("Update December 2026: the meal card is now Rs 2,500 a month.")
    document.save(path)


def statuses(result):
    return {file["file"]: file["status"] for file in result["files"]}


def file_entry(result, name):
    return next(file for file in result["files"] if file["file"] == name)


def stored_metadata():
    return vector_store.get_collection().get(include=["metadatas"])["metadatas"]


@needs_ocr
def test_run_1_2_3(project):
    first = ingest_all(project)
    assert first["summary"] == "indexed 5 files, 152 chunks"
    assert first["chunks_in_store"] == 152

    second = ingest_all(project)
    assert second["summary"] == "5 unchanged -> skipped"
    assert set(statuses(second).values()) == {"unchanged"}

    change_handbook(project)
    third = ingest_all(project)
    assert third["summary"].startswith("re-indexed 1 file (")
    assert third["summary"].endswith("; 4 unchanged -> skipped")
    assert statuses(third) == {"employee_handbook.docx": "changed", "it_security_policy.pdf": "unchanged",
                               "leave_data.xlsx": "unchanged", "leave_policy.pdf": "unchanged",
                               "salary_revision_2026.pdf": "unchanged"}
    assert file_entry(third, "employee_handbook.docx")["reason"] == "content changed"
    assert third["chunks_in_store"] == 152


@needs_ocr
def test_every_chunk_has_the_metadata(project):
    result = ingest_all(project)
    metadatas = stored_metadata()
    assert len(metadatas) == 152
    for metadata in metadatas:
        assert all(metadata.get(key) for key in REQUIRED)
        assert metadata["last_synced_at"] == result["synced_at"]
    roles = {metadata["source"]: metadata["allowed_roles"] for metadata in metadatas}
    assert roles["leave_data.xlsx"] == ["manager", "hr"]
    assert roles["leave_policy.pdf"] == ["employee", "manager", "hr"]
    assert roles["salary_revision_2026.pdf"] == ["hr"]
    ocr = {(metadata["source"], metadata["page_or_section"]) for metadata in metadatas if metadata["method"] == "ocr"}
    assert ocr == {("it_security_policy.pdf", "page 3")}
    assert file_entry(result, "it_security_policy.pdf")["ocr_pages"] == ["page 3"]


@needs_ocr
def test_skipped_files_still_get_a_new_last_synced_at(project):
    ingest_all(project)
    later = ingest_all(project)
    assert {metadata["last_synced_at"] for metadata in stored_metadata()} == {later["synced_at"]}


@needs_ocr
def test_saving_a_file_without_changing_it_is_skipped(project):
    ingest_all(project)
    path = Path(project["data_folder"]) / "leave_policy.pdf"
    path.write_bytes(path.read_bytes())
    assert ingest_all(project)["summary"] == "5 unchanged -> skipped"


@needs_ocr
def test_changing_the_roles_of_one_file_reindexes_only_that_file(project):
    ingest_all(project)
    project["file_roles"]["leave_policy.pdf"] = ["hr"]
    result = ingest_all(project)
    assert statuses(result)["leave_policy.pdf"] == "changed"
    assert file_entry(result, "leave_policy.pdf")["reason"] == "allowed roles changed"
    assert result["summary"] == "re-indexed 1 file (6 chunks); 4 unchanged -> skipped"
    roles = {metadata["source"]: metadata["allowed_roles"] for metadata in stored_metadata()}
    assert roles["leave_policy.pdf"] == ["hr"]


@needs_ocr
def test_a_deleted_file_is_removed_from_the_index(project):
    ingest_all(project)
    (Path(project["data_folder"]) / "leave_policy.pdf").unlink()
    result = ingest_all(project)
    assert statuses(result)["leave_policy.pdf"] == "removed"
    assert result["summary"] == "4 unchanged -> skipped; removed 1 file"
    assert vector_store.count_chunks("leave_policy.pdf") == 0
    assert result["chunks_in_store"] == 146


@needs_ocr
def test_a_missing_vector_store_is_built_again(project, tmp_path, monkeypatch):
    ingest_all(project)
    monkeypatch.setattr(vector_store, "CHROMA_FOLDER", tmp_path / "fresh_chroma_db")
    result = ingest_all(project)
    assert {file["reason"] for file in result["files"]} == {"missing from the vector store"}
    assert result["chunks_in_store"] == 152


@needs_ocr
def test_new_chunk_settings_reindex_every_file(project):
    ingest_all(project)
    project["chunk_size"] = 300
    result = ingest_all(project)
    assert {file["reason"] for file in result["files"]} == {"chunk settings changed"}
    assert result["changed"] == 5


def test_office_lock_files_and_other_types_are_ignored(tmp_path):
    for name in ["policy.pdf", "~$handbook.docx", ".hidden.xlsx", "notes.txt", "data.xlsx"]:
        (tmp_path / name).write_bytes(b"x")
    assert [path.name for path in find_documents(tmp_path)] == ["data.xlsx", "policy.pdf"]


def test_an_empty_folder_gives_a_clear_summary(project, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    project["data_folder"] = str(empty)
    assert ingest_all(project)["summary"] == "no documents found"
