import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


HERE = Path(__file__).resolve().parents[1] / "local" / "non_table_experiment"
DEFAULT_TEMPLATE = HERE / "language_gold_template.csv"
DEFAULT_CORPUS_PAGES = HERE.parents[3] / "core" / "pages.jsonl"
LANGUAGES = ("ar", "fr", "en")
ABSTAIN = "ABSTAIN"


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def normalize_language(value):
    language = str(value or "").strip().casefold().replace("_", "-")
    aliases = {
        "ara": "ar", "arabic": "ar",
        "fra": "fr", "fre": "fr", "french": "fr",
        "eng": "en", "english": "en",
    }
    if language.startswith("ar-"):
        return "ar"
    if language.startswith("fr-"):
        return "fr"
    if language.startswith("en-"):
        return "en"
    return aliases.get(language, language)


def load_texts(rows, corpus_path):
    wanted = {row["page_id"] for row in rows}
    texts = {}
    with corpus_path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            page = json.loads(line)
            page_id = "{}:{}".format(
                page.get("asset_sha256"), int(page.get("physical_page") or 0)
            )
            if page_id in wanted:
                texts[page_id] = (
                    page.get("source_text") or page.get("normalized_text") or ""
                )
                wanted.remove(page_id)
                if not wanted:
                    break
    if wanted:
        raise KeyError("Missing selected page text: {}".format(sorted(wanted)))
    return texts


def language_from_lingua(text):
    from lingua import Language, LanguageDetectorBuilder

    detector = LanguageDetectorBuilder.from_languages(
        Language.ARABIC, Language.FRENCH, Language.ENGLISH
    ).build()
    detected = detector.detect_language_of(text)
    if detected is None:
        return ABSTAIN
    return normalize_language(detected.iso_code_639_1.name)


def language_from_fasttext(text, model):
    labels, _ = model.predict(re.sub(r"\s+", " ", text), k=1)
    if not labels:
        return ABSTAIN
    return normalize_language(labels[0].removeprefix("__label__"))


def script_prediction(row):
    script = str(row.get("dominant_script") or "").casefold()
    if script == "arabic":
        return "ar"
    return ABSTAIN


def majority(values):
    values = [value for value in values if value != ABSTAIN]
    if not values:
        return ABSTAIN
    counts = Counter(values)
    highest = max(counts.values())
    winners = sorted(language for language, count in counts.items() if count == highest)
    return winners[0] if len(winners) == 1 else ABSTAIN


def confusion_matrix(rows, truth_by_id, prediction_by_id):
    labels = list(LANGUAGES) + [ABSTAIN]
    counts = {truth: {predicted: 0 for predicted in labels} for truth in LANGUAGES}
    for row in rows:
        page_id = row["page_id"]
        truth = truth_by_id[page_id]
        prediction = prediction_by_id.get(page_id, ABSTAIN)
        if truth in counts:
            counts[truth][prediction if prediction in labels else ABSTAIN] += 1
    return counts


def scores(rows, truth_by_id, prediction_by_id):
    labelled = len(rows)
    predicted = sum(
        prediction_by_id.get(row["page_id"], ABSTAIN) != ABSTAIN for row in rows
    )
    correct = sum(
        prediction_by_id.get(row["page_id"], ABSTAIN) == truth_by_id[row["page_id"]]
        for row in rows
    )
    return {
        "labelled_pages": labelled,
        "predicted_pages": predicted,
        "correct_pages": correct,
        "coverage": predicted / labelled if labelled else None,
        "accuracy_all_labelled": correct / labelled if labelled else None,
        "accuracy_when_predicted": correct / predicted if predicted else None,
        "confusion_matrix": confusion_matrix(rows, truth_by_id, prediction_by_id),
    }


def document_vote(rows, truth_by_id, prediction_by_id):
    documents = defaultdict(list)
    for row in rows:
        documents[row["asset_sha256"]].append(row["page_id"])
    document_rows = []
    for asset_sha256, page_ids in sorted(documents.items()):
        gold = majority([truth_by_id[page_id] for page_id in page_ids])
        predicted = majority([
            prediction_by_id.get(page_id, ABSTAIN) for page_id in page_ids
        ])
        if gold == ABSTAIN:
            continue
        document_rows.append({
            "asset_sha256": asset_sha256,
            "sampled_pages": len(page_ids),
            "true_document_language": gold,
            "predicted_document_language": predicted,
        })
    doc_truth = {row["asset_sha256"]: row["true_document_language"] for row in document_rows}
    doc_predictions = {
        row["asset_sha256"]: row["predicted_document_language"] for row in document_rows
    }
    metric_rows = [
        {"page_id": row["asset_sha256"], "asset_sha256": row["asset_sha256"]}
        for row in document_rows
    ]
    return document_rows, scores(metric_rows, doc_truth, doc_predictions)


