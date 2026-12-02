"""Área do vendedor: precificação, produtos, encomendas, clientes, estoque, painel e catálogo."""

import json
from datetime import timedelta

import pandas as pd
import streamlit as st

import catalogo
import db
import nucleo
from nucleo import data_br, dinheiro, pct_br

# ----------------------------
# Valores padrão
# ----------------------------
CFG_PADRAO = {
    "preco_kg": 90.0,
    "desperdicio_pct": 10.0,
    "consumo_w": 150.0,
    "tarifa_kwh": 0.95,
    "custo_maquina_hora": 1.50,
    "valor_hora_mao_obra": 25.0,
    "impostos_pct": 0.0,
}
PECA_PADRAO = {
    "nome_peca": "Minha peça 3D",
    "peso_g": 100.0,
    "horas_impressao": 5.0,
    "margem_pct": 30.0,
    "outros_custos": 3.0,
    "quantidade": 1,
    "minutos_preparacao": 10,
    "minutos_acabamento": 15,
}
CANAIS_COMPARACAO = ["Site", "Shopee", "Mercado Livre", "Mercado Livre Premium", "TikTok Shop"]
UNIDADES = ["g", "un", "m", "ml", "kg"]

if "gestao_iniciada" not in st.session_state:
    salvo = nucleo.config_salva()
    for chave, padrao in CFG_PADRAO.items():
        st.session_state[f"cfg_{chave}"] = float(salvo.get(chave, padrao))
    for chave, valor in nucleo.dados_loja().items():
        st.session_state[f"cfg_{chave}"] = valor
    for chave, padrao in PECA_PADRAO.items():
        st.session_state[f"pc_{chave}"] = padrao
    st.session_state.pc_canal = nucleo.CANAL_DIRETO
    st.session_state.carrinho = pd.DataFrame(
        {
            "produto_id": pd.Series(dtype="float"),
            "descricao": pd.Series(dtype="object"),
            "quantidade": pd.Series(dtype="int64"),
            "preco_unitario": pd.Series(dtype="float"),
            "custo_unitario": pd.Series(dtype="float"),
        }
    )
    st.session_state.carrinho_v = 0
    st.session_state.form_v = 0
    st.session_state.tabela_v = 0
    st.session_state.enc_editando = None
    st.session_state.gestao_iniciada = True

REGRAS = nucleo.regras_canais()


def custos_cfg() -> dict:
    return {k: st.session_state[f"cfg_{k}"] for k in CFG_PADRAO if k != "impostos_pct"}


def impostos() -> float:
    return st.session_state.cfg_impostos_pct


def loja() -> dict:
    return {k: st.session_state[f"cfg_{k}"] for k in nucleo.LOJA_PADRAO}


def margem_direta(preco: float, custo: float) -> float:
    return nucleo.margem_real(preco, custo, impostos(), nucleo.CANAL_DIRETO, REGRAS)


def recalcular_custo(parametros_json) -> float | None:
    """Custo de um produto salvo, recalculado com os custos atuais da barra lateral."""
    if not nucleo.tem_texto(parametros_json):
        return None
    try:
        p = json.loads(parametros_json)
        return nucleo.calcular_custos(**{**p, **custos_cfg()})["custo_total"]
    except (KeyError, TypeError, ValueError):
        return None


def adicionar_ao_carrinho(descricao, quantidade, preco, custo, produto_id=None):
    linha = pd.DataFrame(
        [{
            "produto_id": produto_id,
            "descricao": descricao,
            "quantidade": int(quantidade),
            "preco_unitario": round(float(preco), 2),
            "custo_unitario": round(float(custo), 2),
        }]
    )
    atual = st.session_state.get("carrinho_editado", st.session_state.carrinho)
    st.session_state.carrinho = pd.concat([atual, linha], ignore_index=True) if len(atual) else linha
    st.session_state.carrinho_v += 1


def limpar_carrinho():
    st.session_state.carrinho = st.session_state.carrinho.iloc[0:0]
    st.session_state.pop("carrinho_editado", None)
    st.session_state.carrinho_v += 1
    st.session_state.form_v += 1
    st.session_state.enc_editando = None


def rotulo_insumo(linha) -> str:
    return f"{linha['nome']} ({linha['unidade']}) #{int(linha['id'])}"


def tabela_canais(custo: float, margem: float, preco_atual: float | None = None) -> pd.DataFrame:
    linhas = []
    for canal in CANAIS_COMPARACAO:
        sugerido = nucleo.preco_para_margem(custo, margem, impostos(), canal, REGRAS)
        linha = {"Canal": canal}
        if sugerido:
            linha["Preço sugerido"] = sugerido
            linha["Taxa da plataforma"] = nucleo.taxa_item(sugerido, canal, REGRAS)
            linha["Lucro por peça"] = sugerido * margem / 100
        if preco_atual:
            linha["Margem com o preço atual"] = nucleo.margem_real(preco_atual, custo, impostos(), canal, REGRAS)
        linhas.append(linha)
    return pd.DataFrame(linhas)


FORMATO_CANAIS = {
    "Preço sugerido": st.column_config.NumberColumn(format="R$ %.2f"),
    "Taxa da plataforma": st.column_config.NumberColumn(format="R$ %.2f"),
    "Lucro por peça": st.column_config.NumberColumn(format="R$ %.2f"),
    "Margem com o preço atual": st.column_config.NumberColumn(format="%.1f%%"),
}


