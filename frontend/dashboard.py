"""Tableau de bord DocuMind : indicateurs d'utilisation et résultats d'évaluation."""
import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

RESULTS = Path(__file__).resolve().parents[1] / "evaluation" / "results"
PINK, LAVENDER, PLUM = "#EC4899", "#0EA5E9", "#0C2D48"  # rose, bleu ciel, encre

CATEGORY_NAMES = {"facture": "Facture", "attestation": "Attestation", "formulaire": "Formulaire",
                  "autre": "Autre", "non classé": "Non classé"}
KIND_NAMES = {"native": "PDF natif", "scan_pdf": "PDF scanné", "photo": "Photo", "difficile": "Pièges"}
METHOD_NAMES = {"llm": "IA (Gemini)", "keywords_fallback": "Mots-clés (secours)", "none": "Sans texte"}


def _pct(value):
    return f"{value * 100:.1f} %" if value is not None else "—"


def _bar(df: pd.DataFrame, x: str, y: str, color: str = PINK, x_title: str = "", y_title: str = "",
         percent: bool = False, worst_first: bool = False):
    """Graphique en barres horizontales aux couleurs du thème (hauteur adaptée au nombre de barres)."""
    axis = alt.Axis(format="%") if percent else alt.Axis(tickMinStep=1)
    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=6, color=color, size=22)
        .encode(
            x=alt.X(f"{x}:Q", title=x_title, axis=axis,
                    scale=alt.Scale(domain=[0, 1]) if percent else alt.Undefined),
            y=alt.Y(f"{y}:N", title=y_title, sort="x" if worst_first else "-x",
                    axis=alt.Axis(labelLimit=220)),
            tooltip=[alt.Tooltip(f"{y}:N", title=y_title or y),
                     alt.Tooltip(f"{x}:Q", title=x_title or x, format=".1%" if percent else ".1f")],
        )
        .properties(height=max(90, 34 * len(df) + 30))
    )


def _read_json(name):
    path = RESULTS / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _read_csv(name):
    path = RESULTS / name
    return pd.read_csv(path, encoding="utf-8-sig") if path.exists() else None


# ---------- Partie 1 : utilisation réelle ----------
def render_usage(stats: dict) -> None:
    st.subheader("Utilisation de l'application")
    if not stats or stats.get("total_documents", 0) == 0:
        st.info("Aucun document traité pour l'instant.", icon=":material/inbox:")
        return

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric(":material/description: Documents", stats["total_documents"])
    c2.metric(":material/verified: Validés", stats["documents_validated"])
    c3.metric(":material/edit: Corrigés", _pct(stats["correction_rate"]),
              help="Part des champs extraits par l'IA qui ont été modifiés par un humain.")
    c4.metric(":material/timer: Médiane", f"{stats['median_total_time_s'] or 0:.1f} s")
    c5.metric(":material/warning: À vérifier", stats["documents_needing_attention"],
              help="Extraction échouée, document vide ou contrôle métier en échec.")

    left, right = st.columns(2)
    with left:
        st.markdown("**Documents par catégorie**")
        df = pd.DataFrame(
            [{"Catégorie": CATEGORY_NAMES.get(k, k), "Documents": v} for k, v in stats["by_category"].items()]
        )
        st.altair_chart(_bar(df, "Documents", "Catégorie", PINK), width="stretch")
    with right:
        st.markdown("**Temps moyen par étape (secondes)**")
        times = stats["avg_time_s"]
        df = pd.DataFrame([
            {"Étape": "Lecture (texte / OCR)", "Secondes": times["lecture"] or 0},
            {"Étape": "Classification (IA)", "Secondes": times["classification"] or 0},
            {"Étape": "Extraction (IA)", "Secondes": times["extraction"] or 0},
        ])
        st.altair_chart(_bar(df, "Secondes", "Étape", LAVENDER), width="stretch")

    left, right = st.columns(2)
    with left:
        st.markdown("**Volume de documents par jour**")
        df = pd.DataFrame([{"Jour": k, "Documents": v} for k, v in stats["documents_per_day"].items()])
        chart = (
            alt.Chart(df).mark_bar(color=PINK, cornerRadiusEnd=6, size=28)
            .encode(x=alt.X("Jour:O", title="", axis=alt.Axis(labelAngle=0)),
                    y=alt.Y("Documents:Q", title="", axis=alt.Axis(tickMinStep=1)),
                    tooltip=["Jour", "Documents"])
            .properties(height=240)
        )
        st.altair_chart(chart, width="stretch")
    with right:
        st.markdown("**Fiabilité du service IA**")
        f1, f2 = st.columns(2)
        f1.metric("Classés par l'IA", _pct(1 - stats["ai_fallback_rate"])
                  if stats["ai_fallback_rate"] is not None else "—")
        f2.metric("Confiance OCR",
                  f"{stats['avg_ocr_confidence']:.0f} %" if stats["avg_ocr_confidence"] is not None else "—")
        if stats["by_llm_model"]:
            st.caption("Modèle Gemini ayant répondu (extraction) :")
            st.dataframe(
                pd.DataFrame([{"Modèle": k, "Documents": v} for k, v in stats["by_llm_model"].items()]),
                hide_index=True, width="stretch",
            )


