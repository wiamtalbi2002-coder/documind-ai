"""Évaluation de l'extraction des champs DocuMind sur le jeu de test.

Pour isoler l'extraction, on donne à l'IA la VRAIE catégorie du document
(une erreur de classification ne pénalise donc pas l'extraction).
Les réponses de Gemini sont mises en cache : si le quota est épuisé,
relancez le script plus tard, il reprendra là où il s'était arrêté.

Usage (depuis la racine du projet) :
    python evaluation\evaluate_extraction.py
"""
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.extractor import SCHEMAS, extract_fields  # noqa: E402
from app.services.llm import PRIMARY_MODEL  # noqa: E402
from app.services.text_extractor import extract_text  # noqa: E402

SAMPLES = ROOT / "data" / "samples"
TRUTH = ROOT / "data" / "ground_truth"
OUT = ROOT / "evaluation" / "results"
OUT.mkdir(parents=True, exist_ok=True)
CACHE_FILE = OUT / "extraction_cache.json"

from app.categories import CATEGORIES  # noqa: E402
AMOUNT_FIELDS = {f.name for c in CATEGORIES for f in c.fields if f.type in ("amount", "int")}
PAUSE_S = 5


# ---------- Normalisation : on compare le sens, pas la mise en forme ----------
def normalize_text(value) -> str:
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))   # accents
    text = text.casefold().replace("’", "'")
    text = re.sub(r"^(m\.|mme|mlle|monsieur|madame)\s+", "", text)      # civilité
    return re.sub(r"\s+", " ", text).strip(" .")


def same_value(field: str, expected, predicted) -> bool:
    if expected in (None, ""):
        return predicted in (None, "")
    if predicted in (None, ""):
        return False
    if field in AMOUNT_FIELDS:
        try:
            return abs(float(expected) - float(predicted)) <= 0.01
        except (TypeError, ValueError):
            return False
    if field in {"ice", "telephone"}:
        return re.sub(r"\D", "", str(expected)) == re.sub(r"\D", "", str(predicted))
    return normalize_text(expected) == normalize_text(predicted)


def load_cache() -> dict:
    return json.loads(CACHE_FILE.read_text(encoding="utf-8")) if CACHE_FILE.exists() else {}


def main():
    truths = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(TRUTH.glob("*.json"))]
    truths = [t for t in truths if t["category"] in SCHEMAS and t.get("fields") and t["kind"] != "difficile"]
    if not truths:
        sys.exit("Aucun document avec des champs de référence trouvé.")

    cache = load_cache()
    model_cache = cache.setdefault(PRIMARY_MODEL, {})
    print(f"Modèle principal : {PRIMARY_MODEL}  ({len(model_cache)} réponse(s) déjà en cache)")
    print(f"{len(truths)} documents à évaluer\n")

    field_rows, doc_rows = [], []
    for i, truth in enumerate(truths, 1):
        name, category = truth["file"], truth["category"]
        print(f"[{i:02d}/{len(truths)}] {name:<28}", end=" ", flush=True)

        extraction = extract_text(str(SAMPLES / name))
        result = model_cache.get(name)
        if result is None:
            result = extract_fields(extraction["text"], category)
            if result["method"] == "llm":          # on ne met en cache que les réussites
                model_cache[name] = result
                CACHE_FILE.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")
            time.sleep(PAUSE_S)

        if result["method"] != "llm":
            print(f"ÉCHEC ({result['error'][:80]})")
            doc_rows.append({"file": name, "category": category, "kind": truth["kind"], "evaluated": False})
            if "RESOURCE_EXHAUSTED" in result["error"]:
                print("\nQuota épuisé : relancez le script plus tard (les réussites sont en cache).")
                break
            continue

        predicted = result["fields"]
        correct = 0
        for field, expected in truth["fields"].items():
            ok = same_value(field, expected, predicted.get(field))
            correct += ok
            field_rows.append({
                "file": name, "category": category, "kind": truth["kind"], "field": field,
                "expected": expected, "predicted": predicted.get(field), "correct": ok,
                "missing": predicted.get(field) in (None, ""),
            })
        n = len(truth["fields"])
        checks = result.get("checks") or []
        doc_rows.append({
            "file": name, "category": category, "kind": truth["kind"], "evaluated": True,
            "fields_correct": correct, "fields_total": n, "all_correct": correct == n,
            "checks_failed": sum(not c["ok"] for c in checks),
            "ocr_confidence": extraction["ocr_confidence"],
            "llm_ms": result["duration_ms"], "model": result.get("model"),
        })
        print(f"{correct}/{n} champs corrects")

    fields_df = pd.DataFrame(field_rows)
    docs_df = pd.DataFrame(doc_rows)
    fields_df.to_csv(OUT / "extraction_details_champs.csv", index=False, encoding="utf-8-sig")
    docs_df.to_csv(OUT / "extraction_details_documents.csv", index=False, encoding="utf-8-sig")
    if fields_df.empty:
        print("\nAucun document évalué. Relancez le script quand l'IA sera disponible.")
        return

    evaluated = docs_df[docs_df["evaluated"]]
    summary = {
        "modele_principal": PRIMARY_MODEL,
        "nb_documents": int(len(truths)),
        "nb_documents_evalues": int(len(evaluated)),
        "nb_champs_evalues": int(len(fields_df)),
        "exactitude_champs": round(float(fields_df["correct"].mean()), 3),
        "taux_champs_manquants": round(float(fields_df["missing"].mean()), 3),
        "documents_100pct_corrects": round(float(evaluated["all_correct"].mean()), 3),
        "documents_avec_controle_en_echec": int((evaluated["checks_failed"] > 0).sum()),
        "temps_moyen_llm_ms": int(evaluated["llm_ms"].mean()),
        "temps_median_llm_ms": int(evaluated["llm_ms"].median()),
    }
    by_field = (fields_df.groupby(["category", "field"])
                .agg(exactitude=("correct", "mean"), manquants=("missing", "mean"), n=("correct", "size"))
                .round(3).reset_index())
    by_category = fields_df.groupby("category").agg(exactitude=("correct", "mean"), n=("correct", "size")).round(3)
    by_kind = fields_df.groupby("kind").agg(exactitude=("correct", "mean"), n=("correct", "size")).round(3)
    errors = fields_df[~fields_df["correct"]][["file", "field", "expected", "predicted"]]

    by_field.to_csv(OUT / "extraction_par_champ.csv", index=False, encoding="utf-8-sig")
    by_category.to_csv(OUT / "extraction_par_categorie.csv", encoding="utf-8-sig")
    by_kind.to_csv(OUT / "extraction_par_type.csv", encoding="utf-8-sig")
    errors.to_csv(OUT / "extraction_erreurs.csv", index=False, encoding="utf-8-sig")
    (OUT / "extraction_resume.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n================ RÉSUMÉ ================")
    for key, value in summary.items():
        print(f"{key:<34} {value}")
    print("\n--- Exactitude par catégorie ---")
    print(by_category.to_string())
    print("\n--- Exactitude par type de document ---")
    print(by_kind.to_string())
    print("\n--- Exactitude par champ ---")
    print(by_field.to_string(index=False))
    if len(errors):
        print("\n--- Erreurs ---")
        print(errors.to_string(index=False))
    print(f"\nRésultats enregistrés dans {OUT}")


if __name__ == "__main__":
    main()
