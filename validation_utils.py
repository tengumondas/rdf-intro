import pandas as pd
from pathlib import Path
from rdflib import Graph, RDF
from rdflib.namespace import SH
from IES4.src.owl2Shacl import rdf_validate


def parse_results(results_graph: Graph) -> pd.DataFrame:
    rows = []
    for result in results_graph.subjects(RDF.type, SH.ValidationResult):
        severity  = results_graph.value(result, SH.resultSeverity)
        focus     = results_graph.value(result, SH.focusNode)
        src_shape = results_graph.value(result, SH.sourceShape)
        message   = results_graph.value(result, SH.resultMessage)
        value     = results_graph.value(result, SH.value)
        component = results_graph.value(result, SH.sourceConstraintComponent)

        rows.append({
            "severity":   str(severity).split("#")[-1]                        if severity  else "—",
            "focus_node": str(focus).split("/")[-1]                           if focus     else "—",
            "shape":      str(src_shape).split("#")[-1].split("/")[-1]        if src_shape else "—",
            "message":    str(message)                                         if message   else "—",
            "value":      str(value)                                           if value     else "—",
            "component":  str(component).split("#")[-1]                       if component else "—",
        })

    df = pd.DataFrame(rows, columns=["severity", "focus_node", "shape", "message", "value", "component"])
    return df.sort_values(["severity", "focus_node"]).reset_index(drop=True)


def load_ready(df_results: pd.DataFrame) -> bool:
    return "Violation" not in df_results["severity"].values


def severity_counts(df: pd.DataFrame) -> tuple[int, int]:
    counts = df["severity"].value_counts().to_dict()
    return counts.get("Violation", 0), counts.get("Warning", 0)


def load_shapes_graph(path: Path) -> Graph:
    g = Graph()
    g.parse(str(path), format="turtle")
    return g


def batch_validate(example_files: list[Path], shapes_dict: dict[str, Path], ont_graph: Graph):
    all_results = {}
    summary_rows = []

    shape_graphs = {name: load_shapes_graph(p) for name, p in shapes_dict.items() if p.exists()}

    for ttl_path in example_files:
        if not ttl_path.exists():
            print(f"{ttl_path} not found")
            continue

        for shapes_name, sh_g in shape_graphs.items():
            conforms, res_graph, _ = rdf_validate(str(ttl_path), ont_graph, sh_g)
            df_res = parse_results(res_graph)
            all_results[(ttl_path.stem, shapes_name)] = df_res

            v, w = severity_counts(df_res)
            summary_rows.append({
                "example":    ttl_path.stem,
                "shapes_set": shapes_name,
                "conforms":   conforms,
                "load_ready": load_ready(df_res),
                "violations": v,
                "warnings":   w,
                "total":      v + w,
            })

    return pd.DataFrame(summary_rows), all_results
