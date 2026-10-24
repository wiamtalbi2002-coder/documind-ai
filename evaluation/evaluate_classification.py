"""Évaluation de la classification DocuMind sur le jeu de test.

Compare deux méthodes sur les mêmes textes :
  - LLM (Gemini)
  - Mots-clés (méthode de référence)

Les réponses de Gemini sont mises en cache : si le quota du jour est épuisé,
le script s'arrête proprement et reprendra là où il s'était arrêté au prochain lancement.

Usage (depuis la racine du projet) :
    python evaluation\evaluate_classification.py
"""
import json
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.classifier import MODEL, classify_with_keywords, classify_with_llm  # noqa: E402
from app.services.text_extractor import extract_text  # noqa: E402

SAMPLES = ROOT / "data" / "samples"
TRUTH = ROOT / "data" / "ground_truth"
OUT = ROOT / "evaluation" / "results"
OUT.mkdir(parents=True, exist_ok=True)
CACHE_FILE = OUT / "llm_cache.json"

from app.categories import CATEGORY_KEYS  # noqa: E402
CATEGORIES = list(CATEGORY_KEYS)
PAUSE_S = 5          # pause entre deux appels à Gemini (15 requêtes/minute max)
MAX_RETRIES = 3


class DailyQuotaExceeded(Exception):
    pass


def load_cache() -> dict:
    if CACHE_FILE.exists():
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    return {}


def save_cache(cache: dict) -> None:
    CACHE_FILE.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")


def llm_with_retry(text: str) -> dict:
    """Appelle Gemini. Réessaie en cas d'erreur passagère ; s'arrête si le quota du jour est épuisé."""
    for attempt in range(1, MAX_RETRIES + 1):
        start = time.perf_counter()
        try:
            result = classify_with_llm(text)
            result["duration_ms"] = int((time.perf_counter() - start) * 1000)
            return result
        except Exception as exc:
            message = str(exc)
            if "RESOURCE_EXHAUSTED" in message and "PerDay" in message:
                raise DailyQuotaExceeded(message[:200])
            if attempt == MAX_RETRIES:
                raise
            wait = 60 if "RESOURCE_EXHAUSTED" in message else 10 * attempt  # limite par minute : on attend 1 min
            print(f"\n   (erreur passagère : {exc.__class__.__name__}, nouvel essai dans {wait} s)", end=" ", flush=True)
            time.sleep(wait)


def per_class_metrics(df: pd.DataFrame, pred_col: str) -> pd.DataFrame:
    """Précision, rappel et F1 pour chaque catégorie."""
    rows = []
    for c in CATEGORIES:
        tp = int(((df[pred_col] == c) & (df["expected"] == c)).sum())
        fp = int(((df[pred_col] == c) & (df["expected"] != c)).sum())
        fn = int(((df[pred_col] != c) & (df["expected"] == c)).sum())
        if tp + fp + fn == 0:
            continue  # catégorie absente du jeu de test
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        rows.append({"categorie": c, "precision": round(precision, 3), "rappel": round(recall, 3),
                     "f1": round(f1, 3), "support": int((df["expected"] == c).sum())})
    return pd.DataFrame(rows)


