"""Peças compartilhadas pelas páginas da área do vendedor."""

from __future__ import annotations

import html
import json

import pandas as pd
import streamlit as st

import db
import nucleo
from nucleo import dinheiro, pct_br

CANAIS_COMPARACAO = ["Site", "Shopee", "Mercado Livre", "Mercado Livre Premium", "TikTok Shop"]
UNIDADES = ["g", "un", "m", "ml", "kg"]
COR = "#2E5A88"

FORMATO_MOEDA = st.column_config.NumberColumn(format="R$ %.2f")
FORMATO_CANAIS = {
    "Preço sugerido": FORMATO_MOEDA,
    "Comissão": FORMATO_MOEDA,
    "Lucro por peça": FORMATO_MOEDA,
    "Margem com o preço atual": st.column_config.NumberColumn(format="%.1f%%"),
}


# ----------------------------------------------------------------------------
# Estado da sessão
# ----------------------------------------------------------------------------
def iniciar_estado() -> None:
    if st.session_state.get("gestao_iniciada"):
        return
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


def cfg() -> dict:
    return nucleo.config_producao()


def regras() -> list[dict]:
    return nucleo.regras_canais()


def impostos() -> float:
    return cfg()["impostos_pct"]


def margem_direta(preco: float, custo: float) -> float:
    return nucleo.margem_real(preco, custo, impostos(), nucleo.CANAL_DIRETO, regras())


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
    # usa a versão editada na tela de Encomendas uma única vez; depois, o carrinho atualizado
    atual = st.session_state.pop("carrinho_editado", st.session_state.carrinho)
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


def custo_produto(p) -> float:
    """Custo atual (pelo estoque) quando o produto veio da precificação; senão, o custo salvo."""
    atual = nucleo.custo_atual_produto(p, cfg(), nucleo.insumos())
    return atual if atual is not None else float(p["custo_unitario"] or 0)


def tabela_canais(custo: float, margem: float, preco_atual: float | None = None) -> pd.DataFrame:
    linhas = []
    for canal in CANAIS_COMPARACAO:
        sugerido = nucleo.preco_para_margem(custo, margem, impostos(), canal, regras())
        linha = {"Canal": canal}
        if sugerido:
            linha["Preço sugerido"] = sugerido
            linha["Comissão"] = nucleo.taxa_item(sugerido, canal, regras())
            linha["Lucro por peça"] = sugerido * margem / 100
        if preco_atual:
            linha["Margem com o preço atual"] = nucleo.margem_real(preco_atual, custo, impostos(), canal, regras())
        linhas.append(linha)
    return pd.DataFrame(linhas)


# ----------------------------------------------------------------------------
# Visual
# ----------------------------------------------------------------------------
CSS = f"""
<style>
  [data-testid="stAppDeployButton"], #MainMenu {{display: none;}}
  .block-container {{padding-top: 3.6rem; padding-bottom: 3rem; max-width: 1280px;}}
  h1, h2, h3 {{letter-spacing: -0.01em;}}
  [data-testid="stMetric"] {{
      background: #FFFFFF; border: 1px solid #E5E8EE; border-radius: 12px;
      padding: 14px 16px; box-shadow: 0 1px 2px rgba(16, 24, 40, .04);
  }}
  [data-testid="stMetricLabel"] p {{color: #667085; font-size: .82rem; font-weight: 500;}}
  [data-testid="stMetricValue"] {{font-size: 1.45rem; font-weight: 650; color: #101828;}}
  [data-testid="stSidebar"] {{background: #F7F8FA; border-right: 1px solid #E5E8EE;}}
  .cab {{display: flex; align-items: center; gap: 14px; margin: 0 0 18px;}}
  .cab-icone {{font-size: 1.6rem; width: 48px; height: 48px; border-radius: 12px; display: flex;
               align-items: center; justify-content: center; background: {COR}14;}}
  .cab h1 {{font-size: 1.55rem; margin: 0; padding: 0; color: #101828;}}
  .cab p {{margin: 2px 0 0; color: #667085; font-size: .92rem;}}
  .marca {{display: flex; align-items: center; gap: 10px; padding: 4px 2px 10px;}}
  .marca-logo {{width: 36px; height: 36px; border-radius: 10px; background: {COR}; color: #fff;
                display: flex; align-items: center; justify-content: center; font-weight: 700;}}
  .marca b {{font-size: .98rem; color: #101828;}}
  .status {{font-size: .78rem; font-weight: 600; padding: 2px 8px; border-radius: 999px;}}
  .status.ok {{background: #E7F6EC; color: #1E7B3A;}}
  .status.off {{background: #FDECEC; color: #B42318;}}
  .resumo {{display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin: 6px 0 4px;}}
  .resumo div {{background: #FFFFFF; border: 1px solid #E5E8EE; border-radius: 10px; padding: 8px 10px;}}
  .resumo small {{display: block; color: #667085; font-size: .72rem;}}
  .resumo span {{font-weight: 650; font-size: 1.02rem; color: #101828;}}
  .resumo .alerta span {{color: #B42318;}}
  .secao {{font-size: .74rem; text-transform: uppercase; letter-spacing: .06em; color: #667085;
           font-weight: 600; margin: 14px 0 4px;}}
</style>
"""


