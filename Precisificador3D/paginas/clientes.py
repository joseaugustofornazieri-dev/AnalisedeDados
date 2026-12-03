"""Clientes: Cadastro, histórico e valores em aberto."""


import pandas as pd
import streamlit as st

import catalogo
import db
import gestao_comum as g
import nucleo
from nucleo import data_br, dinheiro

g.iniciar_estado()
REGRAS = g.regras()
LOJA = nucleo.dados_loja()
g.cabecalho("Clientes", "Cadastro, histórico e valores em aberto", "👥")

with st.expander("➕ Cadastrar cliente"):
    with st.form("form_cliente", clear_on_submit=True):
        c1, c2 = st.columns(2)
        nome_c = c1.text_input("Nome *")
        whats_c = c2.text_input("WhatsApp", placeholder="(11) 98888-7777")
        c3, c4 = st.columns(2)
        email_c = c3.text_input("E-mail")
        cidade_c = c4.text_input("Cidade")
        obs_c = st.text_input("Observações")
        if st.form_submit_button("Salvar cliente", type="primary"):
            if nome_c.strip():
                db.salvar_cliente({
                    "nome": nome_c.strip(), "whatsapp": whats_c.strip() or None,
                    "email": email_c.strip() or None, "cidade": cidade_c.strip() or None,
                    "observacoes": obs_c.strip() or None,
                })
                st.session_state.aviso = f"Cliente {nome_c} cadastrado."
                st.rerun()
            else:
                st.error("Informe o nome.")

clientes_df = nucleo.clientes()
if clientes_df.empty:
    st.info("Nenhum cliente cadastrado. Clientes também são criados ao registrar encomendas e nos pedidos da loja.")
else:
    encomendas = nucleo.encomendas()
    validas = encomendas[~encomendas["status"].isin(db.STATUS_NAO_VENDA)]
    gasto = validas.groupby("cliente_id")["total"].sum()
    tabela_c = clientes_df[["id", "nome", "whatsapp", "email", "cidade", "observacoes", "pedidos", "ultimo_pedido"]].copy()
    tabela_c["total_comprado"] = tabela_c["id"].map(gasto).fillna(0.0)
    tabela_c["ultimo_pedido"] = pd.to_datetime(tabela_c["ultimo_pedido"])
    editada_c = st.data_editor(
        tabela_c,
        key=f"tabela_clientes_{st.session_state.tabela_v}_{len(tabela_c)}",
        hide_index=True,
        width="stretch",
        disabled=["id", "pedidos", "ultimo_pedido", "total_comprado"],
        column_config={
            "id": None,
            "nome": st.column_config.TextColumn("Nome", required=True),
            "whatsapp": "WhatsApp", "email": "E-mail", "cidade": "Cidade", "observacoes": "Observações",
            "pedidos": st.column_config.NumberColumn("Pedidos"),
            "ultimo_pedido": st.column_config.DateColumn("Último pedido", format="DD/MM/YYYY"),
            "total_comprado": st.column_config.NumberColumn("Total comprado", format="R$ %.2f"),
        },
    )
    if st.button("💾 Salvar alterações dos clientes"):
        mudou = 0
        for (_, a), (_, d) in zip(tabela_c.iterrows(), editada_c.iterrows()):
            if any((a[c] if nucleo.tem_texto(a[c]) else "") != (d[c] if nucleo.tem_texto(d[c]) else "") for c in db.CAMPOS_CLIENTE):
                db.salvar_cliente({c: (d[c] if nucleo.tem_texto(d[c]) else None) for c in db.CAMPOS_CLIENTE}, int(d["id"]))
                mudou += 1
        st.session_state.tabela_v += 1
        st.session_state.aviso = f"{mudou} cliente(s) atualizado(s)."
        st.rerun()

    st.markdown("#### Histórico do cliente")
    pc = clientes_df.set_index("id")
    cid = st.selectbox("Cliente", pc.index.tolist(), format_func=lambda i: pc.loc[i, "nome"], key="cli_hist")
    cli = pc.loc[cid]
    hist = encomendas[encomendas["cliente_id"] == cid]
    h1, h2, h3 = st.columns(3)
    h1.metric("Pedidos", len(hist[hist["status"] != "Cancelada"]))
    h2.metric("Total comprado", dinheiro(float(gasto.get(cid, 0))))
    h3.metric("Em aberto", dinheiro(float(hist["a_receber"].sum())))
    if not hist.empty:
        st.dataframe(
            hist[["id", "data_pedido", "canal", "itens", "total", "status", "status_pagamento"]].assign(
                data_pedido=lambda d: d["data_pedido"].map(data_br)
            ),
            hide_index=True, width="stretch",
            column_config={
                "id": "Nº", "data_pedido": "Data", "canal": "Canal", "itens": "Itens",
                "total": st.column_config.NumberColumn("Total", format="R$ %.2f"),
                "status": "Situação", "status_pagamento": "Pagamento",
            },
        )
    y1, y2 = st.columns(2)
    if nucleo.tem_texto(cli["whatsapp"]):
        y1.link_button("💬 Abrir conversa no WhatsApp", catalogo.link_whatsapp(cli["whatsapp"], f"Olá, {cli['nome'].split()[0]}!"))
    with y2.popover("🗑️ Excluir cliente"):
        st.write("As encomendas dele ficam registradas, mas sem cliente vinculado.")
        if st.button("Sim, excluir", key="confirma_del_cli"):
            db.excluir_cliente(cid)
            st.session_state.aviso = "Cliente excluído."
            st.rerun()