# ----------------------------
# Janela de cadastro/edição de produto
# ----------------------------
@st.dialog("Produto", width="large")
def dialogo_produto(produto_id: int | None = None, base: dict | None = None):
    p = db.obter_produto(produto_id) if produto_id else dict(base or {})
    categorias = db.listar_categorias()
    lista_insumos = nucleo.insumos(somente_ativos=True)
    rotulos = {int(r["id"]): rotulo_insumo(r) for _, r in lista_insumos.iterrows()}
    ids_por_rotulo = {v: k for k, v in rotulos.items()}

    if produto_id:
        comp = db.obter_composicao(produto_id)
        comp_inicial = pd.DataFrame({
            "insumo": [rotulos.get(int(i)) for i in comp["insumo_id"]],
            "quantidade": comp["quantidade"].astype(float),
        })
    else:
        comp_inicial = pd.DataFrame({
            "insumo": [rotulos.get(c["insumo_id"]) for c in p.get("_composicao", [])],
            "quantidade": [float(c["quantidade"]) for c in p.get("_composicao", [])],
        })
    comp_inicial = comp_inicial.astype({"insumo": "object", "quantidade": "float"})

    with st.form("form_produto"):
        c1, c2 = st.columns([2, 1])
        nome = c1.text_input("Nome do produto *", value=p.get("nome", ""))
        categoria = c2.text_input(
            "Categoria",
            value=p.get("categoria") or "",
            help="Já usadas: " + (", ".join(categorias) if categorias else "nenhuma ainda"),
        )
        descricao = st.text_area("Descrição (aparece na loja e no catálogo)", value=p.get("descricao") or "", height=90)
        c3, c4, c5, c6 = st.columns(4)
        material = c3.text_input("Material", value=p.get("material") or "PLA")
        cores = c4.text_input("Cores (separadas por vírgula)", value=p.get("cores") or "")
        dimensoes = c5.text_input("Dimensões", value=p.get("dimensoes") or "", placeholder="10 x 8 x 5 cm")
        prazo = c6.number_input("Prazo (dias)", min_value=0, value=int(p.get("prazo_dias") or 0), step=1)
        c7, c8, c9, c10 = st.columns(4)
        preco = c7.number_input("Preço na loja (R$) *", min_value=0.0, value=float(p.get("preco_venda") or 0), step=1.0)
        custo = c8.number_input("Custo unitário (R$)", min_value=0.0, value=float(p.get("custo_unitario") or 0), step=0.5)
        ativo = c9.checkbox("Ativo na loja", value=bool(p.get("ativo", 1)))
        destaque = c10.checkbox("⭐ Destaque", value=bool(p.get("destaque", 0)))

        st.markdown("**Materiais usados por unidade** (para dar baixa automática no estoque)")
        if not rotulos:
            st.caption("Cadastre insumos na aba 📦 Estoque para preencher aqui.")
        composicao = st.data_editor(
            comp_inicial,
            num_rows="dynamic",
            width="stretch",
            hide_index=True,
            key=f"comp_{produto_id}_{st.session_state.get('prod_v', 0)}",
            column_config={
                "insumo": st.column_config.SelectboxColumn("Insumo", options=list(rotulos.values()), required=True),
                "quantidade": st.column_config.NumberColumn("Quantidade por peça", min_value=0.0, step=1.0, format="%.2f"),
            },
        )
        novas_fotos = st.file_uploader(
            "Adicionar fotos", type=["jpg", "jpeg", "png", "webp"], accept_multiple_files=True
        )
        salvar = st.form_submit_button("💾 Salvar produto", type="primary")

    if salvar:
        if not nome.strip():
            st.error("Informe o nome do produto.")
            return
        dados = {
            "nome": nome.strip(),
            "categoria": categoria.strip() or None,
            "descricao": descricao.strip() or None,
            "material": material.strip() or None,
            "cores": cores.strip() or None,
            "dimensoes": dimensoes.strip() or None,
            "prazo_dias": int(prazo) or None,
            "preco_venda": preco,
            "custo_unitario": custo,
            "ativo": int(ativo),
            "destaque": int(destaque),
        }
        for chave in ("peso_g", "horas_impressao", "parametros_json"):
            if chave in p:
                dados[chave] = p[chave]
        novo_id = db.salvar_produto(dados, produto_id)
        db.salvar_composicao(novo_id, [
            {"insumo_id": ids_por_rotulo.get(r["insumo"]), "quantidade": r["quantidade"]}
            for _, r in composicao.dropna(subset=["insumo"]).iterrows()
        ])
        if novas_fotos:
            db.adicionar_fotos(novo_id, [f.getvalue() for f in novas_fotos])
        st.session_state.prod_v = st.session_state.get("prod_v", 0) + 1
        st.session_state.aviso = f"Produto “{nome}” salvo."
        st.rerun()

    if preco or custo:
        with st.expander("💱 Margem e preço sugerido em cada canal"):
            alvo = json.loads(p["parametros_json"]).get("margem_pct", 30) if nucleo.tem_texto(p.get("parametros_json")) else 30
            st.dataframe(tabela_canais(custo, alvo, preco), hide_index=True, width="stretch", column_config=FORMATO_CANAIS)
            st.caption(f"Preço sugerido para {pct_br(alvo, 0)} de margem, já descontando a comissão de cada plataforma e os impostos.")

    if produto_id:
        imagens = db.listar_fotos(produto_id)
        if imagens:
            st.markdown("**Fotos** (a primeira é a principal, usada na loja e no catálogo)")
            cols = st.columns(4)
            for i, f in enumerate(imagens):
                with cols[i % 4]:
                    st.image(f["imagem"], width="stretch")
                    b1, b2 = st.columns(2)
                    if i > 0 and b1.button("⭐", key=f"princ_{f['id']}", help="Tornar principal"):
                        db.tornar_foto_principal(produto_id, f["id"])
                        st.rerun(scope="fragment")
                    if b2.button("🗑️", key=f"delfoto_{f['id']}", help="Excluir foto"):
                        db.excluir_foto(f["id"])
                        st.rerun(scope="fragment")
        st.divider()
        with st.expander("Excluir produto"):
            st.write("As encomendas antigas continuam registradas com a descrição do item.")
            if st.checkbox("Confirmo que quero excluir este produto"):
                if st.button("🗑️ Excluir definitivamente"):
                    db.excluir_produto(produto_id)
                    st.session_state.aviso = "Produto excluído."
                    st.rerun()


def usar_filamento():
    """Ao escolher um filamento do estoque, usa o custo médio dele como preço por kg."""
    escolhido = st.session_state.get("pc_filamento")
    if escolhido is None:
        return
    fil = nucleo.insumos(somente_ativos=True).set_index("id")
    if escolhido in fil.index:
        f = fil.loc[escolhido]
        fator = 1000 if f["unidade"] == "g" else 1
        if f["custo_unitario"] > 0:
            st.session_state.cfg_preco_kg = round(float(f["custo_unitario"]) * fator, 2)