def estilo() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def cabecalho(titulo: str, subtitulo: str = "", icone: str = "") -> None:
    st.markdown(
        f'<div class="cab"><div class="cab-icone">{icone}</div><div><h1>{titulo}</h1>'
        f'<p>{subtitulo}</p></div></div>',
        unsafe_allow_html=True,
    )
    if "aviso" in st.session_state:
        st.toast(st.session_state.pop("aviso"), icon="✅")


def logo_svg(nome: str) -> str:
    inicial = html.escape((nome or "L")[:1].upper())
    nome = html.escape(nome or "Minha Loja 3D")
    largura = 60 + 11 * len(nome)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{largura}" height="40" viewBox="0 0 {largura} 40">'
        f'<rect width="40" height="40" rx="10" fill="{COR}"/>'
        f'<text x="20" y="27" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="20" '
        f'font-weight="700" fill="#fff">{inicial}</text>'
        f'<text x="52" y="27" font-family="Helvetica, Arial, sans-serif" font-size="19" font-weight="700" '
        f'fill="#101828">{nome}</text></svg>'
    )


def barra_lateral() -> None:
    """Identidade da loja e um resumo do negócio. Parâmetros ficam em Configurações."""
    loja = nucleo.dados_loja()
    st.logo(logo_svg(loja["loja_nome"]), size="large")
    enc = nucleo.encomendas()
    ins = nucleo.insumos(somente_ativos=True)
    hoje = db.hoje()
    with st.sidebar:
        aberta = bool(loja["loja_aberta"])
        st.markdown(
            f'<div class="secao">Loja <span class="status {"ok" if aberta else "off"}">'
            f'{"● aberta" if aberta else "● fechada"}</span></div>',
            unsafe_allow_html=True,
        )
        if enc.empty:
            novos = producao = atrasadas = 0
            a_receber = fat_mes = 0.0
        else:
            novos = int((enc["status"] == "Novo pedido").sum())
            producao = int(enc["status"].isin(["Confirmada", "Em produção", "Pronta"]).sum())
            abertas = enc[~enc["status"].isin(["Entregue", "Cancelada", "Orçamento", "Novo pedido"])]
            atrasadas = int((abertas["data_entrega"].notna() & (abertas["data_entrega"] < hoje.isoformat())).sum())
            a_receber = float(enc["a_receber"].sum())
            vendas = enc[~enc["status"].isin(db.STATUS_NAO_VENDA)]
            fat_mes = float(vendas.loc[vendas["data_pedido"] >= hoje.replace(day=1).isoformat(), "total"].sum())
        repor = int((ins["quantidade"] <= ins["estoque_minimo"]).sum()) if not ins.empty else 0

        def card(rotulo, valor, alerta=False):
            return f'<div class="{"alerta" if alerta else ""}"><small>{rotulo}</small><span>{valor}</span></div>'

        st.markdown('<div class="secao">Resumo</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="resumo">'
            + card("Pedidos novos", novos, novos > 0)
            + card("Em andamento", producao)
            + card("Atrasadas", atrasadas, atrasadas > 0)
            + card("Repor estoque", repor, repor > 0)
            + card("Vendas no mês", dinheiro(fat_mes))
            + card("A receber", dinheiro(a_receber))
            + "</div>",
            unsafe_allow_html=True,
        )
        st.caption(f"Banco: {db.descricao_banco()}")
        if not nucleo.acesso_livre() and st.button("Sair", icon=":material/logout:", width="stretch"):
            st.session_state.vendedor_logado = False
            st.rerun()


