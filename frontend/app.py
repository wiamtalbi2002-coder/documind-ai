import pandas as pd
import requests
import streamlit as st

from dashboard import render_dashboard
from theme import SCAN_HTML, apply_theme, render_hero

API_URL = "http://127.0.0.1:8000"
ACCEPTED_TYPES = ["pdf", "png", "jpg", "jpeg", "tif", "tiff", "bmp", "webp"]

STATUS_LABELS = {
    "uploaded": "Importé",
    "text_extracted": "Texte extrait",
    "classified": "Classé",
    "extracted": "Champs extraits",
    "extraction_failed": "Extraction échouée",
    "validated": "Validé",
    "empty": "Aucun texte trouvé",
    "needs_ocr": "OCR nécessaire",
}
METHOD_LABELS = {"llm": "IA (Gemini)", "keywords_fallback": "Mots-clés (secours)", "keywords": "Mots-clés", "none": "—"}
# Categories et champs : charges depuis le catalogue de l'API (voir backend/app/categories.py)
CATEGORY_LABELS, CATEGORY_PLAIN, FIELD_LABELS = {}, {}, {}
AMOUNT_FIELDS, INT_FIELDS, SENSITIVE = set(), set(), set()

st.set_page_config(page_title="DocuMind AI", page_icon=":material/auto_awesome:", layout="wide")
apply_theme()


# ---------- Appels à l'API ----------
def api_is_up() -> bool:
    try:
        return requests.get(f"{API_URL}/health", timeout=2).ok
    except requests.RequestException:
        return False


@st.cache_data(ttl=300, show_spinner=False)
def load_catalog():
    return requests.get(f"{API_URL}/categories", timeout=5).json()


def apply_catalog(catalog):
    for c in catalog:
        CATEGORY_LABELS[c["key"]] = f'{c["icon"]} {c["label"]}'
        CATEGORY_PLAIN[c["key"]] = c["label"]
        if c["sensitive"]:
            SENSITIVE.add(c["key"])
        if c["fields"]:
            FIELD_LABELS[c["key"]] = {f["name"]: f["label"] for f in c["fields"]}
        for f in c["fields"]:
            if f["type"] == "amount":
                AMOUNT_FIELDS.add(f["name"])
            elif f["type"] == "int":
                INT_FIELDS.add(f["name"])


# ---------- Authentification ----------
ROLE_LABELS = {"admin": "Administrateur", "utilisateur": "Utilisateur", "lecteur": "Lecteur (lecture seule)",
               "service": "Service (n8n)"}


def auth_token() -> str | None:
    return st.session_state.get("auth_token")


def auth_headers(token: str | None = None) -> dict:
    token = token or auth_token()
    return {"Authorization": f"Bearer {token}"} if token else {}


def logout(message: str | None = None) -> None:
    """Efface toute la session (jeton, documents affichés, conversation) et revient à l'écran de connexion."""
    st.session_state.clear()
    if message:
        st.session_state["login_msg"] = message
    st.rerun()


class _Http:
    """Appels à l'API avec le jeton de l'utilisateur ; une session expirée renvoie à la connexion."""
    def request(self, method: str, url: str, **kwargs):
        headers = {**kwargs.pop("headers", {}), **auth_headers()}
        response = requests.request(method, url, headers=headers, **kwargs)
        if response.status_code == 401 and auth_token():
            logout("Votre session a expiré : reconnectez-vous.")
        return response

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)

    def patch(self, url, **kwargs):
        return self.request("PATCH", url, **kwargs)

    def delete(self, url, **kwargs):
        return self.request("DELETE", url, **kwargs)


http = _Http()


def api_get(path: str, **params):
    response = http.get(f"{API_URL}{path}", params=params, timeout=30)
    response.raise_for_status()
    return response


def error_detail(response) -> str:
    try:
        return response.json().get("detail", response.text)
    except ValueError:
        return response.text


# ---------- Petites aides d'affichage ----------
# ---------- Écran de connexion ----------
def _store_session(body: dict) -> None:
    st.session_state["auth_token"] = body["access_token"]
    st.session_state["auth_user"] = body["user"]


def _friendly_error(response) -> str:
    detail = error_detail(response)
    if isinstance(detail, list):   # erreur de validation (422)
        return "Nom d'utilisateur invalide : 3 à 50 caractères (lettres, chiffres, point, tiret, tiret bas)."
    return str(detail)


