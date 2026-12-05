"""Checksummed V1-style ZIPs for isolated ENSIA inputs and results."""

from pathlib import Path, PurePosixPath
import shutil
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from ingestion.extraction.config import file_hash

INPUT_CHECKSUMS = "manifests/checksums.sha256"
RESULT_CHECKSUMS = "results_checksums.sha256"
RESULT_FILES = (
    "reviewed_selection.json", "verification_report.json",
    "extract/pages.jsonl", "extract/sections.jsonl", "extract/review_queue.jsonl",
    "extract/documents.json", "extract/attempts.json", "extract/summary.json", "extract/identity.json",
    "chunk/chunks.jsonl", "chunk/chunk_spans.jsonl", "chunk/chunk_summary.json",
)
EMBED_FILES = ("embedding_model.json", "chunk_embeddings.jsonl", "embedding_summary.json")


def write_archive(target, files, checksums):
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, suffix=".zip", delete=False) as temporary:
        partial = Path(temporary.name)
    try:
        with ZipFile(partial, "w", ZIP_DEFLATED) as archive:
            lines = []
            for name, source in sorted(files.items()):
                archive.write(source, name)
                lines.append(f"{file_hash(source)}  {name}\n")
            archive.writestr(checksums, "".join(lines))
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    target.with_suffix(".zip.sha256").write_text(f"{file_hash(target)}  {target.name}\n")


def verify_outer_checksum(archive_path):
    digest = file_hash(archive_path)
    sidecar = archive_path.with_suffix(".zip.sha256")
    if sidecar.read_text().splitlines() != [f"{digest}  {archive_path.name}"]:
        raise ValueError(f"Invalid outer checksum for {archive_path.name}")
    return digest


def unpack_verified(archive_path, destination, checksums, *, reserve_bytes=0):
    destination.mkdir(parents=True, exist_ok=True)
    if destination.resolve() != destination.absolute():
        raise ValueError("Use an isolated archive destination without symlinks")
    with ZipFile(archive_path) as archive:
        names = archive.namelist()
        if (len(names) != len(set(names)) or checksums not in names or any(
            PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts
            or PurePosixPath(name).as_posix() != name or "\\" in name or "\r" in name or "\n" in name
            or (destination / name).resolve() != destination.absolute() / name
            for name in names
        )):
            raise ValueError("Unsafe or duplicate archive member")
        rows = [line.split("  ", 1) for line in archive.read(checksums).decode().splitlines()]
        expected = {name: digest for digest, name in rows}
        if len(rows) != len(expected) or set(expected) != set(names) - {checksums}:
            raise ValueError("Archive checksum list differs from members")
        if shutil.disk_usage(destination).free < reserve_bytes + sum(
            item.file_size for item in archive.infolist()
            if item.filename not in expected or not (destination / item.filename).is_file()
            or file_hash(destination / item.filename) != expected[item.filename]
        ):
            raise ValueError("Insufficient storage for unpacked inputs and run reserve")
        for name, digest in expected.items():
            target = destination / name
            if target.is_file() and file_hash(target) == digest:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
                partial = Path(temporary.name)
                try:
                    with archive.open(name) as source:
                        shutil.copyfileobj(source, temporary)
                    temporary.flush()
                    if file_hash(partial) != digest:
                        raise ValueError(f"Checksum failed for {name}")
                    partial.replace(target)
                finally:
                    partial.unlink(missing_ok=True)
        (destination / checksums).write_bytes(archive.read(checksums))
