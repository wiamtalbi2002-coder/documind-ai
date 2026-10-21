import pandas as pd
import requests
import streamlit as st

from theme import SCAN_HTML, apply_theme

API_URL = "http://127.0.0.1:8000"
ACCEPTED_TYPES = ["pdf", "png", "jpg", "jpeg", "tif", "tiff", "bmp", "webp"]

STATUS_LABELS = {
    "uploaded": "Importé",
    "text_extracted": "Texte extrait",
    "empty": "Aucun texte trouvé",
    "needs_ocr": "OCR nécessaire",
}

st.set_page_config(page_title="DocuMind AI", page_icon=":material/auto_awesome:", layout="wide")
apply_theme()


def api_is_up() -> bool:
    try:
        return requests.get(f"{API_URL}/health", timeout=2).ok
    except requests.RequestException:
        return False


# ---------- Barre latérale ----------
with st.sidebar:
    st.markdown('<div class="brand">DocuMind AI</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="brand-sub">Numérisation et analyse intelligente de documents</div>',
        unsafe_allow_html=True,
    )
    if api_is_up():
        st.success("API connectée", icon=":material/favorite:")
    else:
        st.error("API injoignable. Lancez : uvicorn app.main:app --reload", icon=":material/cloud_off:")
        st.stop()

tab_upload, tab_history = st.tabs([":material/upload_file: Importer", ":material/history: Historique"])

# ---------- Onglet Importer ----------
with tab_upload:
    st.header("Importer un document")
    uploaded = st.file_uploader("Déposez un PDF ou une image (scan, photo)", type=ACCEPTED_TYPES)

    if uploaded and st.button("Analyser le document", type="primary", icon=":material/auto_awesome:"):
        scan = st.empty()
        scan.markdown(SCAN_HTML, unsafe_allow_html=True)

        response = requests.post(
            f"{API_URL}/documents",
            files={"file": (uploaded.name, uploaded.getvalue(), uploaded.type)},
            timeout=300,
        )
        scan.empty()

        if response.status_code == 201:
            doc = response.json()
            st.success(f"Document #{doc['id']} traité avec succès", icon=":material/check_circle:")

            confidence = doc["ocr_confidence"]
            col1, col2, col3, col4 = st.columns(4)
            col1.metric(":material/description: Pages", doc["page_count"])
            col2.metric(":material/manage_search: Méthode", doc["extraction_method"])
            col3.metric(":material/timer: Temps", f"{doc['processing_time_ms']} ms")
            col4.metric(":material/verified: Confiance OCR", f"{confidence} %" if confidence is not None else "—")

            if doc["status"] == "empty":
                st.warning("Aucun texte n'a été trouvé dans ce document.", icon=":material/search_off:")
            elif confidence is not None and confidence < 60:
                st.warning(
                    "Confiance OCR faible : le texte peut contenir des erreurs. Vérifiez la qualité du scan.",
                    icon=":material/warning:",
                )

            st.text_area("Texte extrait", doc["extracted_text"] or "", height=400, key="upload_text")
        else:
            st.error(response.json().get("detail", "Erreur inconnue"), icon=":material/error:")

# ---------- Onglet Historique ----------
with tab_history:
    st.header("Historique des traitements")
    docs = requests.get(f"{API_URL}/documents", timeout=10).json()

    if not docs:
        st.info("Aucun document traité pour l'instant", icon=":material/inbox:")
    else:
        df = pd.DataFrame(docs)
        df["status"] = df["status"].map(STATUS_LABELS).fillna(df["status"])
        df["created_at"] = (
            pd.to_datetime(df["created_at"], utc=True)
            .dt.tz_convert("Africa/Casablanca")
            .dt.strftime("%d/%m/%Y %H:%M")
        )

        st.dataframe(
            df[["id", "filename", "page_count", "extraction_method", "ocr_confidence",
                "status", "processing_time_ms", "created_at"]],
            hide_index=True,
            width="stretch",
            column_config={
                "id": "N°",
                "filename": "Fichier",
                "page_count": "Pages",
                "extraction_method": "Méthode",
                "ocr_confidence": st.column_config.NumberColumn("Confiance OCR", format="%.1f %%"),
                "status": "Statut",
                "processing_time_ms": "Temps (ms)",
                "created_at": "Date",
            },
        )

        selected_id = st.selectbox(
            "Voir le détail d'un document",
            df["id"],
            format_func=lambda i: f"#{i} — {df.loc[df['id'] == i, 'filename'].iloc[0]}",
        )
        selected = next(d for d in docs if d["id"] == selected_id)
        st.text_area("Texte extrait", selected["extracted_text"] or "", height=300, key="history_text")
