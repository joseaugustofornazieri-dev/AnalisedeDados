"""Encomendas: Pedidos da loja, WhatsApp e marketplaces."""


import pandas as pd
import streamlit as st

import catalogo
import db
import gestao_comum as g
import nucleo
from nucleo import dinheiro

g.iniciar_estado()
REGRAS = g.regras()
LOJA = nucleo.dados_loja()
g.cabecalho("Encomendas", "Pedidos da loja, WhatsApp e marketplaces", "📋")

clientes_df = nucleo.clientes()
produtos_ativos = nucleo.produtos(somente_ativos=True)
editando = st.session_state.enc_editando
enc_base = db.obter_encomenda(editando) if editando else {}

st.subheader(f"Editando encomenda nº {editando}" if editando else "Nova encomenda")

a1, a2, a3 = st.columns([3, 1, 1])
if not produtos_ativos.empty:
    pa = produtos_ativos.set_index("id")
    prod_sel = a1.selectbox(
        "Produto do catálogo", pa.index.tolist(),
        format_func=lambda i: f"{pa.loc[i, 'nome']} — {dinheiro(pa.loc[i, 'preco_venda'])}",
    )
    qtd_sel = a2.number_input("Qtd.", min_value=1, value=1, step=1, key="qtd_add")
    a3.write("")
    a3.write("")
    if a3.button("Adicionar", width="stretch"):
        p = pa.loc[prod_sel]
        g.adicionar_ao_carrinho(p["nome"], qtd_sel, p["preco_venda"], p["custo_unitario"], int(prod_sel))
        st.rerun()
else:
    a1.caption("Cadastre produtos para escolhê-los aqui, ou adicione um item personalizado abaixo.")

with st.expander("Item personalizado (peça sob medida, sem cadastro)"):
    i1, i2, i3, i4, i5 = st.columns([3, 1, 1, 1, 1])
    desc_p = i1.text_input("Descrição", key="desc_pers")
    qtd_p = i2.number_input("Qtd.", min_value=1, value=1, step=1, key="qtd_pers")
    preco_p = i3.number_input("Preço un. (R$)", min_value=0.0, step=1.0, key="preco_pers")
    custo_p = i4.number_input("Custo un. (R$)", min_value=0.0, step=1.0, key="custo_pers")
    i5.write("")
    i5.write("")
    if i5.button("Adicionar", key="add_pers", width="stretch"):
        if desc_p.strip():
            g.adicionar_ao_carrinho(desc_p.strip(), qtd_p, preco_p, custo_p)
            st.rerun()
        else:
            st.warning("Informe a descrição do item.")

carrinho = st.data_editor(
    st.session_state.carrinho,
    key=f"carrinho_{st.session_state.carrinho_v}",
    num_rows="dynamic",
    width="stretch",
    hide_index=True,
    column_order=["descricao", "quantidade", "preco_unitario", "custo_unitario"],
    column_config={
        "descricao": st.column_config.TextColumn("Item", required=True),
        "quantidade": st.column_config.NumberColumn("Qtd.", min_value=1, step=1, default=1, required=True),
        "preco_unitario": st.column_config.NumberColumn("Preço un.", format="R$ %.2f", min_value=0.0, default=0.0),
        "custo_unitario": st.column_config.NumberColumn("Custo un.", format="R$ %.2f", min_value=0.0, default=0.0),
    },
)
st.session_state.carrinho_editado = carrinho
carrinho_valido = carrinho.dropna(subset=["descricao"])
carrinho_valido = carrinho_valido[carrinho_valido["descricao"].astype(str).str.strip() != ""]
itens_form = [
    {
        "produto_id": int(r["produto_id"]) if pd.notna(r["produto_id"]) else None,
        "descricao": str(r["descricao"]).strip(),
        "quantidade": int(r["quantidade"] if pd.notna(r["quantidade"]) else 1),
        "preco_unitario": float(r["preco_unitario"] if pd.notna(r["preco_unitario"]) else 0),
        "custo_unitario": float(r["custo_unitario"] if pd.notna(r["custo_unitario"]) else 0),
    }
    for _, r in carrinho_valido.iterrows()
]
subtotal = sum(i["quantidade"] * i["preco_unitario"] for i in itens_form)
custo_itens = sum(i["quantidade"] * i["custo_unitario"] for i in itens_form)
st.caption(f"Subtotal dos itens: **{dinheiro(subtotal)}** · custo de produção: {dinheiro(custo_itens)}")

