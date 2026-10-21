import streamlit as st

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Quicksand:wght@400;500;600;700&family=Pacifico&display=swap');

html, body, .stApp, p, label, li, h1, h2, h3, textarea, input, button {
    font-family: 'Quicksand', sans-serif !important;
}

/* Titres en dégradé rose -> lavande */
h1, h2 {
    background: linear-gradient(90deg, #EC4899, #A855F7);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent !important;
    font-weight: 700 !important;
}

/* Barre latérale */
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #FCE7F3 0%, #EDE9FE 100%);
}
.brand {
    font-family: 'Pacifico', cursive;
    font-size: 2.1rem;
    color: #EC4899;
    line-height: 1.2;
}
.brand-sub { color: #9D4D85; font-size: 0.95rem; margin-bottom: 1rem; }

/* Boutons pilule en dégradé */
.stButton > button, .stDownloadButton > button {
    background: linear-gradient(90deg, #EC4899, #A855F7) !important;
    color: white !important;
    border: none !important;
    border-radius: 999px !important;
    padding: 0.6rem 1.6rem !important;
    font-weight: 600 !important;
    box-shadow: 0 6px 18px rgba(236, 72, 153, 0.35);
    transition: transform 0.2s ease, box-shadow 0.2s ease;
}
.stButton > button:hover, .stDownloadButton > button:hover {
    transform: translateY(-2px) scale(1.03);
    box-shadow: 0 10px 24px rgba(168, 85, 247, 0.45);
}

/* Zone de dépôt */
[data-testid="stFileUploaderDropzone"] {
    border: 2px dashed #F9A8D4 !important;
    border-radius: 20px !important;
    background: #FFFFFF !important;
}

/* Indicateurs en cartes qui apparaissent en douceur */
[data-testid="stMetric"] {
    background: #FFFFFF;
    border: 1px solid #FBCFE8;
    border-radius: 20px;
    padding: 1rem 1.2rem;
    box-shadow: 0 8px 24px rgba(236, 72, 153, 0.12);
    animation: pop 0.5s ease both;
}
@keyframes pop {
    from { opacity: 0; transform: translateY(12px) scale(0.97); }
    to   { opacity: 1; transform: none; }
}

/* Bandeaux de succès : rose-lavande au lieu de vert */
[data-testid="stAlert"]:has([data-testid="stAlertContentSuccess"]),
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) {
    background: linear-gradient(90deg, #FCE7F3, #F3E8FF) !important;
    border: 1px solid #F9A8D4 !important;
    border-radius: 16px !important;
}
[data-testid="stAlertContentSuccess"],
[data-testid="stAlertContentSuccess"] * {
    color: #9D174D !important;
}

/* Coins arrondis partout */
textarea { border-radius: 16px !important; }
[data-testid="stAlert"] { border-radius: 16px; }
[data-testid="stDataFrame"] {
    border-radius: 16px;
    overflow: hidden;
    box-shadow: 0 8px 24px rgba(236, 72, 153, 0.10);
}

/* Animation de scan */
.scan-wrap { display: flex; flex-direction: column; align-items: center; gap: 1rem; padding: 1.5rem; }
.scan-doc {
    position: relative; width: 180px; height: 230px; background: #FFFFFF;
    border-radius: 14px; padding: 22px 18px; overflow: hidden;
    box-shadow: 0 10px 30px rgba(236, 72, 153, 0.25);
}
.scan-line { height: 8px; border-radius: 4px; background: #FBCFE8; margin-bottom: 12px; }
.laser {
    position: absolute; left: 0; right: 0; height: 4px;
    background: linear-gradient(90deg, transparent, #EC4899, #A855F7, transparent);
    box-shadow: 0 0 16px 4px rgba(236, 72, 153, 0.6);
    animation: scan 1.6s ease-in-out infinite alternate;
}
@keyframes scan { from { top: 6%; } to { top: 94%; } }
.scan-text { color: #A855F7; font-weight: 600; animation: blink 1.2s ease-in-out infinite; }
@keyframes blink { 50% { opacity: 0.4; } }
</style>
"""

_widths = [90, 70, 85, 60, 80, 50, 75, 65, 40]
_lines = "".join(f'<div class="scan-line" style="width:{w}%"></div>' for w in _widths)

SCAN_HTML = (
    '<div class="scan-wrap">'
    f'<div class="scan-doc">{_lines}<div class="laser"></div></div>'
    '<div class="scan-text">Lecture du document en cours…</div>'
    '</div>'
)


def apply_theme():
    """Injecte le style personnalisé dans la page."""
    st.markdown(CSS, unsafe_allow_html=True)
