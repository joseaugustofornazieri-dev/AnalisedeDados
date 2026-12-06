"""Funções compartilhadas entre a loja e a área de gestão."""

from __future__ import annotations

import hmac
import json
import os

import pandas as pd
import streamlit as st

import db

# ----------------------------------------------------------------------------
# Taxas por canal de venda
# ----------------------------------------------------------------------------
# Cada canal tem faixas de preço. Para cada item vendido cobra-se:
#   percentual × preço  +  valor fixo por item (limitado à metade do preço do item)
# "ate" é o maior preço da faixa (None = sem limite).
# Valores de referência pesquisados em dez/2026. As plataformas mudam as regras
# com frequência: confira sempre na central do vendedor e ajuste na aba de taxas.
REGRAS_PADRAO = [
    # Shopee (CNPJ e CPF até 450 pedidos/90 dias), regra vigente desde 01/10/2026
    {"canal": "Shopee", "ate": 79.99, "pct": 20.0, "fixo": 4.50},
    {"canal": "Shopee", "ate": 99.99, "pct": 14.0, "fixo": 16.0},
    {"canal": "Shopee", "ate": 199.99, "pct": 14.0, "fixo": 20.0},
    {"canal": "Shopee", "ate": None, "pct": 14.0, "fixo": 26.0},
    # Mercado Livre Clássico (10% a 14% conforme categoria) com envio próprio/Flex
    {"canal": "Mercado Livre", "ate": 28.99, "pct": 12.0, "fixo": 6.25},
    {"canal": "Mercado Livre", "ate": 49.99, "pct": 12.0, "fixo": 6.50},
    {"canal": "Mercado Livre", "ate": 78.99, "pct": 12.0, "fixo": 6.75},
    {"canal": "Mercado Livre", "ate": None, "pct": 12.0, "fixo": 0.0},
    # Mercado Livre Premium (15% a 19% conforme categoria)
    {"canal": "Mercado Livre Premium", "ate": 28.99, "pct": 17.0, "fixo": 6.25},
    {"canal": "Mercado Livre Premium", "ate": 49.99, "pct": 17.0, "fixo": 6.50},
    {"canal": "Mercado Livre Premium", "ate": 78.99, "pct": 17.0, "fixo": 6.75},
    {"canal": "Mercado Livre Premium", "ate": None, "pct": 17.0, "fixo": 0.0},
    # TikTok Shop, regra vigente desde 15/07/2026 (sem o Programa de Taxas de Envio)
    {"canal": "TikTok Shop", "ate": 49.99, "pct": 10.0, "fixo": 4.0},
    {"canal": "TikTok Shop", "ate": None, "pct": 6.0, "fixo": 6.0},
    # Vendas diretas: coloque aqui a taxa da maquininha/link de pagamento, se houver
    {"canal": "WhatsApp", "ate": None, "pct": 0.0, "fixo": 0.0},
    {"canal": "Instagram", "ate": None, "pct": 0.0, "fixo": 0.0},
    {"canal": "Site", "ate": None, "pct": 0.0, "fixo": 0.0},
    {"canal": "Feira/Evento", "ate": None, "pct": 0.0, "fixo": 0.0},
    {"canal": "Indicação", "ate": None, "pct": 0.0, "fixo": 0.0},
    {"canal": "Outro", "ate": None, "pct": 0.0, "fixo": 0.0},
]
CANAL_DIRETO = "Site"


def _faixas(canal: str, regras: list[dict]) -> list[dict]:
    faixas = [r for r in regras if r["canal"] == canal]
    return sorted(faixas, key=lambda r: float("inf") if r["ate"] in (None, "") or pd.isna(r["ate"]) else r["ate"])


def _limite(r) -> float:
    return float("inf") if r["ate"] in (None, "") or pd.isna(r["ate"]) else float(r["ate"])


def taxa_item(preco: float, canal: str, regras: list[dict]) -> float:
    """Quanto a plataforma cobra por UMA unidade vendida a esse preço."""
    for r in _faixas(canal, regras):
        if preco <= _limite(r) + 1e-9:
            return preco * r["pct"] / 100 + min(r["fixo"], preco / 2)
    return 0.0