def evaluate(template_path, corpus_path, engine, min_letters, model_path, output_dir):
    with template_path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        row["true_language"] = normalize_language(row.get("true_language"))
    labelled_rows = [
        row for row in rows if row["true_language"] in LANGUAGES
    ]
    if not labelled_rows:
        raise ValueError(
            "No valid ar/fr/en labels found. Fill true_language in the template first."
        )
    labelled_ids = {row["page_id"] for row in labelled_rows}
    truth_by_id = {row["page_id"]: row["true_language"] for row in labelled_rows}
    texts = load_texts(labelled_rows, corpus_path)

    eligible = {
        row["page_id"]: (
            int(row.get("letter_count") or 0) >= min_letters
            and str(row.get("numeric_or_table_skip", "")).casefold() not in {
                "true", "1", "yes"
            }
        )
        for row in labelled_rows
    }
    model = None
    if engine == "fasttext":
        if not model_path:
            raise ValueError("fastText needs --model-path pointing to an existing local model.")
        model_file = Path(model_path)
        if not model_file.is_file():
            raise FileNotFoundError("fastText model file not found: {}".format(model_file))
        import fasttext
        model = fasttext.load_model(str(model_file))

    predictions = {
        "script_only": {
            row["page_id"]: script_prediction(row) for row in labelled_rows
        },
        "length_gated_detector": {},
    }
    for row in labelled_rows:
        page_id = row["page_id"]
        if not eligible[page_id]:
            predictions["length_gated_detector"][page_id] = ABSTAIN
            continue
        text = texts[page_id]
        if engine == "lingua":
            prediction = language_from_lingua(text)
        else:
            prediction = language_from_fasttext(text, model)
        predictions["length_gated_detector"][page_id] = (
            prediction if prediction in LANGUAGES else ABSTAIN
        )

    document_predictions = {}
    for method, method_predictions in predictions.items():
        _, doc_scores = document_vote(labelled_rows, truth_by_id, method_predictions)
        document_predictions["document_majority_" + method] = doc_scores

    metric_output = {
        "labelled_pages": len(labelled_rows),
        "unlabelled_pages_excluded": len(rows) - len(labelled_rows),
        "detector_engine": engine,
        "minimum_letter_count": min_letters,
        "table_and_numeric_pages_skipped_for_detector": sum(
            not eligible[row["page_id"]] for row in labelled_rows
        ),
        "page_level": {
            method: scores(labelled_rows, truth_by_id, method_predictions)
            for method, method_predictions in predictions.items()
        },
        "document_level": document_predictions,
        "document_majority_tie_policy": "abstain",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "language_evaluation_metrics.json").write_text(
        json.dumps(metric_output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    detailed_rows = []
    for row in rows:
        page_id = row["page_id"]
        detailed_rows.append({
            "page_id": page_id,
            "asset_sha256": row["asset_sha256"],
            "true_language": row["true_language"],
            "script_only_prediction": predictions["script_only"].get(page_id, ""),
            "length_gated_detector_prediction": predictions[
                "length_gated_detector"
            ].get(page_id, ""),
            "detector_eligible": eligible.get(page_id, False),
        })
    with (output_dir / "language_page_predictions.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=list(detailed_rows[0]))
        writer.writeheader()
        writer.writerows(detailed_rows)
    document_rows = []
    for method, method_predictions in predictions.items():
        doc_rows, _ = document_vote(labelled_rows, truth_by_id, method_predictions)
        for row in doc_rows:
            document_rows.append({
                **row,
                "method": "document_majority_" + method,
            })
    with (output_dir / "language_document_predictions.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=list(document_rows[0]))
        writer.writeheader()
        writer.writerows(document_rows)
    print(json.dumps(metric_output, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate language labels after true_language is manually filled."
    )
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    parser.add_argument("--corpus-pages", type=Path, default=DEFAULT_CORPUS_PAGES)
    parser.add_argument("--engine", choices=("lingua", "fasttext"), required=True)
    parser.add_argument("--min-letters", type=int, default=100)
    parser.add_argument("--model-path", help="Local fastText model path; no downloads.")
    parser.add_argument("--output-dir", type=Path, default=HERE)
    args = parser.parse_args()
    evaluate(
        args.template,
        args.corpus_pages,
        args.engine,
        args.min_letters,
        args.model_path,
        args.output_dir,
    )


if __name__ == "__main__":
    main()