def main():
    truth_files = sorted(TRUTH.glob("*.json"))
    if not truth_files:
        sys.exit(f"Aucun fichier de vérité terrain trouvé dans {TRUTH}")

    cache = load_cache()
    model_cache = cache.setdefault(MODEL, {})
    print(f"Modèle évalué : {MODEL}  ({len(model_cache)} réponse(s) déjà en cache)\n")

    records = []
    quota_message = None
    for i, truth_file in enumerate(truth_files, 1):
        truth = json.loads(truth_file.read_text(encoding="utf-8"))
        name = truth["file"]
        print(f"[{i:02d}/{len(truth_files)}] {name:<28}", end=" ", flush=True)

        extraction = extract_text(str(SAMPLES / name))
        keywords = classify_with_keywords(extraction["text"])

        llm = model_cache.get(name)
        if llm is None and quota_message is None:
            try:
                llm = llm_with_retry(extraction["text"])
                model_cache[name] = llm
                save_cache(cache)
                time.sleep(PAUSE_S)
            except DailyQuotaExceeded as exc:
                quota_message = str(exc)
                print("QUOTA DU JOUR ÉPUISÉ", end=" ")
            except Exception as exc:
                print(f"erreur LLM : {exc.__class__.__name__}", end=" ")

        llm = llm or {"category": "non_evalue", "confidence": None, "duration_ms": None}
        records.append({
            "file": name,
            "kind": truth["kind"],
            "expected": truth["category"],
            "extraction_method": extraction["method"],
            "ocr_confidence": extraction["ocr_confidence"],
            "extraction_ms": extraction["duration_ms"],
            "llm_pred": llm["category"],
            "llm_confidence": llm["confidence"],
            "llm_ms": llm["duration_ms"],
            "kw_pred": keywords["category"],
            "kw_confidence": keywords["confidence"],
        })
        if llm["category"] == "non_evalue":
            print(f"attendu={truth['category']:<11} LLM=(non évalué)  mots-clés={keywords['category']}")
        else:
            verdict = "OK" if llm["category"] == truth["category"] else "ERREUR"
            print(f"attendu={truth['category']:<11} LLM={llm['category']:<11} ({verdict})  mots-clés={keywords['category']}")

    all_docs = pd.DataFrame(records)
    all_docs.to_csv(OUT / "classification_details.csv", index=False, encoding="utf-8-sig")

    # Les métriques ne portent que sur les documents évalués par le LLM, pour comparer à armes égales
    df = all_docs[all_docs["llm_pred"] != "non_evalue"].copy()
    if df.empty:
        print("\nAucun document évalué par le LLM. Relancez le script quand le quota sera rétabli.")
        return
    df["llm_correct"] = df["llm_pred"] == df["expected"]
    df["kw_correct"] = df["kw_pred"] == df["expected"]
    llm_times = df["llm_ms"].dropna()

    summary = {
        "modele": MODEL,
        "nb_documents_total": int(len(all_docs)),
        "nb_documents_evalues": int(len(df)),
        "evaluation_complete": bool(len(df) == len(all_docs)),
        "accuracy_llm": round(float(df["llm_correct"].mean()), 3),
        "accuracy_mots_cles": round(float(df["kw_correct"].mean()), 3),
        "temps_moyen_extraction_ms": int(df["extraction_ms"].mean()),
        "temps_moyen_llm_ms": int(llm_times.mean()) if len(llm_times) else None,
        "temps_median_llm_ms": int(llm_times.median()) if len(llm_times) else None,
        "temps_max_llm_ms": int(llm_times.max()) if len(llm_times) else None,
    }

    by_kind = df.groupby("kind").agg(
        documents=("file", "count"),
        accuracy_llm=("llm_correct", "mean"),
        accuracy_mots_cles=("kw_correct", "mean"),
        extraction_ms_moyen=("extraction_ms", "mean"),
        confiance_ocr_moyenne=("ocr_confidence", "mean"),
    ).round(3)
    metrics_llm = per_class_metrics(df, "llm_pred")
    metrics_kw = per_class_metrics(df, "kw_pred")
    cm_llm = pd.crosstab(df["expected"], df["llm_pred"], rownames=["attendu"], colnames=["predit"])
    cm_kw = pd.crosstab(df["expected"], df["kw_pred"], rownames=["attendu"], colnames=["predit"])

    by_kind.to_csv(OUT / "classification_par_type.csv", encoding="utf-8-sig")
    metrics_llm.to_csv(OUT / "classification_metriques_llm.csv", index=False, encoding="utf-8-sig")
    metrics_kw.to_csv(OUT / "classification_metriques_mots_cles.csv", index=False, encoding="utf-8-sig")
    cm_llm.to_csv(OUT / "matrice_confusion_llm.csv", encoding="utf-8-sig")
    cm_kw.to_csv(OUT / "matrice_confusion_mots_cles.csv", encoding="utf-8-sig")
    (OUT / "classification_resume.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n================ RÉSUMÉ ================")
    for key, value in summary.items():
        print(f"{key:<28} {value}")
    print("\n--- Par type de document ---")
    print(by_kind.to_string())
    print("\n--- Métriques par catégorie : LLM ---")
    print(metrics_llm.to_string(index=False))
    print("\n--- Métriques par catégorie : mots-clés ---")
    print(metrics_kw.to_string(index=False))
    print("\n--- Matrice de confusion : LLM ---")
    print(cm_llm.to_string())
    print("\n--- Matrice de confusion : mots-clés ---")
    print(cm_kw.to_string())
    errors = df[~df["llm_correct"]]
    if len(errors):
        print("\n--- Erreurs du LLM ---")
        print(errors[["file", "expected", "llm_pred"]].to_string(index=False))
    if quota_message:
        print("\n⚠ Évaluation PARTIELLE : quota journalier de Gemini épuisé.")
        print("  Relancez le script demain : il reprendra là où il s'est arrêté.")
    print(f"\nRésultats enregistrés dans {OUT}")


if __name__ == "__main__":
    main()
