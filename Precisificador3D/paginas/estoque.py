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

# ---------------------------------------------------------------------------
# Cadastro com erro de unidade (ex.: rolo informado como "1 g")
# ---------------------------------------------------------------------------
suspeitos = nucleo.filamentos_suspeitos(insumos_df)
for _, f in suspeitos.iterrows():
    with st.container(border=True):
        st.error(
            f"**{f['nome']}** está custando **{dinheiro(f['custo_kg'])} por kg**, o que deixa a precificação errada. "
            f"Provavelmente o rolo foi cadastrado como {f['quantidade']:g} {f['unidade']} em vez de gramas.",
            icon=":material/error:",
        )
        c1, c2, c3 = st.columns([1.2, 1.2, 1.4])
        peso = c1.number_input("Cada rolo tem (g)", min_value=1.0, value=1000.0, step=50.0, key=f"fix_peso_{f['id']}")
        rolos = c2.number_input("Rolos em estoque", min_value=0.0, value=float(max(f["quantidade"], 0)), step=1.0,
                                key=f"fix_rolos_{f['id']}")
        preco_rolo = float(f["custo_unitario"]) * (1 if f["unidade"] == "g" else peso / 1000)
        c3.write("")
        c3.write("")
        if c3.button(f"Corrigir: {dinheiro(preco_rolo / peso * 1000)}/kg", key=f"fix_{f['id']}", type="primary",
                     icon=":material/build:", width="stretch"):
            db.corrigir_insumo(int(f["id"]), rolos * peso, preco_rolo / peso,
                               f"Correção de cadastro: {rolos:g} rolo(s) de {peso:g} g")
            if f["unidade"] != "g":
                db.salvar_insumo({"unidade": "g"}, int(f["id"]))
            st.session_state.aviso = f"{f['nome']} corrigido: {rolos * peso:,.0f} g a {dinheiro(preco_rolo / peso * 1000)}/kg."
            st.rerun()
        st.caption(f"A correção considera que o preço de cada rolo foi {dinheiro(preco_rolo)}. "
                   "Se não for, ajuste o custo direto na tabela abaixo.")

n1, n2, n3 = st.columns(3)
with n1.expander("Novo material", icon=":material/add_box:", expanded=insumos_df.empty):
    cat_i = st.selectbox("Categoria", db.CATEGORIAS_INSUMO, key="ni_cat")
    nome_i = st.text_input(
        "Nome *", key="ni_nome",
        placeholder="PLA Preto Voolt" if cat_i == "Filamento" else "Saquinho 10x15 / Argola chaveiro",
    )
    if cat_i == "Filamento":
        f1, f2 = st.columns(2)
        peso_rolo = f1.number_input("Peso de cada rolo (g)", min_value=1.0, value=1000.0, step=50.0, key="ni_peso")
        rolos = f2.number_input("Quantos rolos você tem", min_value=0.0, value=1.0, step=1.0, key="ni_rolos")
        preco_rolo = st.number_input("Preço pago por rolo (R$)", min_value=0.0, value=0.0, step=5.0, key="ni_preco")
        min_rolos = st.number_input("Avisar quando restar (g)", min_value=0.0, value=200.0, step=50.0, key="ni_min_fil")
        un_i, qtd_i = "g", rolos * peso_rolo
        custo_un_i = preco_rolo / peso_rolo if peso_rolo else 0
        min_i = min_rolos
        if preco_rolo:
            st.caption(f"Fica registrado: **{qtd_i:,.0f} g** a **{dinheiro(custo_un_i * 1000)}/kg** "
                       f"({dinheiro(custo_un_i)} por grama).".replace(",", "."))
    else:
        un_i = st.selectbox("Unidade", [u for u in g.UNIDADES if u != "kg"], index=1, key="ni_un",
                            help="Saquinhos, argolas, ímãs: unidades (un).")
        q1, q2 = st.columns(2)
        qtd_i = q1.number_input("Quantidade", min_value=0.0, step=1.0, key="ni_qtd")
        pago = q2.number_input("Valor pago por tudo (R$)", min_value=0.0, step=1.0, key="ni_pago")
        min_i = st.number_input("Avisar quando ficar abaixo de", min_value=0.0, step=1.0, key="ni_min")
        custo_un_i = pago / qtd_i if qtd_i else 0
        if pago and qtd_i:
            st.caption(f"Custo por {un_i}: **{dinheiro(custo_un_i)}**")
    if st.button("Cadastrar", type="primary", icon=":material/save:"):
        if not nome_i.strip():
            st.error("Informe o nome.")
        else:
            novo = db.salvar_insumo({
                "nome": nome_i.strip(), "categoria": cat_i, "unidade": un_i,
                "estoque_minimo": min_i, "custo_unitario": 0, "ativo": 1,
            })
            if qtd_i > 0:
                db.registrar_movimento(novo, "Entrada", qtd_i, custo_un_i, "Estoque inicial")
            for k in ("ni_nome", "ni_qtd", "ni_pago", "ni_preco"):
                st.session_state.pop(k, None)
            st.session_state.aviso = f"{nome_i} cadastrado."
            st.rerun()

