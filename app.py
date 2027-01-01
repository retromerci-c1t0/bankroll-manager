import io
import re
from datetime import date
import pandas as pd
import streamlit as st
from supabase import create_client, ClientOptions

st.set_page_config(page_title="Bankroll Manager", page_icon="📈", layout="centered")

st.markdown("""
<style>
.stApp { background-color: #0f172a; color: #f8fafc !important; }
[data-testid="stHeader"] { background: transparent !important; }
h1, h2, h3 { color: #ffffff !important; }
label, p, span, div[data-testid="stCaptionContainer"] { color: #f1f5f9 !important; }
div[data-testid="stVerticalBlockBorderWrapper"], div[data-testid="stForm"] {
    background-color: rgba(30, 41, 59, 0.85) !important;
    border: 1px solid rgba(148, 163, 184, 0.25) !important;
    border-radius: 12px !important;
    padding: 1rem;
}
.stButton > button { height: 3.1em; font-weight: 600; border-radius: 10px; }
</style>
""", unsafe_allow_html=True)

@st.cache_resource
def init_supabase():
    opts = ClientOptions(schema="bankroll")
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"], options=opts)

supabase = init_supabase()

if "user_bk" not in st.session_state:
    st.session_state.user_bk = None

if not st.session_state.user_bk:
    st.title("📈 Bankroll Manager")
    with st.form("login_bk"):
        u_in = st.text_input("Username").strip().lower()
        p_in = st.text_input("PIN (4 cifre)", type="password", max_chars=4).strip()
        if st.form_submit_button("ENTRA", type="primary", use_container_width=True):
            res = supabase.table("utenti").select("*").eq("username", u_in).eq("attivo", True).execute()
            if res.data and str(res.data[0]["pin"]).strip() == p_in:
                st.session_state.user_bk = res.data[0]
                st.rerun()
            else:
                st.error("Credenziali non valide.")
    st.stop()

user = st.session_state.user_bk
uid = user["id"]
def calcola_metriche():
    mov = supabase.table("movimenti_cassa").select("*").eq("utente_id", uid).execute().data
    gio = supabase.table("registro_giocate").select("*").eq("utente_id", uid).order("id", desc=True).execute().data

    depositi = sum(float(m["importo"]) for m in mov if m["tipo"] == "DEPOSITO")
    prelievi = sum(float(m["importo"]) for m in mov if m["tipo"] == "PRELIEVO")
    cassa_base = float(user["cassa_iniziale"]) + depositi - prelievi

    reali = [g for g in gio if g["modalita"] == "REALE"]
    chiuse = [g for g in reali if g["stato"] != "IN_CORSO"]
    in_corso = [g for g in reali if g["stato"] == "IN_CORSO"]

    profitto_reale = sum(float(g["profitto_netto"]) for g in chiuse)
    esposizione = sum(float(g["stake"]) for g in in_corso)
    plafond_totale = cassa_base + profitto_reale
    cassa_liquida = plafond_totale - esposizione

    hwm = float(user["high_water_mark"])
    if plafond_totale > hwm:
        hwm = plafond_totale
        res = supabase.table("utenti").update({"high_water_mark": hwm}).eq("id", uid).execute()
        if res.data:
            st.session_state.user_bk = res.data[0]

    stake_consigliato = (
        float(user["stake_fisso"])
        if user["fase"] == "MONITORAGGIO"
        else round(hwm / int(user["divisore"]), 2)
    )
    return {
        "giocate": gio,
        "reali": reali,
        "chiuse": chiuse,
        "in_corso": in_corso,
        "plafond": plafond_totale,
        "liquida": cassa_liquida,
        "esposizione": esposizione,
        "profitto": profitto_reale,
        "hwm": hwm,
        "stake": stake_consigliato,
    }