# ----------------------------
# Barra lateral
# ----------------------------
with st.sidebar:
    st.header("⚙️ Custos")
    st.number_input("Preço do filamento (R$/kg)", min_value=0.0, step=5.0, key="cfg_preco_kg")
    st.number_input("Perda/desperdício do filamento (%)", min_value=0.0, max_value=300.0, step=1.0, key="cfg_desperdicio_pct")
    st.number_input("Consumo médio da impressora (W)", min_value=0.0, step=10.0, key="cfg_consumo_w")
    st.number_input("Energia elétrica (R$/kWh)", min_value=0.0, step=0.05, key="cfg_tarifa_kwh")
    st.number_input(
        "Manutenção e desgaste (R$/hora de impressão)", min_value=0.0, step=0.25, key="cfg_custo_maquina_hora",
        help="Reserva por hora para manutenção, peças e depreciação da impressora.",
    )
    st.number_input("Valor da sua mão de obra (R$/hora)", min_value=0.0, step=5.0, key="cfg_valor_hora_mao_obra")
    st.number_input(
        "Impostos sobre a venda (%)", min_value=0.0, max_value=99.0, step=0.5, key="cfg_impostos_pct",
        help="Ex.: alíquota do Simples/MEI. Se não souber, confirme com seu contador. "
             "As comissões das plataformas ficam na aba 💱 Taxas dos canais.",
    )

    with st.expander("🏪 Dados da loja"):
        st.text_input("Nome da loja", key="cfg_loja_nome")
        st.text_input("Frase de apresentação", key="cfg_loja_slogan")
        st.text_input("Seu WhatsApp", key="cfg_loja_whatsapp", placeholder="(11) 98888-7777")
        st.text_input("Instagram", key="cfg_loja_instagram", placeholder="@minhaloja3d")
        st.text_input("Chave Pix", key="cfg_loja_pix")
        st.text_input("Endereço da loja on-line", key="cfg_loja_url", placeholder="https://minhaloja3d.streamlit.app")
        st.color_picker("Cor da loja e do catálogo", key="cfg_loja_cor")
        st.checkbox("Loja aberta para pedidos", key="cfg_loja_aberta")
        st.text_input("Aviso no topo da loja", key="cfg_loja_aviso", placeholder="Ex.: Pedidos de Natal até 15/12!")

    if st.button("💾 Salvar configurações", width="stretch", type="primary"):
        db.salvar_config({**custos_cfg(), "impostos_pct": impostos(), **loja()})
        st.toast("Configurações salvas.")

    with st.expander("🗄️ Backup dos dados"):
        st.caption(f"Banco em uso: **{db.descricao_banco()}**")
        st.caption(
            "O backup é um arquivo único com produtos, fotos, clientes, encomendas e estoque. "
            "Também serve para levar os dados do computador para a nuvem."
        )
        if st.button("Preparar backup", width="stretch"):
            with st.spinner("Gerando backup..."):
                st.session_state.backup = db.gerar_backup()
        if "backup" in st.session_state:
            st.download_button(
                "⬇️ Baixar backup",
                data=st.session_state.backup,
                file_name=f"precificador3d_backup_{db.hoje():%Y-%m-%d}.db",
                mime="application/octet-stream",
                width="stretch",
            )
        arquivo = st.file_uploader("Restaurar backup", type=["db"])
        if arquivo is not None:
            confirma = st.checkbox("Entendo que os dados atuais serão substituídos")
            if confirma and st.button("♻️ Restaurar", width="stretch"):
                try:
                    with st.spinner("Restaurando..."):
                        db.restaurar_backup(arquivo.getvalue())
                    st.session_state.aviso = "Backup restaurado."
                    st.rerun()
                except ValueError as erro:
                    st.error(str(erro))

    if not nucleo.acesso_livre() and st.button("🚪 Sair", width="stretch"):
        st.session_state.vendedor_logado = False
        st.rerun()

CUSTOS = custos_cfg()

if "aviso" in st.session_state:
    st.toast(st.session_state.pop("aviso"), icon="✅")

# ----------------------------
# Cabeçalho
# ----------------------------
st.title(f"🖨️ {st.session_state.cfg_loja_nome or 'Precificador 3D'} — Gestão")
encomendas_todas = nucleo.encomendas()
novos = encomendas_todas[encomendas_todas["status"] == "Novo pedido"] if not encomendas_todas.empty else encomendas_todas
if len(novos):
    st.warning(f"🔔 Você tem **{len(novos)} pedido(s) novo(s)** da loja on-line. Veja na aba 📋 Encomendas.")
if nucleo.acesso_livre():
    st.caption("Modo local: sem senha. Na nuvem, configure `ADMIN_SENHA` nos secrets.")

(
    tab_calculo, tab_produtos, tab_encomendas, tab_clientes,
    tab_estoque, tab_painel, tab_catalogo, tab_taxas, tab_ajuda,
) = st.tabs([
    "🧮 Calcular preço", "🛍️ Produtos", "📋 Encomendas", "👥 Clientes",
    "📦 Estoque", "📈 Painel", "📤 Catálogo", "💱 Taxas dos canais", "ℹ️ Ajuda",
])

