import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


HERE = Path(__file__).resolve().parents[1] / "local" / "non_table_experiment"
DEFAULT_GOLD = HERE / "diagram_gold_template.csv"
DEFAULT_ALIGNMENT = HERE / "diagram_prediction_alignment_template.csv"
DEFAULT_PREDICTIONS = HERE / "diagram_qwen3vl_unverified.jsonl"


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def normalized(value):
    return re.sub(r"\W+", " ", str(value or "").casefold()).strip()


def f1(tp, fp, fn):
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {
        "true_positive": tp,
        "false_positive": fp,
        "false_negative": fn,
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
    }


def complete_paths(nodes, edges):
    outgoing = defaultdict(list)
    incoming = Counter()
    for source, target in edges:
        outgoing[source].append(target)
        incoming[target] += 1
    roots = [node for node in nodes if incoming[node] == 0]
    sinks = {node for node in nodes if not outgoing[node]}
    paths = []

    def visit(node, path, seen):
        if node in sinks:
            if len(path) > 1:
                paths.append(path)
            return
        for target in outgoing[node]:
            if target not in seen:
                visit(target, path + [target], seen | {target})

    for root in roots:
        visit(root, [root], {root})
    return paths


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate reviewed diagram predictions against manually entered gold."
    )
    parser.add_argument("--gold", type=Path, default=DEFAULT_GOLD)
    parser.add_argument("--alignment", type=Path, default=DEFAULT_ALIGNMENT)
    parser.add_argument("--predictions", type=Path, default=DEFAULT_PREDICTIONS)
    parser.add_argument("--output", type=Path, default=HERE / "diagram_metrics.json")
    args = parser.parse_args()

    gold_rows = read_csv(args.gold)
    alignment_rows = read_csv(args.alignment)
    predictions = {row["page_id"]: row for row in read_jsonl(args.predictions)}
    gold_nodes_by_page = defaultdict(dict)
    gold_edges_by_page = defaultdict(list)
    for row in gold_rows:
        page_id = row["page_id"]
        if row.get("object_type") == "node" and row.get("gold_id") and row.get("label"):
            gold_nodes_by_page[page_id][row["gold_id"]] = normalized(row["label"])
        elif (
            row.get("object_type") == "edge"
            and row.get("source_node_id")
            and row.get("target_node_id")
        ):
            gold_edges_by_page[page_id].append({
                "source": row["source_node_id"],
                "target": row["target_node_id"],
                "relationship": normalized(row.get("relationship")),
                "branch_label": normalized(row.get("branch_label")),
            })

    model_to_gold = defaultdict(dict)
    for row in alignment_rows:
        model_id = str(row.get("model_node_id") or "").strip()
        gold_id = str(row.get("matched_gold_node_id") or "").strip()
        if model_id and gold_id:
            model_to_gold[row["page_id"]][model_id] = gold_id

    page_metrics = {}
    for page_id, gold_nodes in gold_nodes_by_page.items():
        prediction = predictions[page_id]
        mapping = model_to_gold[page_id]
        predicted_nodes = prediction.get("nodes") or []
        predicted_edges = prediction.get("edges") or []
        matched_gold_node_ids = set()
        node_tp = 0
        for node in predicted_nodes:
            gold_id = mapping.get(node.get("id"))
            if gold_id in gold_nodes and normalized(node.get("label")) == gold_nodes[gold_id]:
                node_tp += 1
                matched_gold_node_ids.add(gold_id)
        node_scores = f1(
            node_tp,
            len(predicted_nodes) - node_tp,
            len(gold_nodes) - len(matched_gold_node_ids),
        )

        gold_edges = gold_edges_by_page[page_id]
        predicted_edge_keys = set()
        unmapped_edges = 0
        for edge in predicted_edges:
            source = mapping.get(edge.get("source"))
            target = mapping.get(edge.get("target"))
            if not source or not target:
                unmapped_edges += 1
                continue
            predicted_edge_keys.add((
                source,
                target,
                normalized(edge.get("relationship")),
                normalized(edge.get("branch_label")),
            ))
        gold_edge_keys = {
            (
                edge["source"],
                edge["target"],
                edge["relationship"],
                edge["branch_label"],
            )
            for edge in gold_edges
        }
        edge_tp = len(predicted_edge_keys & gold_edge_keys)
        edge_scores = f1(
            edge_tp,
            len(predicted_edges) - edge_tp,
            len(gold_edge_keys - predicted_edge_keys),
        )

        gold_pairs = {(edge["source"], edge["target"]) for edge in gold_edges}
        predicted_pairs = {
            (mapping[edge["source"]], mapping[edge["target"]])
            for edge in predicted_edges
            if edge.get("source") in mapping and edge.get("target") in mapping
        }
        paths = complete_paths(gold_nodes, gold_pairs)
        paths_without_reversed_decision = sum(
            all(
                (source, target) in predicted_pairs
                and (target, source) not in predicted_pairs
                for source, target in zip(path, path[1:])
            )
            for path in paths
        )
        page_metrics[page_id] = {
            "asset_sha256": prediction["asset_sha256"],
            "physical_page": prediction["physical_page"],
            "status": prediction.get("status", "unverified"),
            "retrieval_eligible": prediction.get("retrieval_eligible", False),
            "gold_nodes": len(gold_nodes),
            "predicted_nodes": len(predicted_nodes),
            "node_f1": node_scores,
            "gold_edges": len(gold_edge_keys),
            "predicted_edges": len(predicted_edges),
            "unmapped_predicted_edges": unmapped_edges,
            "edge_f1": edge_scores,
            "complete_gold_paths": len(paths),
            "paths_without_reversed_decision": paths_without_reversed_decision,
            "complete_path_share_without_reversed_decision": (
                paths_without_reversed_decision / len(paths) if paths else None
            ),
            "uncertain_nodes": sum(bool(node.get("uncertain", True)) for node in predicted_nodes),
            "uncertain_edges": sum(bool(edge.get("uncertain", True)) for edge in predicted_edges),
        }

    output = {
        "all_model_outputs_unverified": True,
        "retrieval_eligible": False,
        "page_metrics": page_metrics,
        "limitations": [
            "Fill the gold node/edge template and manually map model node IDs before running.",
            "Node and edge scores are strict exact-label/edge matches after manual ID alignment.",
            "Complete-path metrics count root-to-leaf paths in the manually supplied gold graph.",
        ],
    }
    args.output.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