def render_login() -> None:
    """Connexion, ou création du compte administrateur au tout premier lancement."""
    try:
        needs_setup = requests.get(f"{API_URL}/auth/setup-status", timeout=5).json()["needs_setup"]
    except (requests.RequestException, ValueError, KeyError):
        st.error("Impossible de joindre l'API.", icon=":material/cloud_off:")
        return
    _, center, _ = st.columns([1, 1.4, 1])
    with center:
        st.title("DocuMind AI")
        message = st.session_state.pop("login_msg", None)
        if message:
            st.info(message, icon=":material/info:")
        if needs_setup:
            st.subheader("Premier lancement")
            st.caption("Aucun compte n'existe encore : créez le compte administrateur. "
                       "Les documents déjà importés lui seront attribués.")
            with st.form("setup_form"):
                full_name = st.text_input("Nom complet")
                username = st.text_input("Nom d'utilisateur", help="3 à 50 caractères : lettres, chiffres, . _ -")
                password = st.text_input("Mot de passe", type="password",
                                         help="8 caractères minimum, avec des lettres et des chiffres")
                confirm = st.text_input("Confirmer le mot de passe", type="password")
                submitted = st.form_submit_button("Créer le compte administrateur", type="primary",
                                                  icon=":material/admin_panel_settings:")
            if submitted:
                if password != confirm:
                    st.error("Les deux mots de passe ne correspondent pas.", icon=":material/error:")
                else:
                    response = requests.post(f"{API_URL}/auth/setup", timeout=15, json={
                        "username": username.strip(), "full_name": full_name.strip() or None, "password": password})
                    if response.status_code == 201:
                        _store_session(response.json())
                        st.rerun()
                    st.error(_friendly_error(response), icon=":material/error:")
        else:
            st.subheader("Connexion")
            with st.form("login_form"):
                username = st.text_input("Nom d'utilisateur")
                password = st.text_input("Mot de passe", type="password")
                submitted = st.form_submit_button("Se connecter", type="primary", icon=":material/login:")
            if submitted:
                response = requests.post(f"{API_URL}/auth/token", timeout=15,
                                         data={"username": username.strip(), "password": password})
                if response.ok:
                    _store_session(response.json())
                    st.rerun()
                st.error(_friendly_error(response), icon=":material/lock:")
            st.caption(":material/shield: Pas de compte ? Demandez-le à l'administrateur.")


def pct(value, scale=1):
    return f"{value * scale:.0f} %" if value is not None else "—"


