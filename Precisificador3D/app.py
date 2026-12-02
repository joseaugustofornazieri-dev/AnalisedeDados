"""Precificador 3D: loja on-line + gestão de vendas.

* Clientes abrem o endereço do app e veem só a loja.
* O vendedor entra pela página /vendedor com a senha definida em ADMIN_SENHA.
"""

import streamlit as st

import nucleo

st.set_page_config(page_title="Loja 3D", page_icon="🖨️", layout="wide")

try:
    nucleo.preparar_banco()
except Exception as erro:  # mostra uma mensagem clara se o Supabase estiver fora do ar ou mal configurado
    st.error(
        "Não foi possível conectar ao banco de dados. Confira o `DATABASE_URL` nos *secrets* "
        "e, no Supabase, se o projeto não está pausado."
    )
    st.caption(f"Detalhe técnico: {type(erro).__name__}: {str(erro)[:300]}")
    st.stop()

loja = st.Page("paginas/loja.py", title="Loja", icon="🛍️", url_path="loja", default=True)
gestao = st.Page("paginas/gestao.py", title="Gestão", icon="🖨️", url_path="gestao")
entrar = st.Page("paginas/entrar.py", title="Área do vendedor", icon="🔒", url_path="vendedor")

if nucleo.eh_vendedor():
    pagina = st.navigation([gestao, loja], position="top")
else:
    pagina = st.navigation([loja, entrar], position="hidden")

pagina.run()
