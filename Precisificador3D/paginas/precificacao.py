"""Precificação: custo pelo estoque, comissão de cada canal e simulação de venda."""

import json

import pandas as pd
import streamlit as st

import db
import gestao_comum as g
import nucleo
from nucleo import dinheiro, pct_br

g.iniciar_estado()
CFG = g.cfg()
REGRAS = g.regras()
INSUMOS = nucleo.insumos(somente_ativos=True)
ROTULOS = {int(r["id"]): g.rotulo_insumo(r) for _, r in INSUMOS.iterrows()}
IDS_POR_ROTULO = {v: k for k, v in ROTULOS.items()}
PRODUTOS = nucleo.produtos()

g.cabecalho("Precificação", "Custo pelos materiais do estoque, comissão de cada canal e simulação de venda", "🧮")

PECA_PADRAO = {
    "pc_nome": "Nova peça",
    "pc_quantidade": 1,
    "pc_canal": nucleo.CANAL_DIRETO,
    "pc_margem": 30.0,
    "pc_horas": 4.0,
    "pc_prep": 10,
    "pc_acab": 15,
    "pc_outros": 0.0,
    "pc_peso_avulso": 100.0,
}
for k, v in PECA_PADRAO.items():
    st.session_state.setdefault(k, v)


def materiais_iniciais(materiais: list[dict] | None = None) -> pd.DataFrame:
    if materiais is None:
        filamentos = INSUMOS[INSUMOS["categoria"] == "Filamento"] if not INSUMOS.empty else INSUMOS
        materiais = [{"insumo_id": int(filamentos.iloc[0]["id"]), "quantidade": 100.0}] if not filamentos.empty else []
    df = pd.DataFrame({
        "material": [ROTULOS.get(m["insumo_id"]) for m in materiais],
        "quantidade": [float(m["quantidade"]) for m in materiais],
    })
    return df.astype({"material": "object", "quantidade": "float"})


if "pc_materiais" not in st.session_state:
    st.session_state.pc_materiais = materiais_iniciais()
    st.session_state.pc_materiais_v = 0
st.session_state.setdefault("sim_itens", [])
st.session_state.setdefault("sim_v", 0)


def adicionar_simulacao(item: dict) -> None:
    atuais = st.session_state.pop("sim_editado", st.session_state.sim_itens)
    st.session_state.sim_itens = [*atuais, item]
    st.session_state.sim_v += 1


def carregar_produto(produto_id: int) -> None:
    p = PRODUTOS.set_index("id").loc[produto_id]
    params = json.loads(p["parametros_json"]) if nucleo.tem_texto(p["parametros_json"]) else {}
    st.session_state.pc_nome = p["nome"]
    st.session_state.pc_margem = float(params.get("margem_pct", 30))
    st.session_state.pc_horas = float(params.get("horas_impressao", p["horas_impressao"] or 0) or 0)
    st.session_state.pc_prep = int(params.get("minutos_preparacao", 0))
    st.session_state.pc_acab = int(params.get("minutos_acabamento", 0))
    st.session_state.pc_outros = float(params.get("outros_custos", 0))
    if params.get("materiais"):
        st.session_state.pc_materiais = materiais_iniciais(params["materiais"])
    else:
        comp = db.obter_composicao(produto_id)
        st.session_state.pc_materiais = materiais_iniciais(
            [{"insumo_id": int(r["insumo_id"]), "quantidade": float(r["quantidade"])} for _, r in comp.iterrows()]
        ) if not comp.empty else materiais_iniciais()
        st.session_state.pc_peso_avulso = float(params.get("peso_g", p["peso_g"] or 100) or 100)
    st.session_state.pc_materiais_v += 1
    st.session_state.pc_produto_carregado = produto_id


aba_calc, aba_sim = st.tabs(["Calcular preço de uma peça", "Simular uma venda"])