def to_display(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def parse_amount(text: str):
    """Accepte « 7 870,00 », « 7870.00 » ou « 7870 »."""
    cleaned = text.replace("\u00a0", "").replace(" ", "").replace(",", ".")
    if not cleaned:
        return None
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return text  # valeur invalide : on la garde telle quelle, le contrôle métier la signalera



def parse_int(text: str):
    cleaned = text.replace(" ", "").strip()
    if not cleaned:
        return None
    try:
        return int(float(cleaned.replace(",", ".")))
    except ValueError:
        return text

@st.cache_data(ttl=60, show_spinner=False)
def fetch_learning(category: str, token: str):
    response = requests.get(f"{API_URL}/documents/learning/{category}", headers=auth_headers(token), timeout=10)
    return response.json() if response.ok else None


# ---------- Aperçu du document original ----------
@st.cache_data(ttl=600, show_spinner=False)
def fetch_preview(doc_id: int, page: int, highlight: str = "none", version: str = "", token: str = ""):
    response = requests.get(f"{API_URL}/documents/{doc_id}/preview", headers=auth_headers(token),
                            params={"page": page, "highlight": highlight}, timeout=60)
    if not response.ok:
        return None, []
    missing = [m for m in response.headers.get("X-Missing-Fields", "").split(",") if m]
    return response.content, missing


def render_preview(doc: dict, key: str) -> None:
    pages = doc.get("page_count") or 1
    labels = FIELD_LABELS.get(doc.get("category"), {})
    fields = doc.get("fields") or {}
    filled = [name for name in labels if fields.get(name) not in (None, "")]
    names = {"all": "Toutes les valeurs", "none": "Aucune", **labels}
    hl_col, page_col = st.columns([3, 1]) if pages > 1 else (st.container(), None)
    highlight = "none"
    if filled:
        highlight = hl_col.selectbox("Surligner sur le document", ["all", "none"] + filled,
                                     format_func=names.get, key=f"{key}_{doc['id']}_hl")
    page = 1
    if page_col is not None:
        page = page_col.number_input("Page", min_value=1, max_value=pages, value=1, key=f"{key}_{doc['id']}_page")
    with st.spinner("Préparation de l'aperçu..."):
        image, missing = fetch_preview(doc["id"], page, highlight, repr(sorted(fields.items())), auth_token())
    if image:
        st.image(image, caption=f"Document original — page {page}/{pages}", width="stretch")
    else:
        st.caption("Aperçu indisponible pour ce document.")
    if missing and highlight != "none":
        st.caption(":material/search_off: Non localisé(s) sur cette page : "
                   + ", ".join(labels.get(m, m) for m in missing) + " — à vérifier.")


# ---------- Écran de vérification et de correction ----------
def render_fields_editor(doc: dict, key: str) -> None:
    """Affiche les champs extraits, les contrôles et permet de corriger, valider et exporter."""
    category = doc.get("category")
    labels = FIELD_LABELS.get(category)
    if not labels:
        st.info("Ce type de document n'a pas de champs à extraire.", icon=":material/info:")
        return

    if doc.get("extraction_status") != "llm":
        st.warning(
            f"L'extraction automatique n'a pas abouti : {doc.get('extraction_error') or 'IA indisponible'}",
            icon=":material/cloud_off:",
        )
        if CAN_EDIT and st.button("Relancer l'extraction", key=f"{key}_retry", icon=":material/refresh:"):
            with st.spinner("Nouvelle tentative d'extraction..."):
                response = http.post(f"{API_URL}/documents/{doc['id']}/extract", timeout=180)
            if response.ok:
                st.session_state[f"{key}_doc"] = response.json()
                st.rerun()
            st.error(error_detail(response), icon=":material/error:")
        return

    if category in SENSITIVE:
        st.caption(":material/lock: Données sensibles : seules les informations nécessaires sont extraites "
                   "(numéros partiels, aucun diagnostic).")
    learning = fetch_learning(category, auth_token()) if category not in SENSITIVE else None
    if learning and (learning["examples"] or learning["corrections"]):
        st.caption(f":material/school: Apprentissage : l'IA s'appuie sur {learning['examples']} document(s) "
                   f"validé(s) et {learning['corrections']} correction(s) de ce type.")
    elif learning:
        st.caption(":material/school: Corrigez puis validez : l'IA s'en servira pour les prochains documents de ce type.")
    checks = doc.get("field_checks") or []
    flagged = {field: c["message"] for c in checks if not c["ok"] for field in c["fields"]}
    fields = doc.get("fields") or {}

    # Résumé des contrôles métier
    if checks:
        for c in checks:
            if c["ok"]:
                st.markdown(f":material/check_circle: :green[{c['rule']}]")
            else:
                st.markdown(f":material/warning: :orange[**{c['rule']}** — {c['message']}]")
    missing = [labels[f] for f in labels if fields.get(f) in (None, "")]
    if missing:
        st.caption("Champs non trouvés : " + ", ".join(missing))

    if doc.get("status") == "validated":
        st.success("Document vérifié et validé", icon=":material/verified:")

    preview_col, form_col = st.columns([2, 3], gap="large")
    with preview_col:
        render_preview(doc, key)
    with form_col, st.form(key=f"{key}_form"):
        st.caption("Vérifiez les valeurs proposées par l'IA, corrigez-les si besoin, puis enregistrez."
                   if CAN_EDIT else ":material/visibility: Lecture seule : votre rôle ne permet pas de modifier.")
        cols = st.columns(2)
        inputs = {}
        for i, (name, label) in enumerate(labels.items()):
            shown = f":orange[{label} ⚠]" if name in flagged else label
            inputs[name] = cols[i % 2].text_input(
                shown, value=to_display(fields.get(name)), key=f"{key}_{doc['id']}_{name}",
                help=flagged.get(name), disabled=not CAN_EDIT,
            )
        save_col, validate_col = st.columns(2)
        save = save_col.form_submit_button("Enregistrer les corrections", icon=":material/save:", disabled=not CAN_EDIT)
        validate = validate_col.form_submit_button("Valider le document", type="primary", icon=":material/verified:",
                                                   disabled=not CAN_EDIT)

    if save or validate:
        new_fields = {
            name: (parse_amount(value) if name in AMOUNT_FIELDS
                   else parse_int(value) if name in INT_FIELDS
                   else (value.strip() or None))
            for name, value in inputs.items()
        }
        changed = sum(1 for n, v in new_fields.items() if v != fields.get(n))
        response = http.patch(
            f"{API_URL}/documents/{doc['id']}/fields",
            json={"fields": new_fields, "validate_document": bool(validate)},
            timeout=30,
        )
        if response.ok:
            st.session_state[f"{key}_doc"] = response.json()
            st.session_state[f"{key}_msg"] = (
                f"{changed} champ(s) corrigé(s)" + (" — document validé" if validate else "")
            )
            st.rerun()
        else:
            st.error(error_detail(response), icon=":material/error:")

    if st.session_state.get(f"{key}_msg"):
        st.toast(st.session_state.pop(f"{key}_msg"), icon=":material/check_circle:")

    # Export du document
    exp1, exp2 = st.columns(2)
    stem = doc["filename"].rsplit(".", 1)[0]
    for col, fmt, mime in [(exp1, "json", "application/json"), (exp2, "csv", "text/csv")]:
        col.download_button(
            f"Exporter en {fmt.upper()}",
            data=api_get(f"/documents/{doc['id']}/export", format=fmt).content,
            file_name=f"{stem}.{fmt}", mime=mime, key=f"{key}_{doc['id']}_dl_{fmt}",
            icon=":material/download:",
        )


def render_classification(doc: dict) -> None:
    st.subheader("Type de document")
    c1, c2, c3 = st.columns(3)
    c1.metric("Catégorie", CATEGORY_LABELS.get(doc["category"], doc["category"] or "—"))
    c2.metric(":material/psychology: Confiance de l'IA", pct(doc["category_confidence"], 100))
    c3.metric(":material/bolt: Méthode", METHOD_LABELS.get(doc["classification_method"], "—"))
    if doc["category_reason"]:
        st.info(doc["category_reason"], icon=":material/lightbulb:")
    if doc["classification_method"] == "keywords_fallback":
        st.warning("L'IA était indisponible : classement fait par mots-clés.", icon=":material/wifi_off:")


def render_reading(doc: dict) -> None:
    st.subheader("Lecture du document")
    confidence = doc["ocr_confidence"]
    col1, col2, col3, col4 = st.columns(4)
    col1.metric(":material/description: Pages", doc["page_count"])
    col2.metric(":material/manage_search: Méthode", doc["extraction_method"])
    col3.metric(":material/timer: Temps total", f"{(doc['processing_time_ms'] or 0) / 1000:.1f} s")
    col4.metric(":material/verified: Confiance OCR", pct(confidence))
    if doc["status"] == "empty":
        st.warning("Aucun texte n'a été trouvé dans ce document.", icon=":material/search_off:")
    elif confidence is not None and confidence < 60:
        st.warning("Confiance OCR faible : le texte peut contenir des erreurs. Vérifiez la qualité du scan.",
                   icon=":material/warning:")


# ---------- Barre latérale ----------
with st.sidebar:
    st.markdown('<div class="brand">DocuMind AI</div>', unsafe_allow_html=True)
    st.markdown('<div class="brand-sub">Numérisation et analyse intelligente de documents</div>',
                unsafe_allow_html=True)
    if api_is_up():
        st.success("API connectée", icon=":material/favorite:")
    else:
        st.error("API injoignable. Lancez : uvicorn app.main:app --reload", icon=":material/cloud_off:")
        st.stop()
    apply_catalog(load_catalog())

if not auth_token():
    render_login()
    st.stop()

USER = st.session_state["auth_user"]
ROLE = USER["role"]
CAN_EDIT = ROLE in ("admin", "utilisateur")      # le lecteur consulte sans rien modifier
IS_ADMIN = ROLE == "admin"

with st.sidebar:
    st.markdown(f":material/account_circle: **{USER.get('full_name') or USER['username']}**  \n"
                f"{ROLE_LABELS.get(ROLE, ROLE)}")
    if st.button("Se déconnecter", icon=":material/logout:", key="logout"):
        logout("Vous êtes déconnecté.")
    with st.expander("Changer mon mot de passe", icon=":material/key:"):
        with st.form("password_form", clear_on_submit=True):
            current_pw = st.text_input("Mot de passe actuel", type="password")
            new_pw = st.text_input("Nouveau mot de passe", type="password")
            confirm_pw = st.text_input("Confirmer", type="password")
            change = st.form_submit_button("Changer", icon=":material/check:")
        if change:
            if new_pw != confirm_pw:
                st.error("Les deux mots de passe ne correspondent pas.")
            else:
                response = http.post(f"{API_URL}/auth/password", timeout=15,
                                     json={"current_password": current_pw, "new_password": new_pw})
                if response.status_code == 204:
                    logout("Mot de passe changé : reconnectez-vous avec le nouveau.")
                st.error(error_detail(response))

TABS = ([("upload", ":material/upload_file: Importer")] if CAN_EDIT else []) + [
    ("history", ":material/history: Historique"), ("export", ":material/download: Export"),
    ("dashboard", ":material/monitoring: Tableau de bord"), ("chat", ":material/forum: Assistant"),
] + ([("admin", ":material/admin_panel_settings: Administration")] if IS_ADMIN else [])
_tabs = dict(zip([k for k, _ in TABS], st.tabs([label for _, label in TABS])))
tab_upload, tab_history, tab_export = _tabs.get("upload"), _tabs["history"], _tabs["export"]
tab_dashboard, tab_chat, tab_admin = _tabs["dashboard"], _tabs["chat"], _tabs.get("admin")

# ---------- Onglet Importer ----------
if tab_upload is not None:
    with tab_upload:
        render_hero()
        st.header("Importer un document")
        uploaded_files = st.file_uploader("Déposez un ou plusieurs PDF ou images (scan, photo)", type=ACCEPTED_TYPES,
                                          accept_multiple_files=True)
        count = len(uploaded_files or [])
        label = "Analyser le document" if count <= 1 else f"Analyser les {count} documents"

        if uploaded_files and st.button(label, type="primary", icon=":material/auto_awesome:"):
            scan = st.empty()
            scan.markdown(SCAN_HTML, unsafe_allow_html=True)
            progress = st.progress(0.0, text="Analyse en cours...")
            results = []
            for i, file in enumerate(uploaded_files, 1):
                progress.progress((i - 1) / count, text=f"Analyse de {file.name} ({i}/{count})...")
                try:
                    response = http.post(f"{API_URL}/documents",
                                             files={"file": (file.name, file.getvalue(), file.type)}, timeout=300)
                except requests.RequestException as exc:
                    results.append({"filename": file.name, "error": str(exc)})
                    continue
                if response.status_code == 201:
                    results.append(response.json())
                else:
                    results.append({"filename": file.name, "error": error_detail(response)})
            progress.empty()
            scan.empty()
            if count == 1:
                st.session_state.pop("batch_results", None)
                if "id" in results[0]:
                    st.session_state["upload_doc"] = results[0]
                else:
                    st.session_state.pop("upload_doc", None)
                    st.error(results[0]["error"], icon=":material/error:")
            else:
                st.session_state.pop("upload_doc", None)
                st.session_state["batch_results"] = results

        batch = st.session_state.get("batch_results")
        if batch:
            analysed = [r for r in batch if "id" in r]

            def needs_review(d):
                failed = any(not c["ok"] for c in (d.get("field_checks") or []))
                return failed or d.get("status") in ("extraction_failed", "empty") or (d.get("category_confidence") or 0) < 0.7

            to_review = [d for d in analysed if needs_review(d)]
            times = [d["processing_time_ms"] / 1000 for d in analysed if d.get("processing_time_ms")]
            st.success(f"Lot terminé : {len(analysed)} document(s) analysé(s) sur {len(batch)}", icon=":material/task_alt:")
            m1, m2, m3, m4 = st.columns(4)
            m1.metric(":material/description: Documents", len(batch))
            m2.metric(":material/check_circle: Analysés", len(analysed))
            m3.metric(":material/warning: À vérifier", len(to_review))
            m4.metric(":material/timer: Temps moyen", f"{sum(times) / len(times):.1f} s" if times else "—")

            rows = []
            for r in batch:
                if "id" not in r:
                    rows.append({"N°": None, "Fichier": r["filename"], "Catégorie": "—", "Confiance": None,
                                 "Contrôles": "—", "Statut": f"Erreur : {r['error'][:80]}"})
                    continue
                checks = r.get("field_checks") or []
                failed = sum(not c["ok"] for c in checks)
                rows.append({
                    "N°": r["id"], "Fichier": r["filename"],
                    "Catégorie": CATEGORY_PLAIN.get(r.get("category"), r.get("category") or "—"),
                    "Confiance": (r.get("category_confidence") or 0) * 100,
                    "Contrôles": (f"{failed} en échec" if failed else "OK") if checks else "—",
                    "Statut": (f"Doublon de #{r['duplicate_of']} — " if r.get("duplicate_of")
                               else "À vérifier — " if needs_review(r) else "") + STATUS_LABELS.get(r["status"], r["status"]),
                })
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                         column_config={"Confiance": st.column_config.NumberColumn(format="%.0f %%")})
            copies = [r for r in analysed if r.get("duplicate_of")]
            if copies:
                st.caption(f":material/content_copy: {len(copies)} doublon(s) : fichier(s) déjà importé(s), "
                           "analyse réutilisée sans appel à l'IA.")

            if analysed:
                order = to_review + [d for d in analysed if d not in to_review]   # les documents à vérifier d'abord
                chosen_id = st.selectbox(
                    "Vérifier un document du lot", [d["id"] for d in order],
                    format_func=lambda i: next(f"#{d['id']} — {d['filename']}" + (" ⚠" if d in to_review else "")
                                               for d in order if d["id"] == i),
                    key="batch_choice")
                key = f"batch_{chosen_id}"
                chosen = st.session_state.get(f"{key}_doc") or next(d for d in analysed if d["id"] == chosen_id)
                render_classification(chosen)
                render_fields_editor(chosen, key=key)

        doc = st.session_state.get("upload_doc")
        if doc:
            st.success(f"Document #{doc['id']} analysé : {doc['filename']}", icon=":material/check_circle:")
            if doc.get("duplicate_of"):
                st.warning(f"Ce fichier a déjà été importé (document #{doc['duplicate_of']}) : l'analyse existante "
                           "a été réutilisée sans nouvel appel à l'IA, et l'assistant l'ignore.", icon=":material/content_copy:")
                if st.button("Supprimer ce doublon", icon=":material/delete:", key=f"del_dup_{doc['id']}"):
                    http.delete(f"{API_URL}/documents/{doc['id']}", timeout=30)
                    st.session_state.pop("upload_doc", None)
                    st.rerun()
            render_classification(doc)
            st.subheader("Informations extraites")
            render_fields_editor(doc, key="upload")
            render_reading(doc)
            with st.expander("Texte extrait"):
                st.text_area("Texte extrait", doc["extracted_text"] or "", height=300,
                             key=f"upload_text_{doc['id']}", label_visibility="collapsed")