def taxa_pedido(itens: list[dict], canal: str, regras: list[dict], desconto: float = 0.0) -> float:
    total = 0.0
    subtotal = sum(i["quantidade"] * i["preco_unitario"] for i in itens) or 1
    for i in itens:
        # desconto rateado entre os itens, pois as plataformas cobram sobre o preço com desconto
        preco = i["preco_unitario"] * (1 - desconto / subtotal)
        total += taxa_item(preco, canal, regras) * i["quantidade"]
    return round(total, 2)


def preco_para_margem(custo: float, margem_pct: float, impostos_pct: float, canal: str,
                      regras: list[dict]) -> float | None:
    """Menor preço que entrega a margem desejada naquele canal (respeitando as faixas).

    Em cada faixa a conta tem solução direta; testamos essas soluções e também o
    início de cada faixa, e ficamos com o menor preço que realmente atinge a margem.
    """
    faixas = _faixas(canal, regras) or [{"ate": None, "pct": 0.0, "fixo": 0.0}]
    candidatos = []
    inicio = 0.01
    for r in faixas:
        base = 1 - (margem_pct + impostos_pct + r["pct"]) / 100
        opcoes = [inicio]
        if base > 0:
            opcoes.append((custo + r["fixo"]) / base)  # taxa fixa cheia
        if base > 0.5:
            opcoes.append(custo / (base - 0.5))  # taxa fixa limitada à metade do preço
        for p in opcoes:
            if p > 0:
                lucro = p - custo - p * impostos_pct / 100 - taxa_item(p, canal, regras)
                if lucro >= p * margem_pct / 100 - 0.005:
                    candidatos.append(p)
        inicio = _limite(r) + 0.01
    return min(candidatos) if candidatos else None


def margem_real(preco: float, custo: float, impostos_pct: float, canal: str, regras: list[dict]) -> float:
    if not preco:
        return 0.0
    lucro = preco - custo - preco * impostos_pct / 100 - taxa_item(preco, canal, regras)
    return lucro / preco * 100


# ----------------------------------------------------------------------------
# Cálculo de custo
# ----------------------------------------------------------------------------
# Parâmetros de produção (página Configurações). O preço do filamento aqui só é
# usado quando a peça não aponta um filamento do estoque.
CFG_PADRAO = {
    "preco_kg": 90.0,
    "desperdicio_pct": 10.0,
    "consumo_w": 150.0,
    "tarifa_kwh": 0.95,
    "custo_maquina_hora": 1.50,
    "valor_hora_mao_obra": 25.0,
    "impostos_pct": 0.0,
}


def config_producao() -> dict:
    salvo = config_salva()
    return {k: float(salvo.get(k, v)) for k, v in CFG_PADRAO.items()}


def _eh_filamento(insumo) -> bool:
    return str(insumo.get("categoria") or "") == "Filamento"


