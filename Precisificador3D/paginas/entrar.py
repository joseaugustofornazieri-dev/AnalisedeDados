import time

import streamlit as st

import nucleo

col = st.columns([1, 2, 1])[1]
with col:
    st.title("🔒 Área do vendedor")
    if not nucleo.senha_configurada():
        st.error(
            "Nenhuma senha foi configurada. No Streamlit Cloud, abra **Settings → Secrets** "
            "e adicione a linha `ADMIN_SENHA = \"sua-senha-forte\"`."
        )
        st.stop()

    tentativas = st.session_state.get("tentativas_login", 0)
    with st.form("login"):
        senha = st.text_input("Senha", type="password")
        entrar = st.form_submit_button("Entrar", type="primary", width="stretch")
    if entrar:
        if tentativas >= 5:
            time.sleep(min(2 ** (tentativas - 4), 30))  # freia tentativas repetidas
        if nucleo.conferir_senha(senha):
            st.session_state.vendedor_logado = True
            st.session_state.tentativas_login = 0
            st.rerun()
        else:
            st.session_state.tentativas_login = tentativas + 1
            st.error("Senha incorreta.")
    st.page_link("paginas/loja.py", label="← Voltar para a loja", icon="🛍️")
