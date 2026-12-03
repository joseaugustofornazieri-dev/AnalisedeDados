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

if nucleo.eh_vendedor():
    import gestao_comum

    paginas = {
        "": [
            st.Page("paginas/painel.py", title="Painel", icon=":material/dashboard:", url_path="painel", default=True),
        ],
        "Vendas": [
            st.Page("paginas/encomendas.py", title="Encomendas", icon=":material/receipt_long:", url_path="encomendas"),
            st.Page("paginas/clientes.py", title="Clientes", icon=":material/group:", url_path="clientes"),
        ],
        "Produtos": [
            st.Page("paginas/precificacao.py", title="Precificação", icon=":material/calculate:", url_path="precificacao"),
            st.Page("paginas/produtos.py", title="Produtos", icon=":material/category:", url_path="produtos"),
            st.Page("paginas/estoque.py", title="Estoque", icon=":material/inventory_2:", url_path="estoque"),
            st.Page("paginas/divulgacao.py", title="Divulgação", icon=":material/campaign:", url_path="divulgacao"),
        ],
        "Sistema": [
            st.Page("paginas/configuracoes.py", title="Configurações", icon=":material/settings:", url_path="configuracoes"),
            st.Page("paginas/loja.py", title="Ver loja", icon=":material/storefront:", url_path="loja"),
        ],
    }
    pagina = st.navigation(paginas, position="sidebar")
    if pagina.url_path != "loja":
        gestao_comum.estilo()
        gestao_comum.iniciar_estado()
        gestao_comum.barra_lateral()
else:
    loja = st.Page("paginas/loja.py", title="Loja", icon="🛍️", url_path="loja", default=True)
    entrar = st.Page("paginas/entrar.py", title="Área do vendedor", icon="🔒", url_path="vendedor")
    pagina = st.navigation([loja, entrar], position="hidden")

pagina.run()