# ---------- Onglet Historique ----------
with tab_history:
    st.header("Historique des traitements")
    docs = api_get("/documents").json()

    if not docs:
        st.info("Aucun document traité pour l'instant", icon=":material/inbox:")
    else:
        dups = [d for d in docs if d.get("duplicate_of")]
        others = [d for d in docs if d["category"] == "autre" and d["status"] != "validated" and not d.get("duplicate_of")]
        if CAN_EDIT and (dups or others):
            tool1, tool2 = st.columns(2)
            if dups:
                tool1.warning(f"{len(dups)} doublon(s) détecté(s) : "
                              + ", ".join(f"#{d['id']} = #{d['duplicate_of']}" for d in dups[:8]),
                              icon=":material/content_copy:")
                if tool1.button(f"Supprimer les doublons ({len(dups)})", icon=":material/delete:", key="hist_del_dups"):
                    for d in dups:
                        http.delete(f"{API_URL}/documents/{d['id']}", timeout=30)
                    st.session_state["hist_msg"] = f"{len(dups)} doublon(s) supprimé(s)"
                    st.rerun()
            if others:
                tool2.info(f"{len(others)} document(s) classé(s) « Autre » : l'IA peut les reclasser "
                           "parmi les 32 catégories.", icon=":material/category:")
                if tool2.button("Reclasser les documents « Autre »", icon=":material/auto_awesome:", key="hist_reclassify"):
                    with st.spinner("Reclassement en cours..."):
                        report = http.post(f"{API_URL}/documents/reclassify-others", params={"limit": 50}, timeout=900)
                    if report.ok:
                        for k in [k for k in st.session_state if k.startswith("hist_") and k.endswith("_doc")]:
                            del st.session_state[k]
                        st.session_state["hist_msg"] = f"{len(report.json()['changed'])} document(s) reclassé(s)"
                        st.rerun()
                    tool2.error(error_detail(report), icon=":material/error:")
        if st.session_state.get("hist_msg"):
            st.toast(st.session_state.pop("hist_msg"), icon=":material/check_circle:")
        df = pd.DataFrame(docs)
        df["status"] = df["status"].map(STATUS_LABELS).fillna(df["status"])
        df["category"] = df["category"].map(CATEGORY_PLAIN).fillna("—")
        df["classification_method"] = df["classification_method"].map(METHOD_LABELS).fillna("—")
        df["category_confidence"] = df["category_confidence"] * 100
        df["processing_time_ms"] = df["processing_time_ms"] / 1000
        df["created_at"] = (
            pd.to_datetime(df["created_at"], utc=True)
            .dt.tz_convert("Africa/Casablanca")
            .dt.strftime("%d/%m/%Y %H:%M")
        )
        st.dataframe(
            df[["id", "filename", "category", "category_confidence", "classification_method",
                "extraction_method", "ocr_confidence", "status", "duplicate_of", "processing_time_ms", "created_at"]],
            hide_index=True,
            width="stretch",
            column_config={
                "id": "N°",
                "filename": "Fichier",
                "category": "Catégorie",
                "category_confidence": st.column_config.NumberColumn("Confiance IA", format="%.0f %%"),
                "classification_method": "Classé par",
                "extraction_method": "Lecture",
                "ocr_confidence": st.column_config.NumberColumn("Confiance OCR", format="%.1f %%"),
                "status": "Statut",
                "duplicate_of": st.column_config.NumberColumn("Doublon de", format="#%d"),
                "processing_time_ms": st.column_config.NumberColumn("Temps (s)", format="%.1f"),
                "created_at": "Date",
            },
        )

        selected_id = st.selectbox(
            "Voir et corriger un document",
            df["id"],
            format_func=lambda i: f"#{i} — {df.loc[df['id'] == i, 'filename'].iloc[0]}",
        )
        key = f"hist_{selected_id}"
        selected = st.session_state.get(f"{key}_doc") or next(d for d in docs if d["id"] == selected_id)
        if selected["category_reason"]:
            st.info(selected["category_reason"], icon=":material/lightbulb:")
        render_fields_editor(selected, key=key)

        corrections = api_get(f"/documents/{selected_id}/corrections").json()
        if corrections:
            with st.expander(f"Historique des corrections ({len(corrections)})"):
                st.dataframe(pd.DataFrame(corrections), hide_index=True, width="stretch")
        with st.expander("Texte extrait"):
            st.text_area("Texte extrait", selected["extracted_text"] or "", height=300,
                         key=f"history_text_{selected_id}", label_visibility="collapsed")

