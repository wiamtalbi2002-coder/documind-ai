"""Mesure l'apport de l'apprentissage par les vérifications humaines (few-shot) sur l'extraction.

Pour chaque document natif d'une catégorie non sensible qui compte au moins 2 documents de test :
- SANS apprentissage : extraction seule ;
- AVEC apprentissage : les autres documents de la même catégorie (texte + valeurs vérifiées)
  sont donnés à l'IA comme exemples validés (« leave-one-out » : jamais le document lui-même).
Les réponses de Gemini sont mises en cache : relancez le script si le quota est atteint.

Usage (depuis la racine du projet) :
    python evaluation\\evaluate_feedback.py
"""
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "evaluation"))

from app.services.extractor import extract_fields  # noqa: E402
from app.services.feedback import MAX_EXAMPLES, guidance_text, is_allowed  # noqa: E402
from app.services.llm import PRIMARY_MODEL  # noqa: E402
from app.services.text_extractor import extract_text  # noqa: E402
from evaluate_extraction import OUT, SAMPLES, TRUTH, same_value  # noqa: E402

CACHE_FILE = OUT / "feedback_cache.json"
PAUSE_S = 5


def main():
    truths = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(TRUTH.glob("*.json"))]
    truths = [t for t in truths if t["kind"] == "native" and t.get("fields") and is_allowed(t["category"])]
    by_cat = defaultdict(list)
    for t in truths:
        by_cat[t["category"]].append(t)
    by_cat = {c: docs for c, docs in by_cat.items() if len(docs) >= 2}
    texts = {t["file"]: extract_text(str(SAMPLES / t["file"]))["text"] for docs in by_cat.values() for t in docs}

    cache = json.loads(CACHE_FILE.read_text(encoding="utf-8")) if CACHE_FILE.exists() else {}
    model_cache = cache.setdefault(PRIMARY_MODEL, {})
    # les extractions « sans » déjà faites par evaluate_extraction.py sont réutilisées (quota économisé)
    previous = OUT / "extraction_cache.json"
    if previous.exists():
        for name, result in json.loads(previous.read_text(encoding="utf-8")).get(PRIMARY_MODEL, {}).items():
            model_cache.setdefault(f"sans|{name}", result)
    total = sum(len(d) for d in by_cat.values())
    print(f"Modèle : {PRIMARY_MODEL} - {total} documents, {len(by_cat)} catégories\n")

    rows, n = [], 0
    for category, docs in sorted(by_cat.items()):
        for truth in docs:
            n += 1
            others = [o for o in docs if o["file"] != truth["file"]][:MAX_EXAMPLES]
            guidance = guidance_text(category, [{"text": texts[o["file"]][:1500], "fields": o["fields"]} for o in others], [])
            scores = {}
            for mode, extra in (("sans", ""), ("avec", guidance)):
                key = f"{mode}|{truth['file']}"
                result = model_cache.get(key)
                if result is None:
                    result = extract_fields(texts[truth["file"]], category, extra)
                    if result["method"] == "llm":
                        model_cache[key] = result
                        CACHE_FILE.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")
                    time.sleep(PAUSE_S)
                if result["method"] != "llm":
                    print(f"\nÉCHEC sur {truth['file']} : {result['error'][:100]}")
                    if "RESOURCE_EXHAUSTED" in result["error"]:
                        print("Quota épuisé : relancez plus tard (les réussites sont en cache).")
                        return
                    break
                fields = result["fields"]
                scores[mode] = sum(same_value(f, v, fields.get(f)) for f, v in truth["fields"].items())
            if len(scores) == 2:
                rows.append({"file": truth["file"], "category": category, "n": len(truth["fields"]), **scores})
                print(f"[{n:02d}/{total}] {truth['file']:<28} sans : {scores['sans']}/{len(truth['fields'])}"
                      f"   avec : {scores['avec']}/{len(truth['fields'])}")

    if not rows:
        print("Aucun document évalué.")
        return
    fields_total = sum(r["n"] for r in rows)
    sans, avec = sum(r["sans"] for r in rows), sum(r["avec"] for r in rows)
    summary = {
        "modele": PRIMARY_MODEL, "documents": len(rows), "champs": fields_total,
        "exactitude_sans_apprentissage": round(sans / fields_total, 3),
        "exactitude_avec_apprentissage": round(avec / fields_total, 3),
        "documents_ameliores": sum(r["avec"] > r["sans"] for r in rows),
        "documents_degrades": sum(r["avec"] < r["sans"] for r in rows),
    }
    print("\n================ RÉSUMÉ ================")
    for k, v in summary.items():
        print(f"{k:<32} {v}")
    print("\n--- Par catégorie (champs corrects : sans -> avec) ---")
    for category in sorted({r["category"] for r in rows}):
        rs = [r for r in rows if r["category"] == category]
        tot = sum(r["n"] for r in rs)
        print(f"{category:<18} {sum(r['sans'] for r in rs):>3}/{tot} -> {sum(r['avec'] for r in rs):>3}/{tot}")
    (OUT / "feedback_resume.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (OUT / "feedback_details.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nRésultats enregistrés dans {OUT}")


if __name__ == "__main__":
    main()