# ============================================================================
# CALCULAR PREÇO
# ============================================================================
with tab_calculo:
    produtos_df = nucleo.produtos()
    insumos_df = nucleo.insumos(somente_ativos=True)
    filamentos = insumos_df[insumos_df["categoria"] == "Filamento"] if not insumos_df.empty else insumos_df

    if not produtos_df.empty:
        with st.expander("📂 Carregar um produto salvo na calculadora"):
            com_param = produtos_df[produtos_df["parametros_json"].apply(nucleo.tem_texto)]
            if com_param.empty:
                st.caption("Nenhum produto foi salvo a partir da calculadora ainda.")
            else:
                escolha = st.selectbox(
                    "Produto", com_param["id"].tolist(),
                    format_func=lambda i: com_param.set_index("id").loc[i, "nome"],
                )
                if st.button("Carregar dados"):
                    linha = com_param.set_index("id").loc[escolha]
                    params = json.loads(linha["parametros_json"])
                    st.session_state.pc_nome_peca = linha["nome"]
                    for chave in PECA_PADRAO:
                        if chave in params:
                            st.session_state[f"pc_{chave}"] = params[chave]
                    st.rerun()

    st.subheader("1. Dados da peça")
    col1, col2, col3 = st.columns(3)
    with col1:
        nome_peca = st.text_input("Nome da peça", key="pc_nome_peca")
        peso_g = st.number_input("Filamento usado (gramas)", min_value=0.0, step=5.0, key="pc_peso_g")
        if not filamentos.empty:
            st.selectbox(
                "Filamento do estoque (opcional)",
                [None] + filamentos["id"].tolist(),
                format_func=lambda i: "— usar preço da barra lateral —" if i is None
                else f"{filamentos.set_index('id').loc[i, 'nome']} ({dinheiro(filamentos.set_index('id').loc[i, 'custo_unitario'] * 1000)}/kg)",
                key="pc_filamento",
                on_change=usar_filamento,
                help="Usa o custo médio do rolo no estoque e já liga o produto a esse filamento.",
            )
    with col2:
        horas_impressao = st.number_input(
            "Tempo de impressão (horas)", min_value=0.0, step=0.5, key="pc_horas_impressao",
            help="Informe o tempo total de máquina, incluindo impressões que façam parte da mesma peça.",
        )
        margem_pct = st.number_input(
            "Margem de lucro desejada (%)", min_value=0.0, max_value=99.0, step=1.0, key="pc_margem_pct",
            help="Porcentagem do preço de venda que sobra como lucro depois de custos, impostos e comissão da plataforma.",
        )
        canal_calc = st.selectbox("Canal de venda", db.CANAIS_VENDA, key="pc_canal")
    with col3:
        outros_custos = st.number_input(
            "Outros custos por peça (R$)", min_value=0.0, step=1.0, key="pc_outros_custos",
            help="Inclua embalagem, cola, pintura, insertos, ímãs e outros materiais.",
        )
        quantidade = st.number_input("Quantidade de peças iguais", min_value=1, step=1, key="pc_quantidade")

    st.subheader("2. Mão de obra")
    col4, col5 = st.columns(2)
    with col4:
        minutos_preparacao = st.number_input(
            "Preparação e configuração (minutos)", min_value=0, step=5, key="pc_minutos_preparacao",
            help="Ex.: fatiar o arquivo, preparar a mesa e iniciar a impressão.",
        )
    with col5:
        minutos_acabamento = st.number_input(
            "Acabamento por peça (minutos)", min_value=0, step=5, key="pc_minutos_acabamento",
            help="Ex.: retirar suportes, lixar, limpar e embalar.",
        )

    parametros_peca = {
        "peso_g": peso_g,
        "horas_impressao": horas_impressao,
        "minutos_preparacao": minutos_preparacao,
        "minutos_acabamento": minutos_acabamento,
        "outros_custos": outros_custos,
        "margem_pct": margem_pct,
    }
    resultado = nucleo.calcular_precificacao(
        margem_pct=margem_pct, impostos_pct=impostos(), canal=canal_calc, regras=REGRAS,
        **{k: v for k, v in parametros_peca.items() if k != "margem_pct"}, **CUSTOS,
    )

    st.divider()
    if "erro" in resultado:
        st.error(resultado["erro"])
    else:
        st.subheader(f"3. Resultado — {nome_peca or 'Peça sem nome'} ({canal_calc})")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Custo total unitário", dinheiro(resultado["custo_total"]))
        m2.metric("Preço de venda sugerido", dinheiro(resultado["preco_sugerido"]))
        m3.metric("Lucro estimado por peça", dinheiro(resultado["lucro_estimado"]))
        m4.metric("Margem real estimada", pct_br(resultado["margem_real"]))

        d1, d2 = st.columns(2)
        with d1:
            st.markdown("**Detalhamento por peça**")
            detalhamento = pd.DataFrame(
                [
                    ["Filamento (com desperdício)", resultado["custo_filamento"]],
                    ["Energia elétrica", resultado["custo_energia"]],
                    ["Uso, manutenção e desgaste da máquina", resultado["custo_uso_maquina"]],
                    ["Mão de obra", resultado["custo_mao_obra"]],
                    ["Outros custos", resultado["outros_custos"]],
                    ["CUSTO TOTAL", resultado["custo_total"]],
                    ["Impostos sobre a venda", resultado["valor_impostos"]],
                    [f"Comissão/taxa {canal_calc}", resultado["valor_taxas"]],
                    ["Lucro estimado", resultado["lucro_estimado"]],
                ],
                columns=["Item", "Valor (R$)"],
            )
            st.dataframe(detalhamento.style.format({"Valor (R$)": "R$ {:.2f}"}), width="stretch", hide_index=True)
        with d2:
            st.markdown("**Mesmo produto em cada canal** (mesma margem)")
            st.dataframe(
                tabela_canais(resultado["custo_total"], margem_pct), hide_index=True, width="stretch",
                column_config=FORMATO_CANAIS,
            )
            st.caption("As comissões são cobradas por faixa de preço; ajuste na aba 💱 Taxas dos canais.")
            st.markdown(
                f"**Pedido de {quantidade} peça(s):** custo {dinheiro(resultado['custo_total'] * quantidade)} · "
                f"venda {dinheiro(resultado['preco_sugerido'] * quantidade)} · "
                f"lucro {dinheiro(resultado['lucro_estimado'] * quantidade)}"
            )

        with st.expander("📊 Simular outras margens"):
            linhas = []
            for m in [10, 15, 20, 25, 30, 35, 40, 50]:
                sim = nucleo.calcular_precificacao(
                    margem_pct=m, impostos_pct=impostos(), canal=canal_calc, regras=REGRAS,
                    **{k: v for k, v in parametros_peca.items() if k != "margem_pct"}, **CUSTOS,
                )
                if "erro" not in sim:
                    linhas.append({"Margem (%)": m, "Preço sugerido": sim["preco_sugerido"], "Lucro por peça": sim["lucro_estimado"]})
            if linhas:
                sim_df = pd.DataFrame(linhas)
                st.dataframe(sim_df, hide_index=True, width="stretch", column_config={
                    "Preço sugerido": st.column_config.NumberColumn(format="R$ %.2f"),
                    "Lucro por peça": st.column_config.NumberColumn(format="R$ %.2f"),
                })
                st.bar_chart(sim_df.set_index("Margem (%)")[["Preço sugerido"]], color="#2E5A88")

        st.download_button(
            "⬇️ Baixar detalhamento (CSV)",
            data=detalhamento.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
            file_name="precificacao_impressao_3d.csv",
            mime="text/csv",
        )

        st.subheader("4. Salvar")
        s1, s2, s3 = st.columns(3)
        if s1.button("💾 Salvar como novo produto", type="primary", width="stretch"):
            fil_id = st.session_state.get("pc_filamento")
            dialogo_produto(
                None,
                base={
                    "nome": nome_peca,
                    "preco_venda": round(resultado["preco_sugerido"], 2),
                    "custo_unitario": round(resultado["custo_total"], 2),
                    "peso_g": peso_g,
                    "horas_impressao": horas_impressao,
                    "parametros_json": json.dumps(parametros_peca),
                    "_composicao": [{"insumo_id": fil_id, "quantidade": round(resultado["peso_com_perda"], 1)}] if fil_id else [],
                },
            )
        if s2.button("📋 Adicionar a uma encomenda", width="stretch"):
            adicionar_ao_carrinho(nome_peca or "Peça personalizada", quantidade, resultado["preco_sugerido"], resultado["custo_total"])
            st.toast("Item adicionado. Finalize na aba 📋 Encomendas.", icon="📋")
        if not produtos_df.empty:
            with s3.popover("🔄 Atualizar produto existente", width="stretch"):
                alvo = st.selectbox(
                    "Qual produto?", produtos_df["id"].tolist(),
                    format_func=lambda i: produtos_df.set_index("id").loc[i, "nome"], key="alvo_atualizar",
                )
                atualizar_preco = st.checkbox("Atualizar também o preço da loja para o sugerido", value=False)
                if st.button("Atualizar custo"):
                    dados = {
                        "custo_unitario": round(resultado["custo_total"], 2),
                        "peso_g": peso_g,
                        "horas_impressao": horas_impressao,
                        "parametros_json": json.dumps(parametros_peca),
                    }
                    if atualizar_preco:
                        dados["preco_venda"] = round(resultado["preco_sugerido"], 2)
                    db.salvar_produto(dados, alvo)
                    st.session_state.aviso = "Produto atualizado."
                    st.rerun()

        st.caption(
            "Estimativa gerencial, não uma garantia de lucro. Confira os custos reais, o regime tributário, "
            "as comissões vigentes de cada plataforma e o preço praticado no mercado."
        )