# ---------- Onglet Export ----------
with tab_export:
    st.header("Exporter les données")
    st.caption("Un fichier par type de document : une ligne par document, une colonne par champ.")
    category = st.selectbox("Type de document", list(FIELD_LABELS), format_func=lambda c: CATEGORY_PLAIN[c])
    preview = api_get("/documents/export", category=category, format="json").json()
    if not preview:
        st.info("Aucun document de ce type pour l'instant.", icon=":material/inbox:")
    else:
        st.dataframe(pd.DataFrame(preview), hide_index=True, width="stretch")
        c1, c2 = st.columns(2)
        for col, fmt, mime in [(c1, "csv", "text/csv"), (c2, "json", "application/json")]:
            col.download_button(
                f"Télécharger en {fmt.upper()}",
                data=api_get("/documents/export", category=category, format=fmt).content,
                file_name=f"documind_{category}s.{fmt}", mime=mime, key=f"export_all_{fmt}",
                icon=":material/download:",
            )

# ---------- Onglet Tableau de bord ----------
with tab_dashboard:
    st.header("Tableau de bord")
    render_dashboard(api_get("/stats").json(), CATEGORY_PLAIN)


# ---------- Onglet Assistant (questions sur les documents) ----------
def render_message(message: dict) -> None:
    avatar = ":material/person:" if message["role"] == "user" else ":material/smart_toy:"
    with st.chat_message(message["role"], avatar=avatar):
        st.markdown(message["content"].replace("$", "\\$"))
        if message.get("mode") == "sql":
            st.caption(":material/database: Réponse calculée sur toute la base de données")
        elif message.get("mode") == "rag":
            st.caption(":material/auto_awesome: Réponse rédigée par l'IA à partir des extraits cités")
        if message.get("sources"):
            with st.expander(f"Sources ({len(message['sources'])})", icon=":material/description:"):
                for source in message["sources"]:
                    st.markdown(f"**#{source['document_id']} — {source['filename']}** · "
                                f"{CATEGORY_PLAIN.get(source['category'], source['category'])}")
                    st.caption(source["excerpt"])