# ============================================================================
# CALCULAR PREÇO
# ============================================================================
with aba_calc:
    com_produtos = not PRODUTOS.empty
    if com_produtos:
        l1, l2 = st.columns([4, 1])
        escolha = l1.selectbox(
            "Carregar produto salvo", [None] + PRODUTOS["id"].tolist(),
            format_func=lambda i: "Partir de uma peça nova" if i is None else PRODUTOS.set_index("id").loc[i, "nome"],
            label_visibility="collapsed",
        )
        if l2.button("Carregar", icon=":material/upload:", width="stretch", disabled=escolha is None):
            carregar_produto(int(escolha))
            st.rerun()

    esquerda, direita = st.columns([1.75, 1], gap="large")

    with esquerda:
        with st.container(border=True):
            st.markdown("**Peça**")
            a1, a2 = st.columns([2, 1])
            a1.text_input("Nome da peça", key="pc_nome")
            a2.number_input("Quantidade", min_value=1, step=1, key="pc_quantidade")
            b1, b2 = st.columns(2)
            b1.selectbox("Canal de venda", db.CANAIS_VENDA, key="pc_canal",
                         help="A comissão do canal vem de Configurações → Taxas dos canais.")
            b2.number_input("Margem de lucro desejada (%)", min_value=0.0, max_value=95.0, step=1.0, key="pc_margem",
                            help="Quanto do preço de venda sobra como lucro depois de custos, comissão e impostos.")

        with st.container(border=True):
            st.markdown("**Materiais do estoque** (por peça)")
            if INSUMOS.empty:
                st.warning("Nenhum material no estoque. Cadastre seus filamentos e embalagens para o custo sair do estoque.")
                st.page_link("paginas/estoque.py", label="Ir para Estoque", icon=":material/inventory_2:")
                st.number_input(
                    f"Filamento usado (g) · preço padrão {dinheiro(CFG['preco_kg'])}/kg",
                    min_value=0.0, step=5.0, key="pc_peso_avulso",
                )
                materiais = []
            else:
                editado = st.data_editor(
                    st.session_state.pc_materiais,
                    key=f"pc_mat_{st.session_state.pc_materiais_v}",
                    num_rows="dynamic", hide_index=True, width="stretch",
                    column_config={
                        "material": st.column_config.SelectboxColumn(
                            "Material", options=list(ROTULOS.values()), required=True, width="large"),
                        "quantidade": st.column_config.NumberColumn(
                            "Quantidade", min_value=0.0, step=1.0, format="%.2f",
                            help="Na unidade do material: filamento em gramas, saquinho/argola em unidades."),
                    },
                )
                materiais = [
                    {"insumo_id": IDS_POR_ROTULO[r["material"]], "quantidade": float(r["quantidade"])}
                    for _, r in editado.dropna().iterrows() if r["material"] in IDS_POR_ROTULO and r["quantidade"] > 0
                ]
                st.caption(
                    f"Filamentos recebem {pct_br(CFG['desperdicio_pct'], 0)} de perda (suportes, purga, falhas). "
                    "O custo de cada material é o custo médio atual do estoque."
                )

        with st.container(border=True):
            st.markdown("**Tempo e mão de obra**")
            c1, c2, c3, c4 = st.columns(4)
            c1.number_input("Impressão (horas)", min_value=0.0, step=0.5, key="pc_horas")
            c2.number_input("Preparação (min)", min_value=0, step=5, key="pc_prep", help="Fatiar, preparar a mesa, iniciar.")
            c3.number_input("Acabamento (min)", min_value=0, step=5, key="pc_acab", help="Retirar suportes, lixar, embalar.")
            c4.number_input("Outros custos (R$)", min_value=0.0, step=0.5, key="pc_outros",
                            help="Custos que não estão no estoque: tinta avulsa, frete de insumo, etc.")

    parametros = {
        "materiais": materiais,
        "horas_impressao": st.session_state.pc_horas,
        "minutos_preparacao": st.session_state.pc_prep,
        "minutos_acabamento": st.session_state.pc_acab,
        "outros_custos": st.session_state.pc_outros,
        "margem_pct": st.session_state.pc_margem,
    }
    if not materiais:
        parametros["peso_g"] = st.session_state.pc_peso_avulso if INSUMOS.empty else 0.0
    canal = st.session_state.pc_canal
    qtd = st.session_state.pc_quantidade
    r = nucleo.precificar(parametros, CFG, INSUMOS, st.session_state.pc_margem, canal, REGRAS)

    suspeitos = nucleo.filamentos_suspeitos(INSUMOS)
    usados_suspeitos = suspeitos[suspeitos["id"].isin([m["insumo_id"] for m in materiais])] if not suspeitos.empty else suspeitos

    with direita:
        if not usados_suspeitos.empty:
            for _, f in usados_suspeitos.iterrows():
                st.error(
                    f"**{f['nome']}** está cadastrado a {dinheiro(f['custo_kg'])}/kg, por isso o preço ficou fora do normal. "
                    "Provavelmente o rolo foi informado como 1 grama.",
                    icon=":material/error:",
                )
            st.page_link("paginas/estoque.py", label="Corrigir no Estoque (1 clique)", icon=":material/build:")
        with st.container(border=True):
            st.markdown(f"**Resultado · {canal}**")
            if "erro" in r:
                st.error(r["erro"])
            else:
                st.metric("Preço de venda sugerido", dinheiro(r["preco_sugerido"]))
                d1, d2 = st.columns(2)
                d1.metric("Custo por peça", dinheiro(r["custo_total"]))
                d2.metric("Lucro por peça", dinheiro(r["lucro_estimado"]))
                d3, d4 = st.columns(2)
                d3.metric(f"Comissão {canal}", dinheiro(r["valor_taxas"]))
                d4.metric("Margem real", pct_br(r["margem_real"]))
                if qtd > 1:
                    st.markdown(
                        f"**{qtd} peças:** venda {dinheiro(r['preco_sugerido'] * qtd)} · "
                        f"lucro {dinheiro(r['lucro_estimado'] * qtd)}"
                    )
                if r["pecas_possiveis"] is not None:
                    if r["pecas_possiveis"] < qtd:
                        st.error(f"O estoque só dá para **{r['pecas_possiveis']} peça(s)**.", icon=":material/warning:")
                    else:
                        st.success(f"O estoque dá para **{r['pecas_possiveis']} peça(s)**.", icon=":material/inventory_2:")

        if "erro" not in r:
            with st.container(border=True):
                st.markdown("**Salvar**")
                carregado = st.session_state.get("pc_produto_carregado")
                composicao = [
                    {"insumo_id": int(m["insumo_id"]), "quantidade": round(float(m["Qtd. por peça"]), 3)}
                    for _, m in r["materiais"].iterrows()
                ]
                if st.button("Salvar como novo produto", type="primary", icon=":material/add_box:", width="stretch"):
                    g.dialogo_produto(None, base={
                        "nome": st.session_state.pc_nome,
                        "preco_venda": round(r["preco_sugerido"], 2),
                        "custo_unitario": round(r["custo_total"], 2),
                        "peso_g": round(r["peso_com_perda"], 1),
                        "horas_impressao": st.session_state.pc_horas,
                        "parametros_json": json.dumps(parametros),
                        "_composicao": composicao,
                    })
                if com_produtos:
                    with st.popover("Atualizar produto existente", icon=":material/sync:", width="stretch"):
                        ids = PRODUTOS["id"].tolist()
                        alvo = st.selectbox(
                            "Produto", ids, index=ids.index(carregado) if carregado in ids else 0,
                            format_func=lambda i: PRODUTOS.set_index("id").loc[i, "nome"],
                        )
                        novo_preco = st.checkbox(f"Mudar o preço da loja para {dinheiro(r['preco_sugerido'])}")
                        if st.button("Atualizar custo e materiais", type="primary"):
                            dados = {
                                "custo_unitario": round(r["custo_total"], 2),
                                "peso_g": round(r["peso_com_perda"], 1),
                                "horas_impressao": st.session_state.pc_horas,
                                "parametros_json": json.dumps(parametros),
                            }
                            if novo_preco:
                                dados["preco_venda"] = round(r["preco_sugerido"], 2)
                            db.salvar_produto(dados, int(alvo))
                            db.salvar_composicao(int(alvo), composicao)
                            st.session_state.aviso = "Produto atualizado."
                            st.rerun()
                if st.button("Levar para a simulação de venda", icon=":material/calculate:", width="stretch"):
                    adicionar_simulacao({
                        "produto_id": None, "descricao": st.session_state.pc_nome, "quantidade": int(qtd),
                        "preco_unitario": round(r["preco_sugerido"], 2), "custo_unitario": round(r["custo_total"], 4),
                    })
                    st.toast("Peça adicionada na aba Simular uma venda.", icon="🧮")

    if "erro" not in r:
        st.markdown("#### Detalhamento")
        x1, x2 = st.columns([1, 1.2], gap="large")
        with x1:
            composicao_custo = pd.DataFrame(
                [
                    ["Filamento (com perda)", r["custo_filamento"]],
                    ["Outros materiais do estoque", r["custo_outros_materiais"]],
                    ["Energia elétrica", r["custo_energia"]],
                    ["Desgaste da máquina", r["custo_uso_maquina"]],
                    ["Mão de obra", r["custo_mao_obra"]],
                    ["Outros custos", r["outros_custos"]],
                    ["Custo total", r["custo_total"]],
                    [f"Comissão {canal}", r["valor_taxas"]],
                    ["Impostos", r["valor_impostos"]],
                    ["Lucro", r["lucro_estimado"]],
                ],
                columns=["Item", "Valor"],
            )
            composicao_custo["% do preço"] = composicao_custo["Valor"] / r["preco_sugerido"] * 100
            st.dataframe(composicao_custo, hide_index=True, width="stretch", column_config={
                "Valor": g.FORMATO_MOEDA,
                "% do preço": st.column_config.ProgressColumn(format="%.1f%%", min_value=0, max_value=100),
            })
        with x2:
            if not r["materiais"].empty:
                st.dataframe(
                    r["materiais"].drop(columns=["insumo_id", "Categoria"]), hide_index=True, width="stretch",
                    column_config={
                        "Qtd. por peça": st.column_config.NumberColumn(format="%.1f"),
                        "Custo unitário": st.column_config.NumberColumn("Custo/unid.", format="R$ %.4f"),
                        "Custo por peça": g.FORMATO_MOEDA,
                        "Em estoque": st.column_config.NumberColumn(format="%.0f"),
                    },
                )
            st.markdown("**Mesmo produto em cada canal** (mesma margem)")
            st.dataframe(g.tabela_canais(r["custo_total"], st.session_state.pc_margem), hide_index=True,
                         width="stretch", column_config=g.FORMATO_CANAIS)

        with st.expander("Comparar outras margens", icon=":material/tune:"):
            linhas = []
            for m in [15, 20, 25, 30, 35, 40, 50]:
                s = nucleo.precificar(parametros, CFG, INSUMOS, m, canal, REGRAS)
                if "erro" not in s:
                    linhas.append({"Margem (%)": m, "Preço": s["preco_sugerido"], "Lucro por peça": s["lucro_estimado"],
                                   "Comissão": s["valor_taxas"]})
            st.dataframe(pd.DataFrame(linhas), hide_index=True, width="stretch", column_config={
                "Preço": g.FORMATO_MOEDA, "Lucro por peça": g.FORMATO_MOEDA, "Comissão": g.FORMATO_MOEDA,
            })
        st.caption(
            "Estimativa gerencial. Confira o regime tributário, as comissões vigentes de cada plataforma "
            "e o preço praticado no mercado."
        )

