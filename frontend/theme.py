import streamlit as st

# Palette « Ciel & Rose » : bleu ciel + rose, avec des documents qui s'envolent en arrière-plan
SKY, PINK, INK = "#0EA5E9", "#EC4899", "#0C2D48"
GRADIENT = "linear-gradient(90deg, #0EA5E9 0%, #8B5CF6 50%, #EC4899 100%)"

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Quicksand:wght@400;500;600;700&family=Pacifico&display=swap');

html, body, .stApp, p, label, li, textarea, input, button {
    font-family: 'Quicksand', sans-serif !important;
}

/* Fond : ciel clair avec un halo rose ; l'application est transparente pour laisser voir le décor */
html, body {
    background:
        radial-gradient(circle at 95% 95%, rgba(236, 72, 153, 0.18) 0, transparent 35%),
        radial-gradient(circle at 5% 0%, rgba(14, 165, 233, 0.22) 0, transparent 40%),
        linear-gradient(180deg, #E0F2FE 0%, #F0F9FF 45%, #FFF7FB 100%) fixed !important;
}
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"], [data-testid="stHeader"] { background: transparent !important; }

/* ----- Documents qui s'envolent : facture, attestation, formulaire ----- */
.sky { position: fixed; inset: 0; z-index: -1; pointer-events: none; overflow: hidden; }
.mini {
    position: absolute; bottom: -120px; width: 58px; height: 76px; padding: 10px 8px;
    background: #FFFFFF; border-radius: 8px; border: 1px solid #BAE6FD;
    box-shadow: 0 10px 22px rgba(14, 165, 233, 0.16); opacity: 0.85;
    animation: rise linear infinite;
}
.mini i { display: block; height: 4px; border-radius: 2px; background: #BAE6FD; margin-bottom: 6px; }
.mini i:first-child { background: #0EA5E9; width: 60%; }
.mini b {   /* total « DH » de la facture */
    position: absolute; left: 8px; right: 8px; bottom: 8px; height: 12px; border-radius: 3px;
    background: #FCE7F3; color: #DB2777; font: 700 8px/12px 'Quicksand', sans-serif; text-align: right; padding-right: 4px;
}
.mini .seal {   /* sceau rose de l'attestation */
    position: absolute; right: 7px; bottom: 7px; width: 18px; height: 18px; border-radius: 50%;
    background: #EC4899; box-shadow: 0 0 0 3px #FBCFE8;
}
.mini .box {   /* cases à cocher du formulaire */
    display: inline-block; width: 7px; height: 7px; border: 1.5px solid #0EA5E9; border-radius: 2px;
    margin: 0 4px 6px 0; vertical-align: middle;
}
.mini .box.on { background: #EC4899; border-color: #EC4899; }
.mini .box + i { display: inline-block; width: 55%; vertical-align: middle; }
.mini.att { border-color: #FBCFE8; }
.d1 { left: 4%;  animation-duration: 26s; animation-delay: -4s; }
.d2 { left: 18%; animation-duration: 32s; animation-delay: -20s; }
.d3 { left: 36%; animation-duration: 29s; animation-delay: -12s; }
.d4 { left: 57%; animation-duration: 35s; animation-delay: -27s; }
.d5 { left: 74%; animation-duration: 27s; animation-delay: -7s; }
.d6 { left: 90%; animation-duration: 31s; animation-delay: -17s; }
@keyframes rise {
    0%   { transform: translateY(0) rotate(-8deg); opacity: 0; }
    10%  { opacity: 0.85; }
    50%  { transform: translateY(-60vh) translateX(24px) rotate(6deg); }
    90%  { opacity: 0.85; }
    100% { transform: translateY(-125vh) translateX(-10px) rotate(-6deg); opacity: 0; }
}

/* Titres en dégradé bleu ciel -> violet -> rose */
h1, h2 {
    background: GRADIENT; -webkit-background-clip: text; background-clip: text;
    color: transparent !important; font-weight: 700 !important;
}
h3, h4, h5 { color: INK !important; font-weight: 700 !important; }

/* Barre latérale : bleu ciel -> rose */
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #38BDF8 0%, #818CF8 55%, #F472B6 100%) !important;
}
[data-testid="stSidebar"] * { color: #FFFFFF; }
.brand {
    font-family: 'Pacifico', cursive; font-size: 1.95rem; white-space: nowrap;
    color: #FFFFFF !important; line-height: 1.3; text-shadow: 0 2px 0 #EC4899, 0 6px 20px rgba(236, 72, 153, 0.55);
}
.brand-sub { color: #F0F9FF !important; font-size: 0.95rem; margin-bottom: 1rem; }
[data-testid="stSidebar"] [data-testid="stAlert"] {
    background: rgba(255, 255, 255, 0.18) !important; border: 1px solid rgba(255, 255, 255, 0.55) !important;
    border-radius: 14px !important; backdrop-filter: blur(4px);
}
[data-testid="stSidebar"] [data-testid="stAlert"] * { color: #FFFFFF !important; }

/* ----- Bandeau d'accueil : un document analysé par une loupe ----- */
.hero {
    position: relative; overflow: hidden; display: flex; align-items: center; gap: 1.6rem;
    background: rgba(255, 255, 255, 0.75); backdrop-filter: blur(10px);
    border: 1px solid #FBCFE8; border-radius: 24px; padding: 1.4rem 1.8rem; margin-bottom: 1.2rem;
    box-shadow: 0 16px 36px rgba(236, 72, 153, 0.14);
}
.hero-text h3 { margin: 0 0 0.35rem; font-size: 1.55rem; }
.hero-text p { margin: 0 0 0.8rem; color: #334155; }
.chip {
    display: inline-block; margin: 0 0.35rem 0.35rem 0; padding: 0.22rem 0.75rem; border-radius: 999px;
    background: #FCE7F3; color: #BE185D; border: 1px solid #FBCFE8; font-size: 0.82rem; font-weight: 600;
    opacity: 0; animation: chipIn 0.5s ease forwards;
}
.chip:nth-child(even) { background: #E0F2FE; color: #0369A1; border-color: #BAE6FD; }
.chip:nth-child(2) { animation-delay: 0.15s; } .chip:nth-child(3) { animation-delay: 0.3s; }
.chip:nth-child(4) { animation-delay: 0.45s; }
@keyframes chipIn { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }

.doc-anim { position: relative; flex: 0 0 120px; height: 140px; }
.doc-sheet {
    position: absolute; left: 10px; top: 0; width: 96px; height: 128px; background: #FFFFFF;
    border-radius: 10px; border: 1px solid #BAE6FD; box-shadow: 0 10px 24px rgba(14, 165, 233, 0.18); padding: 14px 12px;
}
.doc-row { height: 7px; border-radius: 4px; background: #E0F2FE; margin-bottom: 9px; position: relative; overflow: hidden; }
.doc-row::after {   /* surlignage : les champs « détectés » */
    content: ""; position: absolute; inset: 0; background: linear-gradient(90deg, #38BDF8, #EC4899);
    transform: scaleX(0); transform-origin: left; animation: detect 4s ease-in-out infinite;
}
.doc-row:nth-child(2)::after { animation-delay: 0.5s; } .doc-row:nth-child(3)::after { animation-delay: 1s; }
.doc-row:nth-child(4)::after { animation-delay: 1.5s; } .doc-row:nth-child(5)::after { animation-delay: 2s; }
@keyframes detect { 0%, 15% { transform: scaleX(0); } 35%, 75% { transform: scaleX(1); } 95%, 100% { transform: scaleX(0); } }
.lens {
    position: absolute; width: 46px; height: 46px; border: 5px solid #EC4899; border-radius: 50%;
    background: rgba(251, 207, 232, 0.35); left: 50px; top: 10px; animation: lens 4s ease-in-out infinite;
}
.lens::after { content: ""; position: absolute; width: 22px; height: 6px; background: #EC4899;
    border-radius: 3px; right: -18px; bottom: -6px; transform: rotate(45deg); }
@keyframes lens {
    0% { transform: translate(-30px, 0); } 25% { transform: translate(10px, 22px); }
    50% { transform: translate(-24px, 48px); } 75% { transform: translate(12px, 72px); } 100% { transform: translate(-30px, 0); }
}
.badge-ok {
    position: absolute; right: -2px; bottom: 4px; width: 30px; height: 30px; border-radius: 50%;
    background: #10B981; color: #FFFFFF; font-weight: 700; display: flex; align-items: center; justify-content: center;
    box-shadow: 0 6px 14px rgba(16, 185, 129, 0.4); animation: pulse 2s ease-in-out infinite;
}
@keyframes pulse { 0%, 100% { transform: scale(1); } 50% { transform: scale(1.15); } }

/* Boutons pilule bleu ciel -> rose */
.stButton > button, .stDownloadButton > button,
[data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"] {
    background: linear-gradient(90deg, #0EA5E9, #EC4899) !important; color: white !important; border: none !important;
    border-radius: 999px !important; padding: 0.6rem 1.6rem !important; font-weight: 600 !important;
    box-shadow: 0 6px 18px rgba(236, 72, 153, 0.28); transition: transform 0.2s ease, box-shadow 0.2s ease;
}
.stButton > button:hover, .stDownloadButton > button:hover,
[data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"]:hover {
    transform: translateY(-2px) scale(1.02); box-shadow: 0 10px 24px rgba(14, 165, 233, 0.35);
}

/* Zone de dépôt */
[data-testid="stFileUploaderDropzone"] {
    border: 2px dashed #F9A8D4 !important; border-radius: 20px !important; background: rgba(255, 255, 255, 0.88) !important;
}

/* Cartes d'indicateurs en verre dépoli, bord rose */
[data-testid="stMetric"] {
    background: rgba(255, 255, 255, 0.85); backdrop-filter: blur(6px);
    border: 1px solid #FBCFE8; border-left: 5px solid PINK; border-radius: 18px; padding: 1rem 1.2rem;
    box-shadow: 0 8px 24px rgba(14, 165, 233, 0.12); animation: pop 0.45s ease both;
}
[data-testid="stMetricValue"] { color: INK !important; font-weight: 700 !important; }
@keyframes pop { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: none; } }

/* Bandeaux de succès */
[data-testid="stMain"] [data-testid="stAlert"]:has([data-testid="stAlertContentSuccess"]) {
    background: linear-gradient(90deg, #E0F2FE, #FCE7F3) !important; border: 1px solid #F9A8D4 !important; border-radius: 16px !important;
}
[data-testid="stMain"] [data-testid="stAlertContentSuccess"],
[data-testid="stMain"] [data-testid="stAlertContentSuccess"] * { color: #9D174D !important; }

/* Onglets, coins arrondis, tableaux */
[data-baseweb="tab-highlight"] { background: GRADIENT !important; height: 3px !important; }
textarea { border-radius: 16px !important; }
[data-testid="stAlert"] { border-radius: 16px; }
[data-testid="stDataFrame"] { border-radius: 16px; overflow: hidden; box-shadow: 0 8px 24px rgba(14, 165, 233, 0.10); }
[data-testid="stForm"], [data-testid="stExpander"] { background: rgba(255, 255, 255, 0.78); border-radius: 18px; }

/* Animation de scan pendant le traitement */
.scan-wrap { display: flex; flex-direction: column; align-items: center; gap: 1rem; padding: 1.5rem; }
.scan-doc {
    position: relative; width: 180px; height: 230px; background: #FFFFFF; border-radius: 14px;
    padding: 22px 18px; overflow: hidden; border: 1px solid #BAE6FD; box-shadow: 0 12px 30px rgba(14, 165, 233, 0.22);
}
.scan-line { height: 8px; border-radius: 4px; background: #E0F2FE; margin-bottom: 12px; }
.scan-line:nth-child(odd) { background: #FCE7F3; }
.laser {
    position: absolute; left: 0; right: 0; height: 4px; background: GRADIENT;
    box-shadow: 0 0 16px 4px rgba(236, 72, 153, 0.5); animation: scan 1.6s ease-in-out infinite alternate;
}
@keyframes scan { from { top: 6%; } to { top: 94%; } }
.scan-text { color: #DB2777; font-weight: 600; animation: blink 1.2s ease-in-out infinite; }
@keyframes blink { 50% { opacity: 0.4; } }

/* Accessibilité : pas d'animation pour ceux qui l'ont désactivée dans leur système */
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; } }
</style>
""".replace("GRADIENT", GRADIENT).replace("PINK", PINK).replace("INK", INK)

_INVOICE = '<div class="mini inv d{n}"><i></i><i></i><i></i><i style="width:70%"></i><b>DH</b></div>'
_CERT = ('<div class="mini att d{n}"><i></i><i></i><i style="width:80%"></i><i style="width:55%"></i>'
         '<span class="seal"></span></div>')
_FORM = ('<div class="mini frm d{n}"><i></i><span class="box on"></span><i></i><br>'
         '<span class="box"></span><i></i><br><span class="box on"></span><i></i></div>')
SKY_HTML = (
    '<div class="sky">'
    + _INVOICE.format(n=1) + _CERT.format(n=2) + _FORM.format(n=3)
    + _INVOICE.format(n=4) + _FORM.format(n=5) + _CERT.format(n=6)
    + "</div>"
)

HERO_HTML = (
    '<div class="hero">'
    '<div class="doc-anim"><div class="doc-sheet">'
    '<div class="doc-row" style="width:70%"></div><div class="doc-row"></div>'
    '<div class="doc-row" style="width:85%"></div><div class="doc-row" style="width:60%"></div>'
    '<div class="doc-row" style="width:90%"></div>'
    '</div><div class="lens"></div><div class="badge-ok">✓</div></div>'
    '<div class="hero-text">'
    "<h3>Vos documents, lus et compris en quelques secondes</h3>"
    "<p>Déposez une facture, un devis, une fiche de paie, un contrat… parmi 16 types de documents : DocuMind le lit, le classe "
    "et en extrait les informations clés, prêtes à vérifier.</p>"
    '<span class="chip">OCR</span><span class="chip">Classification IA</span>'
    '<span class="chip">Extraction des champs</span><span class="chip">Export CSV / JSON</span>'
    "</div></div>"
)

_widths = [90, 70, 85, 60, 80, 50, 75, 65, 40]
_lines = "".join(f'<div class="scan-line" style="width:{w}%"></div>' for w in _widths)

SCAN_HTML = (
    '<div class="scan-wrap">'
    f'<div class="scan-doc">{_lines}<div class="laser"></div></div>'
    '<div class="scan-text">Analyse du document en cours…</div>'
    '</div>'
)


def apply_theme():
    """Injecte le style et le décor (documents qui s'envolent en arrière-plan)."""
    st.markdown(CSS + SKY_HTML, unsafe_allow_html=True)


def render_hero():
    """Bandeau d'accueil animé : un document analysé par une loupe."""
    st.markdown(HERO_HTML, unsafe_allow_html=True)