with tab_chat:
    st.header("Assistant documentaire")
    st.caption("Posez une question sur vos documents : l'IA répond à partir de leur contenu et cite ses sources.")

    status = api_get("/chat/status").json()
    info_col, button_col = st.columns([3, 1])
    info_col.caption(f":material/database: {status['indexed']} document(s) indexé(s) sur {status['documents']}")
    if CAN_EDIT and status["indexed"] < status["documents"]:
        if button_col.button("Indexer les documents", icon=":material/sync:", key="chat_reindex"):
            with st.spinner("Indexation des documents..."):
                report = http.post(f"{API_URL}/chat/reindex", timeout=600)
            if report.ok:
                result = report.json()
                st.toast(f"{len(result['indexed'])} document(s) indexé(s)", icon=":material/check_circle:")
                st.rerun()
            st.error(error_detail(report), icon=":material/error:")

    history = st.session_state.setdefault("chat_history", [])
    if history and st.button("Nouvelle conversation", icon=":material/restart_alt:", key="chat_clear"):
        history.clear()
        st.rerun()
    for message in history:
        render_message(message)

    question = st.chat_input("Ex. : Quel est le total TTC des factures ? Quels documents concernent EMSI Marrakech ?")
    if question:
        history.append({"role": "user", "content": question})
        with st.spinner("Recherche dans les documents..."):
            past = [{"role": m["role"], "content": m["content"]} for m in history[:-1]][-6:]
            response = http.post(f"{API_URL}/chat", json={"question": question, "history": past}, timeout=120)
        if response.ok:
            body = response.json()
            history.append({"role": "assistant", "content": body["answer"], "sources": body["sources"],
                            "mode": body.get("mode")})
        else:
            history.append({"role": "assistant", "content": f"⚠️ {error_detail(response)}"})
        st.rerun()