# ============================================================================
# PRODUTOS
# ============================================================================
with tab_produtos:
    topo1, topo2 = st.columns([3, 1])
    topo1.subheader("Seus produtos")
    if topo2.button("➕ Novo produto", type="primary", width="stretch"):
        dialogo_produto(None, base={})

    produtos_df = nucleo.produtos()
    if produtos_df.empty:
        st.info(
            "Nenhum produto cadastrado ainda. Use **➕ Novo produto** ou calcule o preço na aba "
            "**🧮 Calcular preço** e clique em **Salvar como novo produto**."
        )
    else:
        f1, f2, f3 = st.columns([2, 2, 1])
        busca = f1.text_input("🔎 Buscar", placeholder="nome, cor, material...")
        cat_sel = f2.selectbox("Categoria", ["Todas"] + db.listar_categorias())
        mostrar_inativos = f3.checkbox("Mostrar inativos", value=False)

        vis = produtos_df.copy()
        if not mostrar_inativos:
            vis = vis[vis["ativo"] == 1]
        if cat_sel != "Todas":
            vis = vis[vis["categoria"] == cat_sel]
        if busca:
            texto = vis[["nome", "descricao", "cores", "material", "categoria"]].fillna("").agg(" ".join, axis=1).str.lower()
            vis = vis[texto.str.contains(busca.lower(), regex=False)]

        alertas = []
        for _, p in produtos_df.iterrows():
            custo_hoje = recalcular_custo(p["parametros_json"])
            if custo_hoje and custo_hoje > p["custo_unitario"] * 1.03:
                alertas.append({
                    "Produto": p["nome"], "Custo salvo": p["custo_unitario"], "Custo hoje": custo_hoje,
                    "Preço na loja": p["preco_venda"], "Margem hoje (%)": margem_direta(p["preco_venda"], custo_hoje),
                })
        if alertas:
            with st.expander(f"⚠️ {len(alertas)} produto(s) com custo maior que o salvo (os custos da barra lateral subiram)"):
                st.dataframe(pd.DataFrame(alertas), hide_index=True, width="stretch", column_config={
                    "Custo salvo": st.column_config.NumberColumn(format="R$ %.2f"),
                    "Custo hoje": st.column_config.NumberColumn(format="R$ %.2f"),
                    "Preço na loja": st.column_config.NumberColumn(format="R$ %.2f"),
                    "Margem hoje (%)": st.column_config.NumberColumn(format="%.1f%%"),
                })
                st.caption("Carregue o produto na calculadora e use **🔄 Atualizar produto existente**.")

        st.caption(f"{len(vis)} produto(s)")
        colunas = st.columns(4)
        for i, (_, p) in enumerate(vis.iterrows()):
            with colunas[i % 4]:
                with st.container(border=True):
                    img = nucleo.miniatura(int(p["id"]), p["atualizado_em"])
                    if img:
                        st.image(img, width="stretch")
                    else:
                        st.markdown(
                            "<div style='aspect-ratio:1;background:#f0f0f0;display:flex;align-items:center;"
                            "justify-content:center;color:#999;border-radius:6px'>sem foto</div>",
                            unsafe_allow_html=True,
                        )
                    selo = "⭐ " if p["destaque"] else ""
                    inativo = " · *inativo*" if not p["ativo"] else ""
                    st.markdown(f"**{selo}{p['nome']}**{inativo}")
                    st.markdown(f"### {dinheiro(p['preco_venda'])}")
                    st.caption(
                        f"Custo {dinheiro(p['custo_unitario'])} · margem {pct_br(margem_direta(p['preco_venda'], p['custo_unitario']), 0)} · "
                        f"{int(p['qtd_vendida'])} vendido(s) · {int(p['qtd_fotos'])} foto(s)"
                    )
                    b1, b2 = st.columns(2)
                    if b1.button("✏️ Editar", key=f"edit_{p['id']}", width="stretch"):
                        dialogo_produto(int(p["id"]))
                    if b2.button("📋 Vender", key=f"vender_{p['id']}", width="stretch", help="Adicionar a uma encomenda"):
                        adicionar_ao_carrinho(p["nome"], 1, p["preco_venda"], p["custo_unitario"], int(p["id"]))
                        st.toast(f"{p['nome']} adicionado. Finalize na aba 📋 Encomendas.", icon="📋")