with st.form(f"form_encomenda_{st.session_state.form_v}_{editando}"):
    ids_clientes = [None] + clientes_df["id"].tolist()
    nomes_clientes = dict(zip(clientes_df["id"], clientes_df["nome"]))
    c1, c2, c3 = st.columns([2, 2, 1])
    cliente_id = c1.selectbox(
        "Cliente", ids_clientes,
        index=ids_clientes.index(enc_base.get("cliente_id")) if enc_base.get("cliente_id") in ids_clientes else 0,
        format_func=lambda i: "— selecione ou cadastre ao lado —" if i is None else nomes_clientes[i],
    )
    novo_cliente = c2.text_input("…ou novo cliente (nome)")
    novo_whats = c3.text_input("WhatsApp do novo cliente")

    d1, d2, d3, d4 = st.columns(4)
    data_pedido = d1.date_input(
        "Data do pedido",
        value=pd.Timestamp(enc_base["data_pedido"]).date() if enc_base.get("data_pedido") else db.hoje(),
        format="DD/MM/YYYY",
    )
    data_entrega = d2.date_input(
        "Entrega prevista",
        value=pd.Timestamp(enc_base["data_entrega"]).date() if enc_base.get("data_entrega") else None,
        format="DD/MM/YYYY",
    )
    status = d3.selectbox(
        "Situação", db.STATUS_ENCOMENDA,
        index=db.STATUS_ENCOMENDA.index(enc_base.get("status", "Confirmada")),
        help="Em produção, Pronta e Entregue dão baixa automática nos materiais do estoque.",
    )
    canal = d4.selectbox(
        "Canal de venda", db.CANAIS_VENDA,
        index=db.CANAIS_VENDA.index(enc_base["canal"]) if enc_base.get("canal") in db.CANAIS_VENDA
        else db.CANAIS_VENDA.index(st.session_state.get("enc_canal_sugerido", db.CANAIS_VENDA[0])),
    )

    e1, e2, e3, e4, e5 = st.columns(5)
    status_pag = e1.selectbox(
        "Pagamento", db.STATUS_PAGAMENTO,
        index=db.STATUS_PAGAMENTO.index(enc_base.get("status_pagamento", "Pendente")),
    )
    forma_pag = e2.selectbox(
        "Forma de pagamento", db.FORMAS_PAGAMENTO,
        index=db.FORMAS_PAGAMENTO.index(enc_base["forma_pagamento"]) if enc_base.get("forma_pagamento") in db.FORMAS_PAGAMENTO else 0,
    )
    valor_pago = e3.number_input("Valor já pago (R$)", min_value=0.0, value=float(enc_base.get("valor_pago") or 0), step=5.0)
    desconto = e4.number_input("Desconto (R$)", min_value=0.0, value=float(enc_base.get("desconto") or 0), step=1.0)
    frete = e5.number_input("Frete cobrado (R$)", min_value=0.0, value=float(enc_base.get("frete") or 0), step=1.0)

    t1, t2 = st.columns([1, 2])
    taxa_auto = t1.checkbox("Calcular comissão do canal automaticamente", value=not editando)
    taxa_manual = t2.number_input(
        "…ou informe a comissão/taxa cobrada pela plataforma (R$)",
        min_value=0.0, value=float(enc_base.get("taxa_canal") or 0), step=1.0,
        help="Use o valor exato que aparece no extrato da Shopee/Mercado Livre/TikTok, se tiver.",
    )
    observacoes = st.text_area(
        "Observações (cor, personalização, endereço...)", value=enc_base.get("observacoes") or "", height=70
    )
    b1, b2 = st.columns([1, 4])
    salvar_enc = b1.form_submit_button("💾 Salvar encomenda", type="primary")
    cancelar = b2.form_submit_button("Limpar / cancelar")

if cancelar:
    g.limpar_carrinho()
    st.session_state.pop("enc_canal_sugerido", None)
    st.rerun()