# ============================================================================
# SIMULAR UMA VENDA
# ============================================================================
with aba_sim:
    st.caption("Monte um pedido e veja quanto sobra em cada canal, com o custo atual do estoque e as comissões configuradas.")
    ativos = PRODUTOS[PRODUTOS["ativo"] == 1] if not PRODUTOS.empty else PRODUTOS
    if not ativos.empty:
        pa = ativos.set_index("id")
        s1, s2, s3 = st.columns([4, 1, 1.2])
        prod = s1.selectbox("Produto", pa.index.tolist(),
                            format_func=lambda i: f"{pa.loc[i, 'nome']} — {dinheiro(pa.loc[i, 'preco_venda'])}",
                            label_visibility="collapsed")
        qtd_sim = s2.number_input("Qtd.", min_value=1, value=1, step=1, label_visibility="collapsed")
        if s3.button("Adicionar", icon=":material/add:", width="stretch"):
            p = pa.loc[prod]
            adicionar_simulacao({
                "produto_id": int(prod), "descricao": p["nome"], "quantidade": int(qtd_sim),
                "preco_unitario": float(p["preco_venda"]), "custo_unitario": round(g.custo_produto(p.to_dict()), 4),
            })
            st.rerun()
    else:
        st.info("Cadastre produtos para simular vendas, ou leve uma peça da aba de cálculo.")

    if st.session_state.sim_itens:
        base = pd.DataFrame(st.session_state.sim_itens)
        editado = st.data_editor(
            base, key=f"sim_ed_{st.session_state.sim_v}", num_rows="dynamic", hide_index=True, width="stretch",
            column_order=["descricao", "quantidade", "preco_unitario", "custo_unitario"],
            disabled=["descricao", "custo_unitario"],
            column_config={
                "descricao": st.column_config.TextColumn("Item", width="large"),
                "quantidade": st.column_config.NumberColumn("Qtd.", min_value=1, step=1, required=True),
                "preco_unitario": st.column_config.NumberColumn("Preço un.", min_value=0.0, format="R$ %.2f", required=True),
                "custo_unitario": st.column_config.NumberColumn("Custo un. (estoque)", format="R$ %.2f"),
            },
        )
        itens = [
            {"produto_id": int(i["produto_id"]) if pd.notna(i["produto_id"]) else None, "descricao": i["descricao"],
             "quantidade": int(i["quantidade"]), "preco_unitario": float(i["preco_unitario"]),
             "custo_unitario": float(i["custo_unitario"])}
            for _, i in editado.dropna(subset=["descricao", "quantidade", "preco_unitario"]).iterrows()
        ]

        p1, p2, p3, p4, p5 = st.columns(5)
        canal_sim = p1.selectbox("Canal", db.CANAIS_VENDA, key="sim_canal")
        desconto = p2.number_input("Desconto (R$)", min_value=0.0, step=1.0, key="sim_desc")
        frete_cobrado = p3.number_input("Frete cobrado (R$)", min_value=0.0, step=1.0, key="sim_frete_c",
                                        help="Valor de frete que o cliente paga.")
        frete_pago = p4.number_input("Frete pago por você (R$)", min_value=0.0, step=1.0, key="sim_frete_p",
                                     help="Ex.: frete grátis ou coparticipação no frete da plataforma.")
        outros_sim = p5.number_input("Anúncios/outros (R$)", min_value=0.0, step=1.0, key="sim_outros")

        sim = nucleo.simular_venda(itens, canal_sim, REGRAS, CFG["impostos_pct"], desconto, frete_cobrado, frete_pago, outros_sim)
        k1, k2, k3, k4, k5, k6 = st.columns(6)
        k1.metric("Cliente paga", dinheiro(sim["total_cliente"]))
        k2.metric(f"Comissão {canal_sim}", dinheiro(sim["comissao"]))
        k3.metric("Impostos", dinheiro(sim["impostos"]))
        k4.metric("Custo de produção", dinheiro(sim["custo"]))
        k5.metric("Lucro", dinheiro(sim["lucro"]))
        k6.metric("Margem", pct_br(sim["margem"]))
        if sim["lucro"] < 0:
            st.error("Essa venda dá prejuízo. Aumente o preço, reduza o desconto ou escolha outro canal.", icon=":material/trending_down:")

        r1, r2 = st.columns([1.3, 1], gap="large")
        with r1:
            st.markdown("**Mesmo pedido em cada canal**")
            comparacao = []
            for c in db.CANAIS_VENDA:
                s = nucleo.simular_venda(itens, c, REGRAS, CFG["impostos_pct"], desconto, frete_cobrado, frete_pago, outros_sim)
                comparacao.append({"Canal": c, "Comissão": s["comissao"], "Você recebe": s["voce_recebe"],
                                   "Lucro": s["lucro"], "Margem": s["margem"]})
            comp_df = pd.DataFrame(comparacao).drop_duplicates(subset=["Comissão"]).sort_values("Lucro", ascending=False)
            st.dataframe(comp_df, hide_index=True, width="stretch", column_config={
                "Comissão": g.FORMATO_MOEDA, "Você recebe": g.FORMATO_MOEDA, "Lucro": g.FORMATO_MOEDA,
                "Margem": st.column_config.NumberColumn(format="%.1f%%"),
            })
            st.caption("Canais com a mesma comissão aparecem uma vez só.")
        with r2:
            st.markdown("**Materiais necessários**")
            necessidade = nucleo.necessidade_materiais(itens, nucleo.composicoes(), nucleo.insumos())
            if necessidade.empty:
                st.caption("Os itens não têm materiais cadastrados (veja em Produtos → Editar).")
            else:
                st.dataframe(necessidade, hide_index=True, width="stretch", column_config={
                    "Necessário": st.column_config.NumberColumn(format="%.1f"),
                    "Em estoque": st.column_config.NumberColumn(format="%.1f"),
                    "Falta": st.column_config.NumberColumn(format="%.1f"),
                })
                faltando = necessidade[necessidade["Falta"] > 0]
                if not faltando.empty:
                    st.warning("Falta material: " + ", ".join(faltando["Material"]), icon=":material/inventory_2:")
                else:
                    st.success("Há material suficiente no estoque.", icon=":material/check_circle:")

        b1, b2 = st.columns(2)
        if b1.button("Criar encomenda com estes itens", type="primary", icon=":material/receipt_long:", width="stretch"):
            for i in itens:
                g.adicionar_ao_carrinho(i["descricao"], i["quantidade"], i["preco_unitario"], i["custo_unitario"], i["produto_id"])
            st.session_state.enc_canal_sugerido = canal_sim
            st.session_state.sim_itens = []
            st.session_state.pop("sim_editado", None)
            st.session_state.sim_v += 1
            st.switch_page("paginas/encomendas.py")
        if b2.button("Limpar simulação", icon=":material/delete_sweep:", width="stretch"):
            st.session_state.sim_itens = []
            st.session_state.pop("sim_editado", None)
            st.session_state.sim_v += 1
            st.rerun()
        # guarda as edições de quantidade/preço para não perdê-las ao adicionar novos itens
        st.session_state.sim_editado = itens