def estrai_schedine_da_testo(testo):
    puntate = re.findall(r"Puntata totale:\s*([\d,.]+)", testo)
    vincite = re.findall(r"Vincita potenziale:\s*([\d,.]+)", testo)
    risultati = []
    for p_str, v_str in zip(puntate, vincite):
        p = float(p_str.replace(",", "."))
        v = float(v_str.replace(",", "."))
        if p > 0:
            risultati.append({"stake": round(p, 2), "quota": round(v / p, 2)})
    return risultati
m = calcola_metriche()
st.caption(f"👤 **{user['username']}** | Fase: **{user['fase']}** | Record Plafond: **€ {m['hwm']:.2f}** | Stake: **€ {m['stake']:.2f}**")

tab1, tab2, tab3, tab4 = st.tabs(["📊 Cruscotto", "➕ Nuove Giocate", "📋 Esiti", "🏦 Cassa & Setup"])

with tab1:
    c1, c2, c3 = st.columns(3)
    c1.metric("Plafond Totale", f"€ {m['plafond']:.2f}")
    c2.metric("Cassa Liquida", f"€ {m['liquida']:.2f}")
    c3.metric("In Corso (Esp.)", f"€ {m['esposizione']:.2f}")

    colpi_disp = int(m["liquida"] // m["stake"]) if m["stake"] > 0 else 0
    st.info(f"🎯 Con la cassa liquida attuale (**€ {m['liquida']:.2f}**) e stake **€ {m['stake']:.2f}**, hai **{colpi_disp} colpi** residui.")

    st.divider()
    filtro_mod = st.radio("Mostra statistiche per:", ["REALE", "TUTTE (Reale + Carta)"], horizontal=True)
    base_stat = [g for g in m["giocate"] if g["stato"] != "IN_CORSO" and (filtro_mod != "REALE" or g["modalita"] == "REALE")]

    if base_stat:
        tot_g = len(base_stat)
        vinte = sum(1 for g in base_stat if g["stato"] in ("VINTA", "CASHOUT") and float(g["profitto_netto"]) > 0)
        win_rate = (vinte / tot_g) * 100
        tot_puntato = sum(float(g["stake"]) for g in base_stat)
        tot_prof = sum(float(g["profitto_netto"]) for g in base_stat)
        roi = (tot_prof / tot_puntato * 100) if tot_puntato > 0 else 0.0
        q_media = sum(float(g["quota"]) for g in base_stat) / tot_g

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Profitto", f"€ {tot_prof:+.2f}")
        k2.metric("Win Rate", f"{win_rate:.1f}%")
        k3.metric("ROI", f"{roi:+.1f}%")
        k4.metric("Quota Media", f"{q_media:.2f}")

        st.subheader("📈 Andamento Plafond")
        crono = list(reversed(base_stat))
        cassa_prog = float(user["cassa_iniziale"])
        curva = [cassa_prog]
        for g in crono:
            cassa_prog = round(cassa_prog + float(g["profitto_netto"]), 2)
            curva.append(cassa_prog)
        st.line_chart(pd.DataFrame({"Plafond (€)": curva}))

        st.subheader("🧾 Ultime 15 Giocate Chiuse")
        icone = {"VINTA": "✅", "PERSA": "❌", "CASHOUT": "💰", "RIMBORSATA": "🔄"}
        for g in base_stat[:15]:
            ico = icone.get(g["stato"], "•")
            st.caption(f"{ico} **{g['data']}** • {g['descrizione']} (Q. {g['quota']}) -> **{float(g['profitto_netto']):+.2f} €**")
    else:
        st.info("Nessuna giocata chiusa presente per questa vista. Appena chiudi le prime giocate vedrai qui grafico e statistiche!")

with tab2:
    modo_in = st.radio("Modalità inserimento:", ["Griglia Multi-Quota (fino a 6)", "Incolla Testo Schedine", "Singola Dettagliata"], horizontal=True)
    data_ev = st.date_input("Data Evento", value=date.today(), format="DD/MM/YYYY")
    tipo_giocata = st.selectbox("Contabilità", ["REALE", "PAPER / TEST"])

    if modo_in == "Griglia Multi-Quota (fino a 6)":
        st.caption(f"Stake consigliato precompilato: **€ {m['stake']:.2f}** a segnale")
        with st.form("form_multi"):
            righe = []
            for i in range(1, 7):
                ca, cb, cc = st.columns([2, 2, 3])
                q_val = ca.number_input(f"Quota #{i}", min_value=0.0, value=0.0, step=0.05, key=f"mq_{i}")
                s_val = cb.number_input(f"Stake #{i}", min_value=0.0, value=float(m["stake"]), step=0.5, key=f"ms_{i}")
                d_val = cc.text_input(f"Nota #{i}", placeholder=f"Segnale {i}", key=f"md_{i}")
                righe.append((q_val, s_val, d_val))
            if st.form_submit_button("💾 REGISTRA TUTTE LE GIOCATE", type="primary", use_container_width=True):
                ins = [
                    {
                        "utente_id": uid, "data": str(data_ev), "modalita": tipo_giocata,
                        "descrizione": d or f"Segnale #{idx+1}", "quota": float(q), "stake": float(s), "stato": "IN_CORSO"
                    }
                    for idx, (q, s, d) in enumerate(righe) if q > 1.0 and s > 0
                ]
                if ins:
                    supabase.table("registro_giocate").insert(ins).execute()
                    st.success(f"✅ Registrate {len(ins)} giocate!")
                    st.rerun()
                else:
                    st.warning("Inserisci almeno una quota maggiore di 1.00.")

    elif modo_in == "Incolla Testo Schedine":
        testo_raw = st.text_area("Incolla qui il testo copiato dal bookmaker", height=150)
        if st.button("✨ ESTRAI E SALVA SCHEDINE", type="primary", use_container_width=True):
            estratte = estrai_schedine_da_testo(testo_raw)
            if estratte:
                ins = [
                    {
                        "utente_id": uid, "data": str(data_ev), "modalita": tipo_giocata,
                        "descrizione": f"Importata #{i+1}", "quota": item["quota"], "stake": item["stake"], "stato": "IN_CORSO"
                    }
                    for i, item in enumerate(estratte)
                ]
                supabase.table("registro_giocate").insert(ins).execute()
                st.success(f"✅ Estratte e salvate {len(ins)} giocate!")
                st.rerun()
            else:
                st.error("Nessuna coppia 'Puntata totale / Vincita potenziale' riconosciuta nel testo.")

    else:
        with st.form("form_singola"):
            desc_s = st.text_input("Descrizione / Match")
            q_s = st.number_input("Quota", min_value=1.01, value=3.00, step=0.05)
            s_s = st.number_input("Stake (€)", min_value=0.10, value=float(m["stake"]), step=0.50)
            if st.form_submit_button("💾 SALVA SINGOLA", type="primary", use_container_width=True):
                supabase.table("registro_giocate").insert({
                    "utente_id": uid, "data": str(data_ev), "modalita": tipo_giocata,
                    "descrizione": desc_s or "Singola", "quota": float(q_s), "stake": float(s_s), "stato": "IN_CORSO"
                }).execute()
                st.success("✅ Giocata salvata!")
                st.rerun()
with tab3:
    st.subheader("⏳ Giocate in Corso")
    if not m["in_corso"]:
        st.info("Nessuna giocata in attesa di esito.")
    for g in m["in_corso"]:
        with st.container(border=True):
            st.markdown(f"**{g['data']}** • {g['descrizione']} | Quota: **{g['quota']}** | Puntata: **€ {g['stake']:.2f}**")
            b1, b2, b3, b4 = st.columns(4)
            if b1.button("✅ Vinta", key=f"win_{g['id']}", use_container_width=True):
                inc = round(float(g["stake"]) * float(g["quota"]), 2)
                prof = round(inc - float(g["stake"]), 2)
                supabase.table("registro_giocate").update({"stato": "VINTA", "incasso": inc, "profitto_netto": prof}).eq("id", g["id"]).execute()
                st.rerun()
            if b2.button("❌ Persa", key=f"lose_{g['id']}", use_container_width=True):
                prof = round(-float(g["stake"]), 2)
                supabase.table("registro_giocate").update({"stato": "PERSA", "incasso": 0.0, "profitto_netto": prof}).eq("id", g["id"]).execute()
                st.rerun()
            if b3.button("🔄 Rimborso", key=f"void_{g['id']}", use_container_width=True):
                supabase.table("registro_giocate").update({"stato": "RIMBORSATA", "incasso": float(g["stake"]), "profitto_netto": 0.0}).eq("id", g["id"]).execute()
                st.rerun()
            if b4.button("🗑️ Elimina", key=f"del_{g['id']}", use_container_width=True):
                supabase.table("registro_giocate").delete().eq("id", g["id"]).execute()
                st.rerun()

            co_col1, co_col2 = st.columns([2, 1])
            co_val = co_col1.number_input("Importo Cash Out (€)", min_value=0.01, value=round(float(g["stake"]) * 0.8, 2), step=0.10, key=f"co_v_{g['id']}")
            if co_col2.button("💰 Cash Out", key=f"co_b_{g['id']}", use_container_width=True):
                prof = round(float(co_val) - float(g["stake"]), 2)
                supabase.table("registro_giocate").update({"stato": "CASHOUT", "incasso": float(co_val), "profitto_netto": prof}).eq("id", g["id"]).execute()
                st.rerun()


with tab4:
    st.subheader("⚙️ Strategia & Money Management")
    nuova_fase = st.selectbox("Fase Operativa", ["MONITORAGGIO", "PROGRESSIONE"], index=0 if user["fase"] == "MONITORAGGIO" else 1)
    nuovo_stake_f = st.number_input("Stake Fisso Monitoraggio (€)", min_value=0.10, value=float(user["stake_fisso"]), step=0.50)
    nuovo_div = st.number_input("Divisore High-Water Mark (es. 10 o 12)", min_value=2, max_value=50, value=int(user["divisore"]), step=1)
    if st.button("💾 SALVA IMPOSTAZIONI", type="primary", use_container_width=True):
        res = supabase.table("utenti").update({"fase": nuova_fase, "stake_fisso": nuovo_stake_f, "divisore": int(nuovo_div)}).eq("id", uid).execute()
        if res.data:
            st.session_state.user_bk = res.data[0]
            st.success("Impostazioni aggiornate!")
            st.rerun()

    st.divider()
    st.subheader("🏦 Movimenti Cassa (Depositi / Prelievi)")
    with st.form("form_cassa", clear_on_submit=True):
        t_mov = st.selectbox("Operazione", ["DEPOSITO", "PRELIEVO"])
        imp_mov = st.number_input("Importo (€)", min_value=1.0, value=10.0, step=5.0)
        nota_mov = st.text_input("Nota")
        if st.form_submit_button("REGISTRA MOVIMENTO", use_container_width=True):
            supabase.table("movimenti_cassa").insert({"utente_id": uid, "tipo": t_mov, "importo": float(imp_mov), "nota": nota_mov}).execute()
            if t_mov == "PRELIEVO":
                nuovo_hwm = max(1.0, round(m["plafond"] - float(imp_mov), 2))
                res = supabase.table("utenti").update({"high_water_mark": nuovo_hwm}).eq("id", uid).execute()
                if res.data:
                    st.session_state.user_bk = res.data[0]
            st.success("Movimento registrato!")
            st.rerun()

    if m["giocate"]:
        df_exp = pd.DataFrame(m["giocate"])
        csv_data = df_exp.to_csv(index=False).encode("utf-8")
        st.download_button("📥 SCARICA STORICO GIOCATE (.CSV)", data=csv_data, file_name="storico_bankroll.csv", mime="text/csv", use_container_width=True)

st.divider()
if st.button("🔒 ESCI", use_container_width=True):
    st.session_state.user_bk = None
    st.rerun()