if salvar_enc:
    if not itens_form:
        st.error("Adicione pelo menos um item à encomenda.")
    else:
        if novo_cliente.strip():
            cliente_id = db.salvar_cliente({"nome": novo_cliente.strip(), "whatsapp": novo_whats.strip() or None})
        if status_pag == "Pago" and valor_pago == 0:
            valor_pago = subtotal - desconto + frete
        taxa = nucleo.taxa_pedido(itens_form, canal, REGRAS, desconto) if taxa_auto else taxa_manual
        numero = db.salvar_encomenda(
            {
                "cliente_id": cliente_id, "data_pedido": data_pedido, "data_entrega": data_entrega,
                "status": status, "status_pagamento": status_pag, "forma_pagamento": forma_pag,
                "canal": canal, "valor_pago": valor_pago, "desconto": desconto, "frete": frete,
                "taxa_canal": taxa, "observacoes": observacoes.strip() or None,
            },
            itens_form,
            editando,
        )
        g.limpar_carrinho()
        st.session_state.pop("enc_canal_sugerido", None)
        st.session_state.aviso = f"Encomenda nº {numero} salva."
        st.session_state.enc_detalhe = numero
        st.rerun()

st.divider()
st.subheader("Encomendas registradas")
encomendas = nucleo.encomendas()
if encomendas.empty:
    st.info("Nenhuma encomenda registrada ainda.")