def custo_materiais(materiais: list[dict], insumos_df: pd.DataFrame, desperdicio_pct: float,
                    quantidade_pecas: int = 1) -> pd.DataFrame:
    """Custo de cada material usado em UMA peça, com o custo médio atual do estoque.

    materiais: [{"insumo_id": 3, "quantidade": 85}] (quantidade na unidade do insumo).
    Filamentos recebem o percentual de perda (suportes, purga, falhas).
    """
    colunas = ["insumo_id", "Material", "Categoria", "Unidade", "Qtd. por peça", "Custo unitário",
               "Custo por peça", "Em estoque", "Dá para fazer"]
    if insumos_df is None or insumos_df.empty or not materiais:
        return pd.DataFrame(columns=colunas)
    base = insumos_df.set_index("id")
    linhas = []
    for m in materiais:
        iid = m.get("insumo_id")
        qtd = float(m.get("quantidade") or 0)
        if iid is None or qtd <= 0 or iid not in base.index:
            continue
        ins = base.loc[iid]
        fator = 1 + desperdicio_pct / 100 if _eh_filamento(ins) else 1
        qtd_real = qtd * fator
        saldo = float(ins["quantidade"] or 0)
        linhas.append({
            "insumo_id": int(iid),
            "Material": ins["nome"],
            "Categoria": ins["categoria"],
            "Unidade": ins["unidade"],
            "Qtd. por peça": qtd_real,
            "Custo unitário": float(ins["custo_unitario"] or 0),
            "Custo por peça": qtd_real * float(ins["custo_unitario"] or 0),
            "Em estoque": saldo,
            "Dá para fazer": int(max(saldo, 0) // qtd_real) if qtd_real else 0,
        })
    return pd.DataFrame(linhas, columns=colunas)


LIMITE_FILAMENTO_KG = 500.0  # acima disso por kg, quase certamente o cadastro está errado


def custo_por_kg(insumo) -> float | None:
    """Preço por kg de um filamento, conforme a unidade cadastrada."""
    un = str(insumo.get("unidade") or "")
    c = float(insumo.get("custo_unitario") or 0)
    return c * 1000 if un == "g" else c if un == "kg" else None


def filamentos_suspeitos(insumos_df: pd.DataFrame) -> pd.DataFrame:
    """Filamentos com custo por kg fora da realidade (ex.: rolo cadastrado como 1 grama)."""
    if insumos_df is None or insumos_df.empty:
        return insumos_df
    fil = insumos_df[insumos_df["categoria"] == "Filamento"].copy()
    if fil.empty:
        return fil
    fil["custo_kg"] = fil.apply(lambda r: custo_por_kg(r), axis=1)
    return fil[fil["custo_kg"].fillna(0) > LIMITE_FILAMENTO_KG]


def custo_peca(parametros: dict, cfg: dict, insumos_df: pd.DataFrame | None) -> dict:
    """Custo completo de UMA peça: materiais do estoque + energia + máquina + mão de obra.

    Aceita o formato antigo (peso_g sem lista de materiais): nesse caso o filamento é
    calculado pelo preço por kg padrão das Configurações.
    """
    materiais = parametros.get("materiais") or []
    tabela = custo_materiais(materiais, insumos_df, cfg["desperdicio_pct"])
    if not tabela.empty:
        fil = tabela[tabela["Categoria"] == "Filamento"]
        custo_filamento = float(fil["Custo por peça"].sum())
        peso_com_perda = float(fil.loc[fil["Unidade"] == "g", "Qtd. por peça"].sum()
                               + fil.loc[fil["Unidade"] == "kg", "Qtd. por peça"].sum() * 1000)
        custo_outros_materiais = float(tabela.loc[tabela["Categoria"] != "Filamento", "Custo por peça"].sum())
    else:
        peso_com_perda = float(parametros.get("peso_g") or 0) * (1 + cfg["desperdicio_pct"] / 100)
        custo_filamento = peso_com_perda / 1000 * cfg["preco_kg"]
        custo_outros_materiais = 0.0
    horas = float(parametros.get("horas_impressao") or 0)
    custo_energia = cfg["consumo_w"] / 1000 * horas * cfg["tarifa_kwh"]
    custo_uso_maquina = horas * cfg["custo_maquina_hora"]
    horas_mao_obra = (float(parametros.get("minutos_preparacao") or 0) + float(parametros.get("minutos_acabamento") or 0)) / 60
    custo_mao_obra = horas_mao_obra * cfg["valor_hora_mao_obra"]
    outros_custos = float(parametros.get("outros_custos") or 0)
    custo_total = custo_filamento + custo_outros_materiais + custo_energia + custo_uso_maquina + custo_mao_obra + outros_custos
    return {
        "materiais": tabela,
        "peso_com_perda": peso_com_perda,
        "custo_filamento": custo_filamento,
        "custo_outros_materiais": custo_outros_materiais,
        "custo_energia": custo_energia,
        "custo_uso_maquina": custo_uso_maquina,
        "horas_mao_obra": horas_mao_obra,
        "custo_mao_obra": custo_mao_obra,
        "outros_custos": outros_custos,
        "custo_total": custo_total,
        "pecas_possiveis": int(tabela["Dá para fazer"].min()) if not tabela.empty else None,
    }


def precificar(parametros: dict, cfg: dict, insumos_df, margem_pct: float, canal: str, regras: list[dict]) -> dict:
    r = custo_peca(parametros, cfg, insumos_df)
    preco = preco_para_margem(r["custo_total"], margem_pct, cfg["impostos_pct"], canal, regras)
    if preco is None:
        return {
            **r,
            "erro": (
                "Não existe preço que entregue essa margem neste canal: a soma da margem, "
                "dos impostos e da comissão da plataforma passa de 100%. Reduza a margem."
            ),
        }
    valor_impostos = preco * cfg["impostos_pct"] / 100
    valor_taxas = taxa_item(preco, canal, regras)
    lucro = preco - r["custo_total"] - valor_impostos - valor_taxas
    return {
        **r,
        "preco_sugerido": preco,
        "valor_impostos": valor_impostos,
        "valor_taxas": valor_taxas,
        "lucro_estimado": lucro,
        "margem_real": lucro / preco * 100 if preco else 0,
    }


def custo_atual_produto(produto, cfg: dict, insumos_df) -> float | None:
    """Custo de um produto salvo, refeito com o custo médio atual do estoque."""
    params = produto.get("parametros_json") if isinstance(produto, dict) else produto["parametros_json"]
    if not tem_texto(params):
        return None
    try:
        return custo_peca(json.loads(params), cfg, insumos_df)["custo_total"]
    except (TypeError, ValueError, KeyError):
        return None


def simular_venda(itens: list[dict], canal: str, regras: list[dict], impostos_pct: float,
                  desconto: float = 0.0, frete_cobrado: float = 0.0, frete_pago: float = 0.0,
                  outros: float = 0.0) -> dict:
    """itens: [{descricao, quantidade, preco_unitario, custo_unitario}]."""
    subtotal = sum(i["quantidade"] * i["preco_unitario"] for i in itens)
    custo = sum(i["quantidade"] * i["custo_unitario"] for i in itens)
    receita = subtotal - desconto
    comissao = taxa_pedido(itens, canal, regras, desconto) if itens else 0.0
    impostos = receita * impostos_pct / 100
    lucro = receita - comissao - impostos - custo - frete_pago - outros
    return {
        "subtotal": subtotal,
        "receita": receita,
        "total_cliente": receita + frete_cobrado,
        "comissao": comissao,
        "impostos": impostos,
        "custo": custo,
        "frete_pago": frete_pago,
        "outros": outros,
        "lucro": lucro,
        "margem": lucro / receita * 100 if receita else 0.0,
        "voce_recebe": receita + frete_cobrado - comissao,
    }


def necessidade_materiais(itens: list[dict], composicoes_df: pd.DataFrame, insumos_df: pd.DataFrame) -> pd.DataFrame:
    """Materiais que um conjunto de itens consome, comparado com o saldo do estoque."""
    colunas = ["Material", "Unidade", "Necessário", "Em estoque", "Falta"]
    if composicoes_df is None or composicoes_df.empty or insumos_df is None or insumos_df.empty:
        return pd.DataFrame(columns=colunas)
    total: dict[int, float] = {}
    for i in itens:
        if not i.get("produto_id"):
            continue
        comp = composicoes_df[composicoes_df["produto_id"] == i["produto_id"]]
        for _, c in comp.iterrows():
            total[int(c["insumo_id"])] = total.get(int(c["insumo_id"]), 0) + c["quantidade"] * i["quantidade"]
    base = insumos_df.set_index("id")
    linhas = []
    for iid, qtd in total.items():
        if iid in base.index:
            saldo = float(base.loc[iid, "quantidade"])
            linhas.append({"Material": base.loc[iid, "nome"], "Unidade": base.loc[iid, "unidade"],
                           "Necessário": qtd, "Em estoque": saldo, "Falta": max(qtd - saldo, 0)})
    return pd.DataFrame(linhas, columns=colunas)


# ----------------------------------------------------------------------------
# Formatação
# ----------------------------------------------------------------------------
def dinheiro(valor: float) -> str:
    texto = f"R$ {valor:,.2f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def pct_br(valor: float, casas: int = 1) -> str:
    return f"{valor:.{casas}f}%".replace(".", ",")


def data_br(iso) -> str:
    if iso is None or (not isinstance(iso, str) and pd.isna(iso)) or not str(iso):
        return ""
    iso = str(iso)
    return f"{iso[8:10]}/{iso[5:7]}/{iso[0:4]}"


def tem_texto(v) -> bool:
    return isinstance(v, str) and v.strip() != ""


# ----------------------------------------------------------------------------
# Banco, secrets e cache
# ----------------------------------------------------------------------------
def segredo(chave: str, padrao=None):
    try:
        if chave in st.secrets:
            return st.secrets[chave]
    except Exception:  # sem arquivo de secrets
        pass
    return os.environ.get(chave, padrao)


def limpar_cache() -> None:
    st.cache_data.clear()


def preparar_banco() -> None:
    db.configurar(segredo("DATABASE_URL"))
    db.ao_escrever(limpar_cache)


@st.cache_data(ttl=600, show_spinner=False)
def config_salva() -> dict:
    return db.carregar_config()


@st.cache_data(ttl=600, show_spinner=False)
def produtos(somente_ativos: bool = False) -> pd.DataFrame:
    return db.listar_produtos(somente_ativos)


@st.cache_data(ttl=600, show_spinner=False)
def foto(produto_id: int, versao: str | None) -> bytes | None:
    """A 'versao' (data de atualização do produto) invalida o cache quando a foto muda."""
    return db.foto_principal(produto_id)


@st.cache_data(ttl=600, show_spinner=False)
def fotos(produto_id: int, versao: str | None) -> list[dict]:
    return db.listar_fotos(produto_id)


@st.cache_data(ttl=600, show_spinner=False)
def encomendas() -> pd.DataFrame:
    return db.listar_encomendas()


@st.cache_data(ttl=600, show_spinner=False)
def clientes() -> pd.DataFrame:
    return db.listar_clientes()


@st.cache_data(ttl=600, show_spinner=False)
def insumos(somente_ativos: bool = False) -> pd.DataFrame:
    return db.listar_insumos(somente_ativos)


@st.cache_data(ttl=600, show_spinner=False)
def composicoes() -> pd.DataFrame:
    return db.listar_composicoes()


@st.cache_data(ttl=600, show_spinner=False)
def itens(encomenda_ids: tuple | None = None) -> pd.DataFrame:
    return db.listar_itens(list(encomenda_ids) if encomenda_ids is not None else None)


LOJA_PADRAO = {
    "loja_nome": "Minha Loja 3D",
    "loja_slogan": "Peças em impressão 3D feitas sob encomenda",
    "loja_whatsapp": "",
    "loja_instagram": "",
    "loja_pix": "",
    "loja_cor": "#2E5A88",
    "loja_aberta": True,
    "loja_aviso": "",
    "loja_url": "",
}


def dados_loja() -> dict:
    salvo = config_salva()
    return {k: salvo.get(k, v) for k, v in LOJA_PADRAO.items()}


def regras_canais() -> list[dict]:
    return config_salva().get("regras_canais", REGRAS_PADRAO)


# ----------------------------------------------------------------------------
# Acesso do vendedor
# ----------------------------------------------------------------------------
def senha_configurada() -> str | None:
    s = segredo("ADMIN_SENHA")
    return str(s) if s else None


def acesso_livre() -> bool:
    """Sem senha e sem banco na nuvem (uso local no computador): não pede login."""
    return senha_configurada() is None and not db.eh_postgres()


def conferir_senha(tentativa: str) -> bool:
    senha = senha_configurada()
    return bool(senha) and hmac.compare_digest(tentativa.encode(), senha.encode())


def eh_vendedor() -> bool:
    return acesso_livre() or st.session_state.get("vendedor_logado", False)


@st.cache_data(ttl=3600, show_spinner=False, max_entries=500)
def miniatura(produto_id: int, versao: str | None, lado: int = 600) -> bytes | None:
    """Foto principal recortada em quadrado: deixa os cartões da vitrine alinhados."""
    import io

    from PIL import Image

    b = foto(produto_id, versao)
    if not b:
        return None
    img = Image.open(io.BytesIO(b)).convert("RGB")
    w, h = img.size
    m = min(w, h)
    img = img.crop(((w - m) // 2, (h - m) // 2, (w - m) // 2 + m, (h - m) // 2 + m)).resize((lado, lado))
    saida = io.BytesIO()
    img.save(saida, format="JPEG", quality=82)
    return saida.getvalue()
