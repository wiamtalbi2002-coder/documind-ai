import pandas as pd
import requests
import streamlit as st

API_URL = "http://127.0.0.1:8000"

STATUS_LABELS = {
    "uploaded": "📥 Importé",
    "text_extracted": "✅ Texte extrait",
    "needs_ocr": "🔍 OCR nécessaire",
}

st.set_page_config(page_title="DocuMind AI", page_icon="📄", layout="wide")


def api_is_up() -> bool:
    try:
        return requests.get(f"{API_URL}/health", timeout=2).ok
    except requests.RequestException:
        return False


# ---------- Barre latérale ----------
with st.sidebar:
    st.title("📄 DocuMind AI")
    st.caption("Numérisation et analyse intelligente de documents")
    if api_is_up():
        st.success("API connectée")
    else:
        st.error("API injoignable. Lancez : uvicorn app.main:app --reload")
        st.stop()

tab_upload, tab_history = st.tabs(["📤 Importer", "🗂️ Historique"])

# ---------- Onglet Importer ----------
with tab_upload:
    st.header("Importer un document")
    uploaded = st.file_uploader("Déposez un fichier PDF", type=["pdf"])

    if uploaded and st.button("Analyser le document", type="primary"):
        with st.spinner("Traitement en cours..."):
            response = requests.post(
                f"{API_URL}/documents",
                files={"file": (uploaded.name, uploaded.getvalue(), uploaded.type)},
                timeout=120,
            )

        if response.status_code == 201:
            doc = response.json()
            st.success(f"Document #{doc['id']} traité avec succès")

            col1, col2, col3 = st.columns(3)
            col1.metric("Pages", doc["page_count"])
            col2.metric("Méthode d'extraction", doc["extraction_method"])
            col3.metric("Temps de traitement", f"{doc['processing_time_ms']} ms")

            if doc["status"] == "needs_ocr":
                st.warning("Aucun texte trouvé : ce document semble être un scan. L'OCR sera ajouté prochainement.")

            st.text_area("Texte extrait", doc["extracted_text"] or "", height=400, key="upload_text")
        else:
            st.error(response.json().get("detail", "Erreur inconnue"))

# ---------- Onglet Historique ----------
with tab_history:
    st.header("Historique des traitements")
    docs = requests.get(f"{API_URL}/documents", timeout=10).json()

    if not docs:
        st.info("Aucun document traité pour l'instant.")
    else:
        df = pd.DataFrame(docs)
        df["status"] = df["status"].map(STATUS_LABELS).fillna(df["status"])
        df["created_at"] = (
            pd.to_datetime(df["created_at"], utc=True)
            .dt.tz_convert("Africa/Casablanca")
            .dt.strftime("%d/%m/%Y %H:%M")
        )

        st.dataframe(
            df[["id", "filename", "page_count", "extraction_method", "status", "processing_time_ms", "created_at"]],
            hide_index=True,
            width="stretch",
            column_config={
                "id": "N°",
                "filename": "Fichier",
                "page_count": "Pages",
                "extraction_method": "Méthode",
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