# ============================================================================
# ENCOMENDAS
# ============================================================================
with tab_encomendas:
    clientes_df = nucleo.clientes()
    produtos_ativos = nucleo.produtos(somente_ativos=True)
    editando = st.session_state.enc_editando
    enc_base = db.obter_encomenda(editando) if editando else {}

    st.subheader(f"✏️ Editando encomenda nº {editando}" if editando else "➕ Nova encomenda")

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
            adicionar_ao_carrinho(p["nome"], qtd_sel, p["preco_venda"], p["custo_unitario"], int(prod_sel))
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
                adicionar_ao_carrinho(desc_p.strip(), qtd_p, preco_p, custo_p)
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
            index=db.CANAIS_VENDA.index(enc_base["canal"]) if enc_base.get("canal") in db.CANAIS_VENDA else 0,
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
        limpar_carrinho()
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
            limpar_carrinho()
            st.session_state.aviso = f"Encomenda nº {numero} salva."
            st.session_state.enc_detalhe = numero
            st.rerun()

    st.divider()
    st.subheader("📋 Encomendas registradas")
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
        lucro_enc = enc["lucro_bruto"] - (enc["subtotal"] - enc["desconto"]) * impostos() / 100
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
            enc_dict, itens_sel.to_dict("records"), st.session_state.cfg_loja_nome, st.session_state.cfg_loja_pix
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

# ============================================================================
# CLIENTES
# ============================================================================
with tab_clientes:
    st.subheader("Clientes")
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

# ============================================================================
# ESTOQUE
# ============================================================================
with tab_estoque:
    st.subheader("Estoque de materiais")
    insumos_df = nucleo.insumos()

    n1, n2, n3 = st.columns(3)
    with n1.expander("➕ Novo insumo", expanded=insumos_df.empty):
        with st.form("novo_insumo", clear_on_submit=True):
            nome_i = st.text_input("Nome *", placeholder="PLA Preto Voolt / Saquinho 10x15 / Argola chaveiro")
            cat_i = st.selectbox("Categoria", db.CATEGORIAS_INSUMO)
            un_i = st.selectbox("Unidade", UNIDADES, help="Filamento: use gramas (g). Saquinhos e argolas: unidades (un).")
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
                "unidade": st.column_config.SelectboxColumn("Unidade", options=UNIDADES, required=True),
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

# ============================================================================
# PAINEL DE VENDAS
# ============================================================================
with tab_painel:
    st.subheader("Painel de vendas")
    encomendas = nucleo.encomendas()
    if encomendas.empty:
        st.info("Registre encomendas para ver o painel.")
    else:
        hoje = db.hoje()
        periodos = {
            "Este mês": (hoje.replace(day=1), hoje),
            "Últimos 30 dias": (hoje - timedelta(days=30), hoje),
            "Últimos 90 dias": (hoje - timedelta(days=90), hoje),
            "Este ano": (hoje.replace(month=1, day=1), hoje),
            "Tudo": (hoje.replace(year=2000, month=1, day=1), hoje.replace(year=2100)),
        }
        periodo = st.columns([2, 3])[0].selectbox("Período", list(periodos), index=0)
        ini, fim = periodos[periodo]

        vendas = encomendas[~encomendas["status"].isin(db.STATUS_NAO_VENDA)].copy()
        vendas["lucro"] = vendas["lucro_bruto"] - (vendas["subtotal"] - vendas["desconto"]) * impostos() / 100
        vendas_per = vendas[(vendas["data_pedido"] >= ini.isoformat()) & (vendas["data_pedido"] <= fim.isoformat())]

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Faturamento", dinheiro(float(vendas_per["total"].sum())))
        m2.metric("Lucro estimado", dinheiro(float(vendas_per["lucro"].sum())))
        m3.metric("Comissões pagas", dinheiro(float(vendas_per["taxa_canal"].sum())))
        m4.metric("Encomendas", len(vendas_per))
        m5.metric("A receber (total)", dinheiro(float(encomendas["a_receber"].sum())))
        st.caption(
            "Faturamento inclui frete. O lucro desconta custo de produção, descontos, comissões das plataformas e impostos. "
            "Novos pedidos, orçamentos e canceladas não entram."
        )

        abertas = encomendas[~encomendas["status"].isin(["Entregue", "Cancelada", "Orçamento", "Novo pedido"])]
        atrasadas = abertas[abertas["data_entrega"].notna() & (abertas["data_entrega"] < hoje.isoformat())]
        proximas = abertas[
            abertas["data_entrega"].notna()
            & (abertas["data_entrega"] >= hoje.isoformat())
            & (abertas["data_entrega"] <= (hoje + timedelta(days=7)).isoformat())
        ]
        aguardando = encomendas[encomendas["status"].isin(["Novo pedido", "Orçamento"])]
        insumos_df = nucleo.insumos(somente_ativos=True)
        repor = insumos_df[insumos_df["quantidade"] <= insumos_df["estoque_minimo"]] if not insumos_df.empty else insumos_df
        al1, al2, al3, al4 = st.columns(4)
        with al1.container(border=True):
            st.markdown(f"**⏰ Atrasadas: {len(atrasadas)}**")
            for _, r in atrasadas.head(6).iterrows():
                st.caption(f"Nº {r['id']} · {r['cliente']} · era {data_br(r['data_entrega'])}")
        with al2.container(border=True):
            st.markdown(f"**📅 Entregas em 7 dias: {len(proximas)}**")
            for _, r in proximas.sort_values("data_entrega").head(6).iterrows():
                st.caption(f"Nº {r['id']} · {r['cliente']} · {data_br(r['data_entrega'])} · {r['status']}")
        with al3.container(border=True):
            st.markdown(f"**🔔 Novos pedidos e orçamentos: {len(aguardando)}**")
            for _, r in aguardando.head(6).iterrows():
                st.caption(f"Nº {r['id']} · {r['cliente']} · {dinheiro(r['total'])} · {r['status']}")
        with al4.container(border=True):
            st.markdown(f"**📦 Materiais para repor: {len(repor)}**")
            for _, r in repor.head(6).iterrows():
                st.caption(f"{r['nome']} · {r['quantidade']:.0f} {r['unidade']}")

        st.markdown("#### Faturamento e lucro por mês")
        if vendas.empty:
            st.caption("Sem vendas confirmadas ainda.")
        else:
            vendas["mes"] = vendas["data_pedido"].str[:7]
            por_mes = vendas.groupby("mes")[["total", "lucro"]].sum().tail(12)
            por_mes.columns = ["Faturamento", "Lucro estimado"]
            st.bar_chart(por_mes, stack=False, color=["#2E5A88", "#5FB49C"])

        c1, c2 = st.columns(2)
        with c1:
            st.markdown("#### Produtos mais vendidos (período)")
            if not vendas_per.empty:
                itens_per = nucleo.itens(tuple(int(i) for i in vendas_per["id"]))
                itens_per = itens_per.assign(receita=itens_per["quantidade"] * itens_per["preco_unitario"])
                top = (
                    itens_per.groupby("descricao")[["quantidade", "receita"]].sum()
                    .sort_values("receita", ascending=False).head(10).reset_index()
                )
                st.dataframe(top, hide_index=True, width="stretch", column_config={
                    "descricao": "Produto", "quantidade": "Qtd.",
                    "receita": st.column_config.ProgressColumn("Receita", format="R$ %.2f", min_value=0, max_value=float(top["receita"].max() or 1)),
                })
            else:
                st.caption("Sem vendas no período.")
        with c2:
            st.markdown("#### Resultado por canal (período)")
            if not vendas_per.empty:
                por_canal = (
                    vendas_per.assign(canal=vendas_per["canal"].fillna("Outro"))
                    .groupby("canal").agg(pedidos=("id", "count"), faturamento=("total", "sum"),
                                         comissoes=("taxa_canal", "sum"), lucro=("lucro", "sum"))
                    .sort_values("faturamento", ascending=False).reset_index()
                )
                por_canal["margem"] = por_canal["lucro"] / (por_canal["faturamento"].where(por_canal["faturamento"] > 0)) * 100
                st.dataframe(por_canal, hide_index=True, width="stretch", column_config={
                    "canal": "Canal", "pedidos": "Pedidos",
                    "faturamento": st.column_config.NumberColumn("Faturamento", format="R$ %.2f"),
                    "comissoes": st.column_config.NumberColumn("Comissões", format="R$ %.2f"),
                    "lucro": st.column_config.NumberColumn("Lucro", format="R$ %.2f"),
                    "margem": st.column_config.NumberColumn("Margem", format="%.1f%%"),
                })
            else:
                st.caption("Sem vendas no período.")

        st.download_button(
            "⬇️ Exportar encomendas (CSV para Excel)",
            data=encomendas.drop(columns=["cliente_whatsapp"]).to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
            file_name=f"encomendas_{hoje:%Y-%m-%d}.csv",
            mime="text/csv",
        )