# ---------- Partie 2 : résultats d'évaluation ----------
def render_evaluation() -> None:
    st.subheader("Évaluation sur le jeu de test")
    st.caption("Résultats produits par les scripts du dossier evaluation/ sur 42 documents fictifs annotés.")

    cls_summary = _read_json("classification_resume.json")
    cls_by_kind = _read_csv("classification_par_type.csv")
    ext_summary = _read_json("extraction_resume.json")
    ext_by_kind = _read_csv("extraction_par_type.csv")
    ext_by_field = _read_csv("extraction_par_champ.csv")
    ext_errors = _read_csv("extraction_erreurs.csv")

    if not cls_summary and not ext_summary:
        st.info("Lancez les scripts d'évaluation pour afficher les résultats ici.", icon=":material/science:")
        return

    if cls_summary:
        st.markdown("##### Classification : IA ou mots-clés ?")
        c1, c2, c3 = st.columns(3)
        c1.metric("Documents évalués", cls_summary["nb_documents_evalues"])
        c2.metric(":material/psychology: Exactitude IA", _pct(cls_summary["accuracy_llm"]))
        c3.metric(":material/key: Exactitude mots-clés", _pct(cls_summary["accuracy_mots_cles"]))
        if cls_by_kind is not None:
            df = cls_by_kind.rename(columns={"accuracy_llm": "IA (Gemini)", "accuracy_mots_cles": "Mots-clés"})
            df["Type"] = df["kind"].map(KIND_NAMES).fillna(df["kind"])
            df = df.melt(id_vars="Type", value_vars=["IA (Gemini)", "Mots-clés"], var_name="Méthode",
                         value_name="Exactitude")
            chart = (
                alt.Chart(df).mark_bar(cornerRadiusEnd=4)
                .encode(
                    x=alt.X("Exactitude:Q", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1]), title=""),
                    y=alt.Y("Méthode:N", title=""),
                    row=alt.Row("Type:N", title="", header=alt.Header(labelAngle=0, labelAlign="left")),
                    color=alt.Color("Méthode:N", scale=alt.Scale(range=[PINK, LAVENDER]), legend=None),
                    tooltip=["Type", "Méthode", alt.Tooltip("Exactitude:Q", format=".1%")],
                )
                .properties(height=45)
            )
            st.altair_chart(chart, width="stretch")
            st.caption("Sur les documents « pièges » (devis, e-mails, documents en anglais ou en espagnol...), "
                       "les mots-clés échouent alors que l'IA comprend le sens du document.")

    if ext_summary:
        st.markdown("##### Extraction des informations")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Champs évalués", ext_summary["nb_champs_evalues"])
        c2.metric(":material/check_circle: Champs corrects", _pct(ext_summary["exactitude_champs"]))
        c3.metric(":material/task_alt: Documents 100 % corrects", _pct(ext_summary["documents_100pct_corrects"]))
        c4.metric(":material/timer: Temps médian IA", f"{ext_summary['temps_median_llm_ms'] / 1000:.1f} s")

        left, right = st.columns(2)
        if ext_by_kind is not None:
            with left:
                st.markdown("**Exactitude par type de document**")
                df = ext_by_kind.assign(Type=ext_by_kind["kind"].map(KIND_NAMES).fillna(ext_by_kind["kind"]))
                st.altair_chart(_bar(df, "exactitude", "Type", PINK, percent=True), width="stretch")
        if ext_by_field is not None:
            with right:
                st.markdown("**Champs les moins bien extraits**")
                df = ext_by_field.sort_values("exactitude").head(6)
                df["Champ"] = df["category"] + " · " + df["field"]
                st.altair_chart(_bar(df, "exactitude", "Champ", LAVENDER, percent=True, worst_first=True),
                                width="stretch")
        if ext_errors is not None and len(ext_errors):
            with st.expander(f"Erreurs d'extraction ({len(ext_errors)})"):
                st.dataframe(
                    ext_errors.rename(columns={"file": "Fichier", "field": "Champ", "expected": "Attendu",
                                               "predicted": "Extrait par l'IA"}),
                    hide_index=True, width="stretch",
                )
                st.caption("Ces erreurs proviennent de l'OCR sur des scans et des photos, pas de l'IA.")


def render_dashboard(stats: dict, category_names=None) -> None:
    if category_names:
        CATEGORY_NAMES.update(category_names)
    render_usage(stats)
    st.divider()
    render_evaluation()
