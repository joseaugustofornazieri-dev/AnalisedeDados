"""Estoque: Filamentos, embalagens e acessórios."""


import pandas as pd
import streamlit as st

import db
import gestao_comum as g
import nucleo
from nucleo import data_br, dinheiro

g.iniciar_estado()
REGRAS = g.regras()
LOJA = nucleo.dados_loja()
g.cabecalho("Estoque", "Filamentos, embalagens e acessórios", "📦")

insumos_df = nucleo.insumos()

n1, n2, n3 = st.columns(3)
with n1.expander("➕ Novo insumo", expanded=insumos_df.empty):
    with st.form("novo_insumo", clear_on_submit=True):
        nome_i = st.text_input("Nome *", placeholder="PLA Preto Voolt / Saquinho 10x15 / Argola chaveiro")
        cat_i = st.selectbox("Categoria", db.CATEGORIAS_INSUMO)
        un_i = st.selectbox("Unidade", g.UNIDADES, help="Filamento: use gramas (g). Saquinhos e argolas: unidades (un).")
        qtd_i = st.number_input("Quantidade atual", min_value=0.0, step=1.0)
        custo_i = st.number_input("Quanto pagou por essa quantidade (R$)", min_value=0.0, step=1.0)
        min_i = st.number_input("Avisar quando ficar abaixo de", min_value=0.0, step=1.0)
        if st.form_submit_button("Cadastrar", type="primary"):
            if nome_i.strip():
                novo = db.salvar_insumo({
                    "nome": nome_i.strip(), "categoria": cat_i, "unidade": un_i,
                    "estoque_minimo": min_i, "custo_unitario": 0, "ativo": 1,
                })
                if qtd_i > 0:
                    db.registrar_movimento(novo, "Entrada", qtd_i, custo_i / qtd_i if custo_i else 0, "Estoque inicial")
                st.session_state.aviso = f"{nome_i} cadastrado."
                st.rerun()
            else:
                st.error("Informe o nome.")
    st.caption("Ex.: rolo de 1 kg = 1000 g pagos R$ 90 → custo de R$ 0,09 por grama.")

with n2.expander("🔄 Entrada / saída / ajuste", expanded=False):
    if insumos_df.empty:
        st.caption("Cadastre um insumo primeiro.")
    else:
        pi = insumos_df.set_index("id")
        with st.form("movimento", clear_on_submit=True):
            ins = st.selectbox("Insumo", pi.index.tolist(), format_func=lambda i: f"{pi.loc[i, 'nome']} ({pi.loc[i, 'unidade']})")
            tipo = st.radio("Tipo", ["Entrada", "Saída", "Ajuste"], horizontal=True,
                            help="Entrada: compra. Saída: uso/perda. Ajuste: informe o saldo que você contou.")
            qtd_m = st.number_input("Quantidade", min_value=0.0, step=1.0)
            custo_m = st.number_input("Valor pago (R$, só para entrada)", min_value=0.0, step=1.0)
            obs_m = st.text_input("Observação", placeholder="Ex.: compra na loja X / impressão falhou")
            if st.form_submit_button("Registrar", type="primary"):
                if qtd_m <= 0 and tipo != "Ajuste":
                    st.error("Informe a quantidade.")
                else:
                    custo_un = (custo_m / qtd_m) if (tipo == "Entrada" and custo_m and qtd_m) else None
                    db.registrar_movimento(ins, tipo, qtd_m, custo_un, obs_m.strip() or None)
                    st.session_state.aviso = "Movimentação registrada."
                    st.rerun()

with n3.container(border=True):
    st.markdown("**Como funciona a baixa automática**")
    st.caption(
        "Em cada produto, preencha *Materiais usados por unidade*. Quando uma encomenda passa para "
        "*Em produção*, *Pronta* ou *Entregue*, os materiais saem do estoque sozinhos. "
        "Se ela voltar ou for cancelada, eles retornam."
    )

if insumos_df.empty:
    st.info("Cadastre filamentos, saquinhos, argolas, caixas, etiquetas, tintas e o que mais você usa.")