# ============================================================================
# CATÁLOGO
# ============================================================================
with tab_catalogo:
    st.subheader("Catálogo para enviar aos clientes")
    ativos = nucleo.produtos(somente_ativos=True)
    if ativos.empty:
        st.info("Cadastre produtos ativos (com fotos!) para montar o catálogo.")
    else:
        nomes = dict(zip(ativos["id"], ativos["nome"]))
        escolhidos = st.multiselect("Produtos no catálogo", ativos["id"].tolist(), default=ativos["id"].tolist(), format_func=lambda i: nomes[i])
        sem_foto = ativos[(ativos["id"].isin(escolhidos)) & (ativos["qtd_fotos"] == 0)]
        if not sem_foto.empty:
            st.warning("Sem foto: " + ", ".join(sem_foto["nome"]) + ". Catálogos com foto vendem muito mais.")

        o1, o2 = st.columns(2)
        contato_padrao = " · ".join(x for x in (st.session_state.cfg_loja_whatsapp, st.session_state.cfg_loja_instagram) if x)
        contato = o1.text_input("Contato no cabeçalho", value=contato_padrao)
        mostrar_desc = o2.checkbox("Mostrar descrições", value=True)
        lista_prod = ativos[ativos["id"].isin(escolhidos)].sort_values(["categoria", "nome"], na_position="last").to_dict("records")

        if lista_prod:
            st.markdown("##### 1. Arquivos")
            f1, f2 = st.columns(2)
            with f1:
                if st.button("📄 Gerar PDF", width="stretch", type="primary"):
                    with st.spinner("Montando o PDF..."):
                        st.session_state.cat_pdf = catalogo.gerar_pdf(
                            lista_prod, st.session_state.cfg_loja_nome, contato, st.session_state.cfg_loja_cor, mostrar_desc,
                        )
                if "cat_pdf" in st.session_state:
                    st.download_button("⬇️ Baixar catálogo em PDF", st.session_state.cat_pdf,
                                       file_name=f"catalogo_{db.hoje():%Y-%m-%d}.pdf", mime="application/pdf", width="stretch")
                st.caption("Ideal para anexar no WhatsApp ou imprimir.")
            with f2:
                if st.button("🌐 Gerar página HTML", width="stretch"):
                    st.session_state.cat_html = catalogo.gerar_html(
                        lista_prod, st.session_state.cfg_loja_nome, contato,
                        st.session_state.cfg_loja_whatsapp, st.session_state.cfg_loja_cor,
                    )
                if "cat_html" in st.session_state:
                    st.download_button("⬇️ Baixar página do catálogo", st.session_state.cat_html.encode("utf-8"),
                                       file_name="catalogo.html", mime="text/html", width="stretch")
                st.caption("Funciona sem internet, com botão “Quero este” para o WhatsApp.")

            st.markdown("##### 2. Mensagem para o WhatsApp")
            saudacao = st.text_input("Saudação", value="Olá! Segue nosso catálogo de peças em impressão 3D 😊")
            rodape = st.text_input("Rodapé", value="Fazemos peças personalizadas sob encomenda. Me chame para um orçamento!")
            msg = catalogo.mensagem_catalogo(lista_prod, st.session_state.cfg_loja_nome, saudacao, rodape, st.session_state.cfg_loja_url)
            st.code(msg, language=None)
            if not st.session_state.cfg_loja_url:
                st.caption("Dica: preencha o *Endereço da loja on-line* na barra lateral para o link da loja entrar na mensagem.")

            clientes_df = nucleo.clientes()
            com_whats = clientes_df[clientes_df["whatsapp"].apply(nucleo.tem_texto)].set_index("id")
            w1, w2 = st.columns(2)
            destino_cli = w1.selectbox(
                "Enviar para cliente cadastrado", [None] + com_whats.index.tolist(),
                format_func=lambda i: "— escolha —" if i is None else f"{com_whats.loc[i, 'nome']} ({com_whats.loc[i, 'whatsapp']})",
            )
            destino_num = w2.text_input("…ou digite um número", placeholder="(11) 98888-7777")
            numero = destino_num or (com_whats.loc[destino_cli, "whatsapp"] if destino_cli else "")
            if numero:
                st.link_button("💬 Abrir WhatsApp com a mensagem", catalogo.link_whatsapp(numero, msg), type="primary")
                st.caption("O WhatsApp abre com o texto pronto. Depois é só anexar o PDF na conversa.")
            else:
                st.link_button("💬 Abrir WhatsApp e escolher o contato lá", catalogo.link_whatsapp("", msg))