with n2.expander("Entrada / saída / ajuste", icon=":material/swap_vert:", expanded=False):
    if insumos_df.empty:
        st.caption("Cadastre um material primeiro.")
    else:
        pi = insumos_df.set_index("id")
        ins = st.selectbox("Material", pi.index.tolist(), format_func=lambda i: f"{pi.loc[i, 'nome']} ({pi.loc[i, 'unidade']})",
                           key="mv_ins")
        eh_fil = pi.loc[ins, "categoria"] == "Filamento" and pi.loc[ins, "unidade"] == "g"
        tipo = st.radio("Tipo", ["Entrada", "Saída", "Ajuste"], horizontal=True, key="mv_tipo",
                        help="Entrada: compra. Saída: uso/perda. Ajuste: informe o saldo que você contou.")
        if eh_fil and tipo == "Entrada":
            e1, e2 = st.columns(2)
            rolos_m = e1.number_input("Rolos comprados", min_value=0.0, value=1.0, step=1.0, key="mv_rolos")
            peso_m = e2.number_input("Peso de cada rolo (g)", min_value=1.0, value=1000.0, step=50.0, key="mv_peso")
            preco_m = st.number_input("Preço por rolo (R$)", min_value=0.0, step=5.0, key="mv_preco")
            qtd_m, custo_un = rolos_m * peso_m, (preco_m / peso_m if preco_m else None)
        else:
            rotulo = "Saldo contado" if tipo == "Ajuste" else "Quantidade"
            qtd_m = st.number_input(f"{rotulo} ({pi.loc[ins, 'unidade']})", min_value=0.0, step=1.0, key="mv_qtd")
            custo_un = None
            if tipo == "Entrada":
                pago_m = st.number_input("Valor pago (R$)", min_value=0.0, step=1.0, key="mv_pago")
                custo_un = pago_m / qtd_m if (pago_m and qtd_m) else None
        obs_m = st.text_input("Observação", placeholder="Ex.: compra na loja X / impressão falhou", key="mv_obs")
        if st.button("Registrar", type="primary", icon=":material/check:"):
            if qtd_m <= 0 and tipo != "Ajuste":
                st.error("Informe a quantidade.")
            elif eh_fil and tipo != "Entrada" and 0 < qtd_m < 20:
                st.error("Filamento é controlado em gramas. Informe o peso em gramas (ex.: 250), não em rolos.")
            else:
                db.registrar_movimento(ins, tipo, qtd_m, custo_un, obs_m.strip() or None)
                for k in ("mv_qtd", "mv_pago", "mv_preco", "mv_obs"):
                    st.session_state.pop(k, None)
                st.session_state.aviso = "Movimentação registrada."
                st.rerun()

with n3.container(border=True):
    st.markdown("**Como funciona**")
    st.caption(
        "Filamento é controlado em **gramas**: informe rolos e preço do rolo que o sistema converte. "
        "Os materiais de cada produto saem do estoque sozinhos quando a encomenda vai para *Em produção*, "
        "e voltam se ela for cancelada."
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

    vis_i["custo_kg"] = vis_i.apply(lambda r: nucleo.custo_por_kg(r) if r["categoria"] == "Filamento" else None, axis=1)
    vis_i["situacao"] = vis_i.apply(
        lambda r: "🔴 repor" if r["quantidade"] <= r["estoque_minimo"] else "🟢 ok", axis=1
    )
    editado_i = st.data_editor(
        vis_i[["id", "nome", "categoria", "unidade", "quantidade", "estoque_minimo", "custo_unitario", "custo_kg", "valor", "situacao", "ativo"]]
        .assign(ativo=lambda d: d["ativo"].astype(bool)),
        key=f"tabela_insumos_{st.session_state.tabela_v}",
        hide_index=True,
        width="stretch",
        disabled=["id", "quantidade", "custo_kg", "valor", "situacao"],
        column_config={
            "id": None,
            "nome": st.column_config.TextColumn("Insumo", required=True),
            "categoria": st.column_config.SelectboxColumn("Categoria", options=db.CATEGORIAS_INSUMO),
            "unidade": st.column_config.SelectboxColumn("Unidade", options=g.UNIDADES, required=True),
            "quantidade": st.column_config.NumberColumn("Em estoque", format="%.1f"),
            "estoque_minimo": st.column_config.NumberColumn("Mínimo", min_value=0.0, format="%.1f"),
            "custo_unitario": st.column_config.NumberColumn("Custo médio/unid.", format="R$ %.4f", min_value=0.0,
                                                            help="Filamento: custo por grama (R$ 90/kg = 0,09)."),
            "custo_kg": st.column_config.NumberColumn("Custo/kg", format="R$ %.2f"),
            "valor": st.column_config.NumberColumn("Valor", format="R$ %.2f"),
            "situacao": "Situação",
            "ativo": st.column_config.CheckboxColumn("Ativo"),
        },
    )
    st.caption("A quantidade muda por entradas, saídas e ajustes. Nome, categoria, unidade, mínimo, custo e ativo podem ser editados aqui.")
    if st.button("Salvar alterações do estoque", icon=":material/save:"):
        original = insumos_df.set_index("id")
        mudou = 0
        for _, r in editado_i.iterrows():
            o = original.loc[r["id"]]
            novo = {"nome": r["nome"], "categoria": r["categoria"], "unidade": r["unidade"],
                    "estoque_minimo": float(r["estoque_minimo"] or 0), "ativo": int(bool(r["ativo"])),
                    "custo_unitario": float(r["custo_unitario"] or 0)}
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