else:
    g1, g2, g3 = st.columns([3, 2, 2])
    filtro_status = g1.multiselect(
        "Situação", db.STATUS_ENCOMENDA,
        default=[s for s in db.STATUS_ENCOMENDA if s not in ("Entregue", "Cancelada")],
    )
    filtro_pag = g2.multiselect("Pagamento", db.STATUS_PAGAMENTO)
    filtro_cli = g3.text_input("Cliente contém")
    lista = encomendas.copy()
    if filtro_status:
        lista = lista[lista["status"].isin(filtro_status)]
    if filtro_pag:
        lista = lista[lista["status_pagamento"].isin(filtro_pag)]
    if filtro_cli:
        lista = lista[lista["cliente"].str.lower().str.contains(filtro_cli.lower(), regex=False)]

    hoje_iso = db.hoje().isoformat()
    lista["alerta"] = ""
    atrasada = lista["data_entrega"].notna() & (lista["data_entrega"] < hoje_iso) & ~lista["status"].isin(["Entregue", "Cancelada"])
    lista.loc[atrasada, "alerta"] = "⏰ atrasada"
    lista.loc[lista["status"] == "Novo pedido", "alerta"] = "🔔 novo"
    tabela = lista[
        ["id", "data_pedido", "cliente", "canal", "itens", "total", "valor_pago", "a_receber",
         "data_entrega", "alerta", "status", "status_pagamento"]
    ].copy()
    tabela["data_pedido"] = pd.to_datetime(tabela["data_pedido"])
    tabela["data_entrega"] = pd.to_datetime(tabela["data_entrega"])

    editada = st.data_editor(
        tabela,
        key=f"tabela_encomendas_{st.session_state.tabela_v}_{hash(tuple(tabela['id']))}",
        hide_index=True,
        width="stretch",
        disabled=["id", "data_pedido", "cliente", "canal", "itens", "total", "a_receber", "alerta"],
        column_config={
            "id": st.column_config.NumberColumn("Nº", width="small"),
            "data_pedido": st.column_config.DateColumn("Pedido", format="DD/MM/YYYY"),
            "cliente": "Cliente",
            "canal": "Canal",
            "itens": st.column_config.TextColumn("Itens", width="large"),
            "total": st.column_config.NumberColumn("Total", format="R$ %.2f"),
            "valor_pago": st.column_config.NumberColumn("Pago", format="R$ %.2f", min_value=0.0),
            "a_receber": st.column_config.NumberColumn("A receber", format="R$ %.2f"),
            "data_entrega": st.column_config.DateColumn("Entrega", format="DD/MM/YYYY"),
            "alerta": "",
            "status": st.column_config.SelectboxColumn("Situação", options=db.STATUS_ENCOMENDA, required=True),
            "status_pagamento": st.column_config.SelectboxColumn("Pagamento", options=db.STATUS_PAGAMENTO, required=True),
        },
    )
    st.caption("Mude situação, pagamento, valor pago e entrega direto na tabela e clique em salvar.")
    if st.button("💾 Salvar alterações da tabela"):
        mudou = 0
        for (_, antes), (_, depois) in zip(tabela.iterrows(), editada.iterrows()):
            campos = {}
            for col in ("status", "status_pagamento", "valor_pago"):
                if antes[col] != depois[col]:
                    campos[col] = depois[col]
            ent_a, ent_d = antes["data_entrega"], depois["data_entrega"]
            if not (pd.isna(ent_a) and pd.isna(ent_d)) and ent_a != ent_d:
                campos["data_entrega"] = None if pd.isna(ent_d) else pd.Timestamp(ent_d).date()
            if campos.get("status_pagamento") == "Pago" and "valor_pago" not in campos:
                campos["valor_pago"] = float(depois["total"])
            if campos:
                db.atualizar_status(int(depois["id"]), **campos)
                mudou += 1
        st.session_state.tabela_v += 1
        st.session_state.aviso = f"{mudou} encomenda(s) atualizada(s)." if mudou else "Nada mudou."
        st.rerun()

    st.markdown("#### Detalhes de uma encomenda")
    ids = encomendas["id"].tolist()
    por_id = encomendas.set_index("id")
    padrao = st.session_state.get("enc_detalhe")
    sel = st.selectbox(
        "Encomenda", ids, index=ids.index(padrao) if padrao in ids else 0,
        format_func=lambda i: f"Nº {i} — {por_id.loc[i, 'cliente']} — {dinheiro(por_id.loc[i, 'total'])} — {por_id.loc[i, 'status']}",
    )
    enc = por_id.loc[sel]
    enc_dict = {k: (None if not isinstance(v, str) and pd.isna(v) else v) for k, v in enc.to_dict().items()}
    enc_dict["id"] = sel
    itens_sel = db.obter_itens(sel)
    lucro_enc = enc["lucro_bruto"] - (enc["subtotal"] - enc["desconto"]) * g.impostos() / 100
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Total", dinheiro(enc["total"]))
    k2.metric("A receber", dinheiro(enc["a_receber"]))
    k3.metric("Comissão do canal", dinheiro(enc["taxa_canal"]))
    k4.metric("Lucro estimado", dinheiro(lucro_enc))
    k5.metric("Situação", enc["status"])
    st.dataframe(
        itens_sel.drop(columns=["produto_id"]), hide_index=True, width="stretch",
        column_config={
            "descricao": "Item", "quantidade": "Qtd.",
            "preco_unitario": st.column_config.NumberColumn("Preço un.", format="R$ %.2f"),
            "custo_unitario": st.column_config.NumberColumn("Custo un.", format="R$ %.2f"),
        },
    )
    if nucleo.tem_texto(enc_dict.get("observacoes")):
        st.caption("📝 " + enc_dict["observacoes"].replace("\n", " · "))
    if enc_dict.get("estoque_baixado"):
        st.caption("📦 Materiais já baixados do estoque.")

    msg = catalogo.mensagem_encomenda(
        enc_dict, itens_sel.to_dict("records"), LOJA["loja_nome"], LOJA["loja_pix"]
    )
    x1, x2, x3 = st.columns(3)
    if nucleo.tem_texto(enc_dict.get("cliente_whatsapp")):
        x1.link_button("💬 Enviar resumo no WhatsApp", catalogo.link_whatsapp(enc_dict["cliente_whatsapp"], msg), width="stretch")
    else:
        x1.caption("Cadastre o WhatsApp do cliente para enviar o resumo com um clique.")
    if x2.button("✏️ Editar itens e dados", width="stretch"):
        st.session_state.carrinho = itens_sel.copy()
        st.session_state.pop("carrinho_editado", None)
        st.session_state.carrinho_v += 1
        st.session_state.form_v += 1
        st.session_state.enc_editando = sel
        st.rerun()
    with x3.popover("🗑️ Excluir", width="stretch"):
        st.write(f"Excluir a encomenda nº {sel}? Os materiais voltam para o estoque. Não pode ser desfeito.")
        if st.button("Sim, excluir", key="confirma_del_enc"):
            db.excluir_encomenda(sel)
            st.session_state.aviso = f"Encomenda nº {sel} excluída."
            st.rerun()
    with st.expander("Ver texto do resumo"):
        st.code(msg, language=None)
