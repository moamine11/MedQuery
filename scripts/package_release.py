"""Make a checksummed dual-use JSONL and PostgreSQL COPY package, locally."""

from pathlib import Path
import sys, hashlib, zipfile, json
from scripts.build_release import digest, policy, require


def package(work):
    root = work / "package"
    for layer in ("core", "temporary"):
        with (root / layer / "assets.jsonl").open() as f:
            for item in map(json.loads, f):
                require(
                    policy(item)
                    and item["eligible"] is True
                    and bool(item.get("temporary")) == (layer == "temporary"),
                    "authorization or retention mismatch",
                )
    files = {}
    for layer in ("core", "temporary"):
        for n in ("assets", "pages", "chunks") + (
            ("sheets", "observations") if layer == "core" else ()
        ):
            files[layer + "/" + n + ".jsonl"] = root / layer / (n + ".jsonl")
    for item in (
        "temporary/retention_register.json",
        "temporary/removal.json",
        "model.json",
        "statistics.json",
    ):
        files[item] = root / item
    for pattern in (
        "database/migrations/*.sql",
        "database/v2_migrations/*.sql",
        "database/release.sql",
        "database/check_release.sql",
        "scripts/import_release.sh",
        "tests/release_checks.sql",
        "docs/reports/measurements.json",
    ):
        for f in Path(".").glob(pattern):
            files[f.as_posix()] = f
    for name in (
        "README.md",
        "docs/reports/FINAL_CORPUS_REPORT.pdf",
        "docs/handover/GOVERNANCE.md",
        "docs/handover/FORMAT.md",
    ):
        files[Path(name).name] = Path(name)
    target = work.parent / "medquery_final_corpus.zip"
    draft = target.with_suffix(".partial")
    hashes = {}
    with zipfile.ZipFile(
        draft, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=4
    ) as z:
        for name, path in sorted(files.items()):
            print(name, flush=True)
            hashes[name] = digest(path)
            z.write(path, name)
        z.writestr("SHA256SUMS", "".join(f"{v}  {k}\n" for k, v in hashes.items()))
    with zipfile.ZipFile(draft) as z:
        require(len(z.namelist()) == len(hashes) + 1, "unexpected entry")
        for name, value in hashes.items():
            with z.open(name) as f:
                require(hashlib.file_digest(f, "sha256").hexdigest() == value, name)
    draft.replace(target)
    checksum = digest(target)
    target.with_suffix(".zip.sha256").write_text(checksum + "  " + target.name + "\n")
    print(target, target.stat().st_size, checksum)


if __name__ == "__main__":
    package(Path(sys.argv[1]))