# ----------------------------------------------------------------------------
# Janela de cadastro/edição de produto
# ----------------------------------------------------------------------------
@st.dialog("Produto", width="large")
def dialogo_produto(produto_id: int | None = None, base: dict | None = None):
    p = db.obter_produto(produto_id) if produto_id else dict(base or {})
    categorias = db.listar_categorias()
    lista_insumos = nucleo.insumos(somente_ativos=True)
    rotulos = {int(r["id"]): rotulo_insumo(r) for _, r in lista_insumos.iterrows()}
    ids_por_rotulo = {v: k for k, v in rotulos.items()}
    veio_da_precificacao = nucleo.tem_texto(p.get("parametros_json"))
    custo_estoque = nucleo.custo_atual_produto(p, cfg(), nucleo.insumos()) if veio_da_precificacao else None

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
            "Categoria", value=p.get("categoria") or "",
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
        custo_inicial = custo_estoque if custo_estoque is not None else float(p.get("custo_unitario") or 0)
        custo = c8.number_input(
            "Custo unitário (R$)", min_value=0.0, value=round(float(custo_inicial), 2), step=0.5,
            disabled=veio_da_precificacao,
            help="Calculado pela Precificação com o custo atual do estoque." if veio_da_precificacao else None,
        )
        ativo = c9.checkbox("Ativo na loja", value=bool(p.get("ativo", 1)))
        destaque = c10.checkbox("⭐ Destaque", value=bool(p.get("destaque", 0)))

        st.markdown("**Materiais usados por unidade** (baixa automática no estoque)")
        if veio_da_precificacao:
            st.caption("Definidos na Precificação. Para mudar, carregue o produto lá e salve de novo.")
        elif not rotulos:
            st.caption("Cadastre materiais em Estoque para preencher aqui.")
        composicao = st.data_editor(
            comp_inicial,
            num_rows="fixed" if veio_da_precificacao else "dynamic",
            disabled=veio_da_precificacao,
            width="stretch",
            hide_index=True,
            key=f"comp_{produto_id}_{st.session_state.get('prod_v', 0)}",
            column_config={
                "insumo": st.column_config.SelectboxColumn("Material", options=list(rotulos.values()), required=True),
                "quantidade": st.column_config.NumberColumn("Quantidade por peça", min_value=0.0, step=1.0, format="%.2f"),
            },
        )
        novas_fotos = st.file_uploader("Adicionar fotos", type=["jpg", "jpeg", "png", "webp"], accept_multiple_files=True)
        salvar = st.form_submit_button("Salvar produto", type="primary", icon=":material/save:")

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
            "custo_unitario": round(custo_inicial if veio_da_precificacao else custo, 2),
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

    custo_ref = custo_inicial if veio_da_precificacao else custo
    if preco or custo_ref:
        with st.expander("Margem e preço sugerido em cada canal", icon=":material/storefront:"):
            alvo = json.loads(p["parametros_json"]).get("margem_pct", 30) if veio_da_precificacao else 30
            st.dataframe(tabela_canais(custo_ref, alvo, preco), hide_index=True, width="stretch", column_config=FORMATO_CANAIS)
            st.caption(f"Preço sugerido para {pct_br(alvo, 0)} de margem, já descontando comissão e impostos.")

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
        with st.expander("Excluir produto", icon=":material/delete:"):
            st.write("As encomendas antigas continuam registradas com a descrição do item.")
            if st.checkbox("Confirmo que quero excluir este produto"):
                if st.button("Excluir definitivamente", type="secondary"):
                    db.excluir_produto(produto_id)
                    st.session_state.aviso = "Produto excluído."
                    st.rerun()