else:
    vis_i = insumos_df.copy()
    vis_i["valor"] = vis_i["quantidade"].clip(lower=0) * vis_i["custo_unitario"]
    baixo = vis_i[(vis_i["ativo"] == 1) & (vis_i["quantidade"] <= vis_i["estoque_minimo"])]
    m1, m2, m3 = st.columns(3)
    m1.metric("Itens cadastrados", int((vis_i["ativo"] == 1).sum()))
    m2.metric("Abaixo do mínimo", len(baixo))
    m3.metric("Valor em estoque", dinheiro(float(vis_i["valor"].sum())))
    if not baixo.empty:
        st.error("🛒 Repor: " + ", ".join(f"{r['nome']} ({r['quantidade']:,.0f} {r['unidade']})".replace(",", ".") for _, r in baixo.iterrows()))

    vis_i["situacao"] = vis_i.apply(
        lambda r: "🔴 repor" if r["quantidade"] <= r["estoque_minimo"] else "🟢 ok", axis=1
    )
    editado_i = st.data_editor(
        vis_i[["id", "nome", "categoria", "unidade", "quantidade", "estoque_minimo", "custo_unitario", "valor", "situacao", "ativo"]]
        .assign(ativo=lambda d: d["ativo"].astype(bool)),
        key=f"tabela_insumos_{st.session_state.tabela_v}",
        hide_index=True,
        width="stretch",
        disabled=["id", "quantidade", "custo_unitario", "valor", "situacao"],
        column_config={
            "id": None,
            "nome": st.column_config.TextColumn("Insumo", required=True),
            "categoria": st.column_config.SelectboxColumn("Categoria", options=db.CATEGORIAS_INSUMO),
            "unidade": st.column_config.SelectboxColumn("Unidade", options=g.UNIDADES, required=True),
            "quantidade": st.column_config.NumberColumn("Em estoque", format="%.1f"),
            "estoque_minimo": st.column_config.NumberColumn("Mínimo", min_value=0.0, format="%.1f"),
            "custo_unitario": st.column_config.NumberColumn("Custo médio/unid.", format="R$ %.4f"),
            "valor": st.column_config.NumberColumn("Valor", format="R$ %.2f"),
            "situacao": "Situação",
            "ativo": st.column_config.CheckboxColumn("Ativo"),
        },
    )
    st.caption("A quantidade muda por entradas, saídas e ajustes. Nome, categoria, unidade, mínimo e ativo podem ser editados aqui.")
    if st.button("💾 Salvar alterações do estoque"):
        original = insumos_df.set_index("id")
        mudou = 0
        for _, r in editado_i.iterrows():
            o = original.loc[r["id"]]
            novo = {"nome": r["nome"], "categoria": r["categoria"], "unidade": r["unidade"],
                    "estoque_minimo": float(r["estoque_minimo"] or 0), "ativo": int(bool(r["ativo"]))}
            if any(novo[k] != o[k] for k in novo):
                db.salvar_insumo(novo, int(r["id"]))
                mudou += 1
        st.session_state.tabela_v += 1
        st.session_state.aviso = f"{mudou} insumo(s) atualizado(s)."
        st.rerun()

    comps = nucleo.composicoes()
    if not comps.empty:
        st.markdown("#### O que dá para produzir com o estoque atual")
        saldo = insumos_df.set_index("id")["quantidade"]
        nomes_ins = insumos_df.set_index("id")["nome"]
        prods = nucleo.produtos().set_index("id")
        linhas = []
        for pid, grupo in comps.groupby("produto_id"):
            if pid not in prods.index:
                continue
            possiveis = [(max(saldo.get(r["insumo_id"], 0), 0) // r["quantidade"], r["insumo_id"]) for _, r in grupo.iterrows() if r["quantidade"] > 0]
            if possiveis:
                qtd, limitante = min(possiveis)
                linhas.append({"Produto": prods.loc[pid, "nome"], "Dá para fazer": int(qtd), "Material que limita": nomes_ins.get(limitante, "")})
        if linhas:
            st.dataframe(pd.DataFrame(linhas).sort_values("Dá para fazer"), hide_index=True, width="stretch")

    with st.expander("📜 Histórico de movimentações"):
        movs = db.listar_movimentos(200)
        if movs.empty:
            st.caption("Nenhuma movimentação ainda.")
        else:
            st.dataframe(
                movs.assign(data=movs["data"].map(data_br)).drop(columns=["id"]),
                hide_index=True, width="stretch",
                column_config={
                    "data": "Data", "insumo": "Insumo", "unidade": "Un.", "tipo": "Tipo",
                    "quantidade": st.column_config.NumberColumn("Qtd.", format="%.1f"),
                    "custo_unitario": st.column_config.NumberColumn("Custo/unid.", format="R$ %.4f"),
                    "encomenda_id": st.column_config.NumberColumn("Encomenda", format="%d"),
                    "observacao": "Observação",
                },
            )