# ---------- Onglet Administration (administrateur seulement) ----------
if tab_admin is not None:
    with tab_admin:
        st.header("Administration")
        users = api_get("/users").json()
        st.subheader("Comptes")
        accounts = pd.DataFrame(users)
        accounts["role"] = accounts["role"].map(ROLE_LABELS).fillna(accounts["role"])
        accounts["full_name"] = accounts["full_name"].fillna("—")
        for col in ("last_login_at", "created_at"):
            accounts[col] = (pd.to_datetime(accounts[col], utc=True).dt.tz_convert("Africa/Casablanca")
                             .dt.strftime("%d/%m/%Y %H:%M"))
        st.dataframe(
            accounts[["id", "username", "full_name", "role", "is_active", "last_login_at", "created_at"]],
            hide_index=True, width="stretch",
            column_config={"id": "N°", "username": "Identifiant", "full_name": "Nom", "role": "Rôle",
                           "is_active": st.column_config.CheckboxColumn("Actif"),
                           "last_login_at": "Dernière connexion", "created_at": "Créé le"},
        )
        if st.session_state.get("admin_msg"):
            st.toast(st.session_state.pop("admin_msg"), icon=":material/check_circle:")

        create_col, edit_col = st.columns(2, gap="large")
        with create_col, st.form("create_user_form", clear_on_submit=True):
            st.markdown("**Créer un compte**")
            new_username = st.text_input("Nom d'utilisateur", help="3 à 50 caractères : lettres, chiffres, . _ -")
            new_name = st.text_input("Nom complet")
            new_role = st.selectbox("Rôle", ["utilisateur", "lecteur", "admin", "service"], format_func=ROLE_LABELS.get)
            new_password = st.text_input("Mot de passe provisoire", type="password",
                                         help="8 caractères minimum, lettres et chiffres. "
                                              "Inutile pour un compte « service » (n8n).")
            create = st.form_submit_button("Créer le compte", type="primary", icon=":material/person_add:")
        if create:
            if new_role == "service" and not new_password:
                import secrets
                new_password = "Svc-" + secrets.token_urlsafe(24)   # jamais utilisé : n8n se connecte par clé
            response = http.post(f"{API_URL}/users", timeout=15, json={
                "username": new_username.strip(), "full_name": new_name.strip() or None,
                "role": new_role, "password": new_password})
            if response.status_code == 201:
                st.session_state["admin_msg"] = f"Compte « {new_username.strip().lower()} » créé"
                st.rerun()
            create_col.error(_friendly_error(response), icon=":material/error:")

        with edit_col:
            st.markdown("**Modifier un compte**")
            target = st.selectbox("Compte", users, format_func=lambda u: f"{u['username']} — {ROLE_LABELS.get(u['role'])}",
                                  key="admin_target")
            with st.form("edit_user_form", clear_on_submit=True):
                role_choices = ["utilisateur", "lecteur", "admin", "service"]
                edit_role = st.selectbox("Rôle", role_choices, index=role_choices.index(target["role"]),
                                         format_func=ROLE_LABELS.get)
                edit_active = st.checkbox("Compte actif", value=target["is_active"])
                reset_password = st.text_input("Nouveau mot de passe (laisser vide pour ne pas changer)",
                                               type="password")
                save_user = st.form_submit_button("Enregistrer", icon=":material/save:")
            if save_user:
                payload = {"role": edit_role, "is_active": edit_active}
                if reset_password:
                    payload["password"] = reset_password
                response = http.patch(f"{API_URL}/users/{target['id']}", json=payload, timeout=15)
                if response.ok:
                    st.session_state["admin_msg"] = f"Compte « {target['username']} » mis à jour"
                    st.rerun()
                st.error(_friendly_error(response), icon=":material/error:")

        services = [u for u in users if u["role"] == "service" and u["is_active"]]
        st.subheader("Clé d'API pour n8n")
        if not services:
            st.caption("Créez d'abord un compte de rôle « Service (n8n) ».")
        else:
            service = st.selectbox("Compte de service", services, format_func=lambda u: u["username"], key="api_service")
            st.caption("Générer une nouvelle clé révoque l'ancienne. La clé n'est affichée qu'une seule fois.")
            if st.button("Générer une clé d'API", icon=":material/key:", key="api_generate"):
                response = http.post(f"{API_URL}/users/{service['id']}/api-key", json={"name": "n8n"}, timeout=15)
                if response.status_code == 201:
                    st.session_state["new_api_key"] = response.json()["api_key"]
                else:
                    st.error(error_detail(response), icon=":material/error:")
            if st.session_state.get("new_api_key"):
                st.warning("Copiez cette clé maintenant et collez-la dans n8n (en-tête X-API-Key) : "
                           "elle ne sera plus jamais affichée.", icon=":material/warning:")
                st.code(st.session_state["new_api_key"], language=None)

        st.subheader("Journal d'audit")
        entries = api_get("/audit", limit=300).json()
        if entries:
            journal = pd.DataFrame(entries)
            journal["date"] = (pd.to_datetime(journal["date"], utc=True).dt.tz_convert("Africa/Casablanca")
                               .dt.strftime("%d/%m/%Y %H:%M:%S"))
            journal["details"] = journal["details"].apply(lambda d: ", ".join(f"{k}: {v}" for k, v in d.items())
                                                          if isinstance(d, dict) else "")
            st.dataframe(journal[["date", "utilisateur", "action", "document_id", "details", "ip"]],
                         hide_index=True, width="stretch",
                         column_config={"date": "Date", "utilisateur": "Utilisateur", "action": "Action",
                                        "document_id": st.column_config.NumberColumn("Document", format="#%d"),
                                        "details": "Détails", "ip": "Adresse IP"})
        else:
            st.caption("Aucune entrée pour l'instant.")