# ============================================================================
# TAXAS DOS CANAIS
# ============================================================================
with tab_taxas:
    st.subheader("Comissões e taxas de cada canal")
    st.write(
        "Cada linha é uma faixa de preço. Por peça vendida a plataforma cobra **% sobre o preço + valor fixo** "
        "(o fixo nunca passa da metade do preço da peça). Deixe *Até (R$)* vazio na última faixa."
    )
    st.warning(
        "Os valores iniciais são referências pesquisadas em dezembro de 2026 (Shopee desde 01/10/2026, "
        "TikTok Shop desde 15/07/2026, Mercado Livre Clássico 12% e Premium 17% com envio próprio). "
        "As plataformas mudam as regras com frequência, e a comissão do Mercado Livre varia por categoria: "
        "confira na central do vendedor de cada uma e ajuste aqui."
    )
    regras_df = pd.DataFrame(REGRAS)[["canal", "ate", "pct", "fixo"]].astype({"ate": "float", "pct": "float", "fixo": "float"})
    editadas = st.data_editor(
        regras_df,
        key=f"regras_{st.session_state.tabela_v}",
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "canal": st.column_config.SelectboxColumn("Canal", options=db.CANAIS_VENDA, required=True),
            "ate": st.column_config.NumberColumn("Até (R$)", format="R$ %.2f", min_value=0.0),
            "pct": st.column_config.NumberColumn("Comissão (%)", format="%.2f%%", min_value=0.0, max_value=100.0, required=True),
            "fixo": st.column_config.NumberColumn("Fixo por peça (R$)", format="R$ %.2f", min_value=0.0, required=True),
        },
    )
    r1, r2 = st.columns(2)
    if r1.button("💾 Salvar taxas", type="primary"):
        novas = []
        for _, r in editadas.dropna(subset=["canal"]).iterrows():
            novas.append({
                "canal": r["canal"], "ate": None if pd.isna(r["ate"]) else float(r["ate"]),
                "pct": float(r["pct"] if pd.notna(r["pct"]) else 0), "fixo": float(r["fixo"] if pd.notna(r["fixo"]) else 0),
            })
        db.salvar_config({"regras_canais": novas})
        st.session_state.tabela_v += 1
        st.session_state.aviso = "Taxas salvas."
        st.rerun()
    if r2.button("↩️ Voltar aos valores de referência"):
        db.salvar_config({"regras_canais": nucleo.REGRAS_PADRAO})
        st.session_state.tabela_v += 1
        st.session_state.aviso = "Taxas restauradas."
        st.rerun()

    st.markdown("#### Simulador rápido")
    s1, s2 = st.columns(2)
    preco_sim = s1.number_input("Preço de venda (R$)", min_value=0.0, value=50.0, step=1.0)
    custo_sim = s2.number_input("Custo da peça (R$)", min_value=0.0, value=20.0, step=1.0)
    linhas = []
    for canal in db.CANAIS_VENDA:
        taxa = nucleo.taxa_item(preco_sim, canal, REGRAS)
        imp = preco_sim * impostos() / 100
        linhas.append({"Canal": canal, "Comissão": taxa, "Impostos": imp, "Você recebe": preco_sim - taxa,
                       "Lucro": preco_sim - taxa - imp - custo_sim,
                       "Margem": nucleo.margem_real(preco_sim, custo_sim, impostos(), canal, REGRAS)})
    st.dataframe(pd.DataFrame(linhas), hide_index=True, width="stretch", column_config={
        "Comissão": st.column_config.NumberColumn(format="R$ %.2f"),
        "Impostos": st.column_config.NumberColumn(format="R$ %.2f"),
        "Você recebe": st.column_config.NumberColumn(format="R$ %.2f"),
        "Lucro": st.column_config.NumberColumn(format="R$ %.2f"),
        "Margem": st.column_config.NumberColumn(format="%.1f%%"),
    })
    st.caption("Não inclui frete pago pelo vendedor, anúncios patrocinados nem programas opcionais (ex.: Programa de Taxas de Envio do TikTok Shop).")

# ============================================================================
# AJUDA
# ============================================================================
with tab_ajuda:
    st.subheader("Fluxo de trabalho sugerido")
    st.markdown(
        """
        1. **Configure** custos e dados da loja na barra lateral e clique em **💾 Salvar configurações**.
        2. **Cadastre o estoque** (📦): filamentos em gramas, saquinhos, argolas, caixas...
        3. **Calcule** o preço de uma peça, escolha o filamento do estoque e clique em **Salvar como novo produto**.
           Adicione fotos, cores e os materiais usados por unidade.
        4. **Divulgue a loja on-line**: o endereço do app abre direto na vitrine. Coloque na bio do Instagram/TikTok.
        5. **Pedidos da loja** chegam como *🔔 Novo pedido* em 📋 Encomendas. Confirme com o cliente pelo WhatsApp.
        6. **Vendas da Shopee, Mercado Livre e TikTok Shop**: registre em 📋 Encomendas escolhendo o canal.
           A comissão é calculada sozinha (ou digite a do extrato).
        7. **Atualize a situação** (Confirmada → Em produção → Pronta → Entregue). Em produção, o estoque baixa sozinho.
        8. **Acompanhe** lucro por canal, atrasos e materiais para repor no 📈 Painel.
        9. **Baixe um backup** de vez em quando (barra lateral → 🗄️ Backup).
        """
    )
    st.subheader("Fórmula do preço sugerido")
    st.markdown(
        """
        `Preço = (Custo + taxa fixa da plataforma) ÷ (1 − margem − impostos − comissão da plataforma)`

        Como Shopee, Mercado Livre e TikTok Shop cobram por **faixa de preço**, o app testa cada faixa e escolhe o
        menor preço que realmente entrega a margem desejada.
        """
    )
    st.warning(
        "Não confunda margem com acréscimo sobre o custo. Para ter 30% de margem, divida o custo por 0,70 "
        "(antes de impostos e comissões). Isso é diferente de somar 30% ao custo."
    )
