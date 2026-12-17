"""Camada de banco de dados do Precificador 3D.

Funciona com dois bancos, sem mudar nada no resto do app:

* **Supabase / PostgreSQL** (nuvem): quando existe `DATABASE_URL` nos *secrets*
  do Streamlit ou nas variáveis de ambiente. É o modo usado no Streamlit Cloud.
* **SQLite** (arquivo local `dados/precificador3d.db`): quando não há
  `DATABASE_URL`. Bom para rodar no seu computador.

As fotos ficam no próprio banco. O backup é sempre um arquivo SQLite, então dá
para levar os dados do computador para a nuvem (e vice-versa).
"""

from __future__ import annotations

import io
import json
import os
import re
import sqlite3
import tempfile
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from PIL import Image, ImageOps
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import URL, Engine, make_url

FUSO = ZoneInfo("America/Sao_Paulo")
PASTA_DADOS = Path(os.environ.get("PRECIFICADOR_DADOS", Path(__file__).parent / "dados"))
CAMINHO_SQLITE = PASTA_DADOS / "precificador3d.db"

STATUS_ENCOMENDA = [
    "Novo pedido",
    "Orçamento",
    "Confirmada",
    "Em produção",
    "Pronta",
    "Entregue",
    "Cancelada",
]
# Situações que não contam como venda (ainda não confirmadas ou desistências)
STATUS_NAO_VENDA = ["Novo pedido", "Orçamento", "Cancelada"]
# A partir destas situações os materiais já saíram do estoque
STATUS_CONSOME_ESTOQUE = ["Em produção", "Pronta", "Entregue"]

STATUS_PAGAMENTO = ["Pendente", "Sinal pago", "Pago"]
FORMAS_PAGAMENTO = ["Pix", "Dinheiro", "Cartão de crédito", "Cartão de débito", "Boleto", "Pago na plataforma", "Outro"]
CANAIS_VENDA = [
    "WhatsApp", "Instagram", "Site", "Shopee", "Mercado Livre", "Mercado Livre Premium",
    "TikTok Shop", "Feira/Evento", "Indicação", "Outro",
]
CATEGORIAS_INSUMO = ["Filamento", "Embalagem", "Acessório", "Tinta/Acabamento", "Outro"]

TABELAS = [  # ordem respeita as chaves estrangeiras
    "config", "clientes", "produtos", "fotos", "insumos", "produto_insumos",
    "encomendas", "itens_encomenda", "movimentacoes",
]


def agora() -> str:
    return datetime.now(FUSO).isoformat(timespec="seconds")


def hoje() -> date:
    return datetime.now(FUSO).date()


# ----------------------------------------------------------------------------
# Conexão
# ----------------------------------------------------------------------------
_engine: Engine | None = None
_url_atual: str | None = None
_ganchos_escrita: list = []


# Regiões em que o Supabase oferece o "pooler" (endereço compatível com IPv4).
# A ordem só define a velocidade: o app testa uma por uma até achar a do projeto.
_REGIOES_SUPABASE = [
    "sa-east-1", "us-east-1", "us-east-2", "us-west-1", "us-west-2", "ca-central-1",
    "eu-central-1", "eu-west-1", "eu-west-2", "eu-west-3", "eu-north-1", "eu-central-2",
    "ap-southeast-1", "ap-southeast-2", "ap-northeast-1", "ap-northeast-2", "ap-south-1",
]


def _normalizar(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def _candidatos(url: str) -> list[URL]:
    """Endereços a testar. A conexão direta do Supabase (db.<projeto>.supabase.co) só
    funciona em IPv6, e o Streamlit Cloud usa IPv4. Nesse caso, também testamos o
    "Session pooler" do mesmo projeto, reaproveitando usuário e senha já informados."""
    original = make_url(_normalizar(url))
    host = original.host or ""
    m = re.fullmatch(r"db\.([a-z0-9]+)\.supabase\.co", host)
    if not m:
        return [original]
    ref = m.group(1)
    usuario = original.username or "postgres"
    if "." not in usuario:
        usuario = f"{usuario}.{ref}"
    hosts = []
    fixo = os.environ.get("SUPABASE_POOLER_HOST", "").strip()
    if fixo:
        hosts.append(fixo)
    for regiao in _REGIOES_SUPABASE:
        for cluster in ("aws-0", "aws-1"):
            hosts.append(f"{cluster}-{regiao}.pooler.supabase.com")
    return [original] + [original.set(host=h, port=5432, username=usuario) for h in hosts]


class BancoIndisponivel(RuntimeError):
    """O banco não respondeu (ex.: projeto do Supabase pausado por falta de uso)."""


def _criar_engine_postgres(url: str) -> Engine:
    import time

    ultimo_erro = None
    limite = time.monotonic() + 25  # não deixa o visitante esperando minutos
    for candidato in _candidatos(url):
        if time.monotonic() > limite:
            break
        eng = create_engine(
            candidato, pool_size=3, max_overflow=2, pool_pre_ping=True, pool_recycle=300,
            connect_args={"connect_timeout": 5},
        )
        try:
            with eng.connect() as con:
                con.execute(text("SELECT 1"))
            return eng
        except Exception as erro:  # endereço errado ou inacessível: tenta o próximo
            ultimo_erro = erro
            eng.dispose()
            if "password authentication failed" in str(erro):
                break  # achou o projeto, mas a senha está errada: não adianta continuar
    texto = str(ultimo_erro)
    if "password authentication failed" in texto:
        raise BancoIndisponivel("A senha do banco nos secrets está errada.") from ultimo_erro
    if "tenant/user" in texto or "not found" in texto or "timeout" in texto.lower() or "could not translate" in texto:
        raise BancoIndisponivel(
            "O banco do Supabase não respondeu. Se o projeto ficou 7 dias sem uso, ele é pausado: "
            "abra o painel do Supabase e clique em Resume project."
        ) from ultimo_erro
    raise ultimo_erro


def configurar(url: str | None = None) -> None:
    """Define qual banco usar. Sem URL, usa o SQLite local."""
    global _engine, _url_atual
    url = (url or os.environ.get("DATABASE_URL") or "").strip()
    if _engine is not None and url == _url_atual:
        return
    if url:
        _engine = _criar_engine_postgres(url)
    else:
        PASTA_DADOS.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(f"sqlite:///{CAMINHO_SQLITE}")
        event.listen(_engine, "connect", lambda con, _: con.execute("PRAGMA foreign_keys = ON"))
    _url_atual = url
    inicializar()


def engine() -> Engine:
    if _engine is None:
        configurar()
    return _engine


def eh_postgres() -> bool:
    return engine().dialect.name == "postgresql"


def descricao_banco() -> str:
    return "Supabase (PostgreSQL na nuvem)" if eh_postgres() else f"SQLite local ({CAMINHO_SQLITE.name})"


def ao_escrever(funcao) -> None:
    """Registra uma função chamada depois de qualquer gravação (usada para limpar o cache)."""
    if funcao not in _ganchos_escrita:
        _ganchos_escrita.append(funcao)


@contextmanager
def conectar(escrita: bool = False):
    with engine().begin() as con:
        yield con
    if escrita:
        for f in _ganchos_escrita:
            f()


def _ler(sql: str, params: dict | None = None) -> pd.DataFrame:
    with conectar() as con:
        return pd.read_sql_query(text(sql), con, params=params or {})


def _inserir(con, tabela: str, dados: dict) -> int:
    colunas = ", ".join(dados)
    marcadores = ", ".join(f":{k}" for k in dados)
    return con.execute(
        text(f"INSERT INTO {tabela} ({colunas}) VALUES ({marcadores}) RETURNING id"), dados
    ).scalar_one()


def _atualizar(con, tabela: str, dados: dict, id_: int) -> None:
    if not dados:
        return
    atrib = ", ".join(f"{k} = :{k}" for k in dados)
    con.execute(text(f"UPDATE {tabela} SET {atrib} WHERE id = :_id"), {**dados, "_id": id_})


# ----------------------------------------------------------------------------
# Esquema
# ----------------------------------------------------------------------------
def _ddl(pg: bool) -> list[str]:
    PK = "BIGSERIAL PRIMARY KEY" if pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    FK = "BIGINT" if pg else "INTEGER"
    NUM = "DOUBLE PRECISION" if pg else "REAL"
    BLOB = "BYTEA" if pg else "BLOB"
    return [
        "CREATE TABLE IF NOT EXISTS config (chave TEXT PRIMARY KEY, valor TEXT NOT NULL)",
        f"""CREATE TABLE IF NOT EXISTS clientes (
            id {PK}, nome TEXT NOT NULL, whatsapp TEXT, email TEXT, cidade TEXT,
            observacoes TEXT, criado_em TEXT)""",
        f"""CREATE TABLE IF NOT EXISTS produtos (
            id {PK}, nome TEXT NOT NULL, categoria TEXT, descricao TEXT, material TEXT,
            cores TEXT, dimensoes TEXT, prazo_dias INTEGER,
            preco_venda {NUM} NOT NULL DEFAULT 0, custo_unitario {NUM} NOT NULL DEFAULT 0,
            peso_g {NUM}, horas_impressao {NUM}, parametros_json TEXT,
            ativo INTEGER NOT NULL DEFAULT 1, destaque INTEGER NOT NULL DEFAULT 0,
            criado_em TEXT, atualizado_em TEXT)""",
        f"""CREATE TABLE IF NOT EXISTS fotos (
            id {PK}, produto_id {FK} NOT NULL REFERENCES produtos(id) ON DELETE CASCADE,
            imagem {BLOB} NOT NULL, ordem INTEGER NOT NULL DEFAULT 0)""",
        f"""CREATE TABLE IF NOT EXISTS insumos (
            id {PK}, nome TEXT NOT NULL, categoria TEXT, unidade TEXT NOT NULL DEFAULT 'un',
            quantidade {NUM} NOT NULL DEFAULT 0, estoque_minimo {NUM} NOT NULL DEFAULT 0,
            custo_unitario {NUM} NOT NULL DEFAULT 0, observacoes TEXT,
            ativo INTEGER NOT NULL DEFAULT 1, criado_em TEXT)""",
        f"""CREATE TABLE IF NOT EXISTS produto_insumos (
            id {PK}, produto_id {FK} NOT NULL REFERENCES produtos(id) ON DELETE CASCADE,
            insumo_id {FK} NOT NULL REFERENCES insumos(id) ON DELETE CASCADE,
            quantidade {NUM} NOT NULL DEFAULT 0)""",
        f"""CREATE TABLE IF NOT EXISTS encomendas (
            id {PK}, cliente_id {FK} REFERENCES clientes(id) ON DELETE SET NULL,
            data_pedido TEXT NOT NULL, data_entrega TEXT,
            status TEXT NOT NULL DEFAULT 'Orçamento', status_pagamento TEXT NOT NULL DEFAULT 'Pendente',
            forma_pagamento TEXT, canal TEXT, valor_pago {NUM} NOT NULL DEFAULT 0,
            desconto {NUM} NOT NULL DEFAULT 0, frete {NUM} NOT NULL DEFAULT 0,
            taxa_canal {NUM} NOT NULL DEFAULT 0, estoque_baixado INTEGER NOT NULL DEFAULT 0,
            observacoes TEXT, criado_em TEXT)""",
        f"""CREATE TABLE IF NOT EXISTS itens_encomenda (
            id {PK}, encomenda_id {FK} NOT NULL REFERENCES encomendas(id) ON DELETE CASCADE,
            produto_id {FK} REFERENCES produtos(id) ON DELETE SET NULL,
            descricao TEXT NOT NULL, quantidade INTEGER NOT NULL DEFAULT 1,
            preco_unitario {NUM} NOT NULL DEFAULT 0, custo_unitario {NUM} NOT NULL DEFAULT 0)""",
        f"""CREATE TABLE IF NOT EXISTS movimentacoes (
            id {PK}, insumo_id {FK} NOT NULL REFERENCES insumos(id) ON DELETE CASCADE,
            data TEXT NOT NULL, tipo TEXT NOT NULL, quantidade {NUM} NOT NULL,
            custo_unitario {NUM}, encomenda_id {FK} REFERENCES encomendas(id) ON DELETE SET NULL,
            observacao TEXT)""",
        "CREATE INDEX IF NOT EXISTS idx_fotos_produto ON fotos(produto_id)",
        "CREATE INDEX IF NOT EXISTS idx_itens_encomenda ON itens_encomenda(encomenda_id)",
        "CREATE INDEX IF NOT EXISTS idx_encomendas_data ON encomendas(data_pedido)",
        "CREATE INDEX IF NOT EXISTS idx_mov_insumo ON movimentacoes(insumo_id)",
        "CREATE INDEX IF NOT EXISTS idx_prod_insumos ON produto_insumos(produto_id)",
    ]


# Colunas adicionadas depois da primeira versão (bancos antigos recebem-nas automaticamente)
_MIGRACOES = {
    "encomendas": {
        "taxa_canal": "{NUM} NOT NULL DEFAULT 0",
        "estoque_baixado": "INTEGER NOT NULL DEFAULT 0",
    },
}


def _criar_esquema(eng: Engine) -> None:
    pg = eng.dialect.name == "postgresql"
    with eng.begin() as con:
        for comando in _ddl(pg):
            con.execute(text(comando))
        existentes = {t: {c["name"] for c in inspect(con).get_columns(t)} for t in _MIGRACOES}
        for tabela, colunas in _MIGRACOES.items():
            for coluna, tipo in colunas.items():
                if coluna not in existentes[tabela]:
                    tipo = tipo.format(NUM="DOUBLE PRECISION" if pg else "REAL")
                    con.execute(text(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}"))
        if pg:
            # Protege as tabelas da API pública do Supabase. O app conecta como
            # dono do banco e não é afetado; a "anon key" fica sem acesso.
            for tabela in TABELAS:
                con.execute(text(f"ALTER TABLE {tabela} ENABLE ROW LEVEL SECURITY"))


def inicializar() -> None:
    _criar_esquema(engine())


# ----------------------------------------------------------------------------
# Configurações
# ----------------------------------------------------------------------------
def carregar_config() -> dict:
    with conectar() as con:
        linhas = con.execute(text("SELECT chave, valor FROM config")).all()
    return {l.chave: json.loads(l.valor) for l in linhas}


def salvar_config(valores: dict) -> None:
    with conectar(escrita=True) as con:
        for chave, valor in valores.items():
            con.execute(
                text(
                    "INSERT INTO config (chave, valor) VALUES (:c, :v) "
                    "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor"
                ),
                {"c": chave, "v": json.dumps(valor)},
            )


# ----------------------------------------------------------------------------
# Fotos
# ----------------------------------------------------------------------------
def preparar_imagem(arquivo_bytes: bytes, lado_max: int = 1200) -> bytes:
    """Corrige a rotação, reduz o tamanho e converte para JPEG."""
    img = Image.open(io.BytesIO(arquivo_bytes))
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        fundo = Image.new("RGB", img.size, (255, 255, 255))
        fundo.paste(img, mask=img.split()[-1])
        img = fundo
    img = img.convert("RGB")
    img.thumbnail((lado_max, lado_max))
    saida = io.BytesIO()
    img.save(saida, format="JPEG", quality=82, optimize=True)
    return saida.getvalue()


def _tocar_produto(con, produto_id: int) -> None:
    con.execute(text("UPDATE produtos SET atualizado_em = :t WHERE id = :i"), {"t": agora(), "i": produto_id})


def adicionar_fotos(produto_id: int, lista_bytes: list[bytes]) -> None:
    with conectar(escrita=True) as con:
        proxima = con.execute(
            text("SELECT COALESCE(MAX(ordem), -1) + 1 FROM fotos WHERE produto_id = :p"), {"p": produto_id}
        ).scalar_one()
        for i, b in enumerate(lista_bytes):
            con.execute(
                text("INSERT INTO fotos (produto_id, imagem, ordem) VALUES (:p, :img, :o)"),
                {"p": produto_id, "img": preparar_imagem(b), "o": proxima + i},
            )
        _tocar_produto(con, produto_id)


def listar_fotos(produto_id: int) -> list[dict]:
    with conectar() as con:
        linhas = con.execute(
            text("SELECT id, imagem FROM fotos WHERE produto_id = :p ORDER BY ordem, id"), {"p": produto_id}
        ).all()
    return [{"id": l.id, "imagem": bytes(l.imagem)} for l in linhas]


def foto_principal(produto_id: int) -> bytes | None:
    with conectar() as con:
        l = con.execute(
            text("SELECT imagem FROM fotos WHERE produto_id = :p ORDER BY ordem, id LIMIT 1"), {"p": produto_id}
        ).first()
    return bytes(l.imagem) if l else None


def excluir_foto(foto_id: int) -> None:
    with conectar(escrita=True) as con:
        pid = con.execute(text("SELECT produto_id FROM fotos WHERE id = :i"), {"i": foto_id}).scalar()
        con.execute(text("DELETE FROM fotos WHERE id = :i"), {"i": foto_id})
        if pid:
            _tocar_produto(con, pid)


def tornar_foto_principal(produto_id: int, foto_id: int) -> None:
    with conectar(escrita=True) as con:
        con.execute(text("UPDATE fotos SET ordem = ordem + 1 WHERE produto_id = :p"), {"p": produto_id})
        con.execute(text("UPDATE fotos SET ordem = 0 WHERE id = :i"), {"i": foto_id})
        _tocar_produto(con, produto_id)


# ----------------------------------------------------------------------------
# Produtos
# ----------------------------------------------------------------------------
CAMPOS_PRODUTO = [
    "nome", "categoria", "descricao", "material", "cores", "dimensoes", "prazo_dias",
    "preco_venda", "custo_unitario", "peso_g", "horas_impressao", "parametros_json",
    "ativo", "destaque",
]


def salvar_produto(dados: dict, produto_id: int | None = None) -> int:
    dados = {k: v for k, v in dados.items() if k in CAMPOS_PRODUTO}
    dados["atualizado_em"] = agora()
    with conectar(escrita=True) as con:
        if produto_id is None:
            dados["criado_em"] = dados["atualizado_em"]
            return _inserir(con, "produtos", dados)
        _atualizar(con, "produtos", dados, produto_id)
        return produto_id


def listar_produtos(somente_ativos: bool = False) -> pd.DataFrame:
    filtro = "WHERE p.ativo = 1" if somente_ativos else ""
    return _ler(
        f"""
        SELECT p.*,
               COALESCE(f.qtd_fotos, 0) AS qtd_fotos,
               COALESCE(v.qtd_vendida, 0) AS qtd_vendida
          FROM produtos p
          LEFT JOIN (SELECT produto_id, COUNT(*) AS qtd_fotos FROM fotos GROUP BY produto_id) f
                 ON f.produto_id = p.id
          LEFT JOIN (SELECT i.produto_id, SUM(i.quantidade) AS qtd_vendida
                       FROM itens_encomenda i JOIN encomendas e ON e.id = i.encomenda_id
                      WHERE e.status NOT IN ('Cancelada', 'Orçamento', 'Novo pedido')
                      GROUP BY i.produto_id) v
                 ON v.produto_id = p.id
          {filtro}
         ORDER BY p.destaque DESC, (p.categoria IS NULL), p.categoria, p.nome
        """
    )


def obter_produto(produto_id: int) -> dict | None:
    with conectar() as con:
        l = con.execute(text("SELECT * FROM produtos WHERE id = :i"), {"i": produto_id}).mappings().first()
    return dict(l) if l else None


def excluir_produto(produto_id: int) -> None:
    with conectar(escrita=True) as con:
        con.execute(text("DELETE FROM produtos WHERE id = :i"), {"i": produto_id})


def listar_categorias() -> list[str]:
    df = _ler("SELECT DISTINCT categoria FROM produtos WHERE categoria IS NOT NULL AND categoria <> '' ORDER BY 1")
    return df["categoria"].tolist()


# ----------------------------------------------------------------------------
# Clientes
# ----------------------------------------------------------------------------
CAMPOS_CLIENTE = ["nome", "whatsapp", "email", "cidade", "observacoes"]


def salvar_cliente(dados: dict, cliente_id: int | None = None) -> int:
    dados = {k: dados.get(k) for k in CAMPOS_CLIENTE}
    with conectar(escrita=True) as con:
        if cliente_id is None:
            return _inserir(con, "clientes", {**dados, "criado_em": agora()})
        _atualizar(con, "clientes", dados, cliente_id)
        return cliente_id


def buscar_cliente_por_whatsapp(whatsapp: str) -> int | None:
    """Encontra um cliente comparando só os dígitos (ignora DDI 55, espaços e traços)."""
    alvo = "".join(c for c in whatsapp if c.isdigit())[-11:]
    if len(alvo) < 10:
        return None
    df = _ler("SELECT id, whatsapp FROM clientes WHERE whatsapp IS NOT NULL")
    for _, r in df.iterrows():
        if "".join(c for c in r["whatsapp"] if c.isdigit())[-11:] == alvo:
            return int(r["id"])
    return None


def listar_clientes() -> pd.DataFrame:
    df = _ler(
        """
        SELECT c.*, COALESCE(e.pedidos, 0) AS pedidos, e.ultimo_pedido
          FROM clientes c
          LEFT JOIN (SELECT cliente_id, COUNT(*) AS pedidos, MAX(data_pedido) AS ultimo_pedido
                       FROM encomendas WHERE status <> 'Cancelada' GROUP BY cliente_id) e
                 ON e.cliente_id = c.id
        """
    )
    return df.sort_values("nome", key=lambda s: s.str.lower()).reset_index(drop=True)


def excluir_cliente(cliente_id: int) -> None:
    with conectar(escrita=True) as con:
        con.execute(text("DELETE FROM clientes WHERE id = :i"), {"i": cliente_id})


# ----------------------------------------------------------------------------
# Estoque de insumos (filamento, saquinhos, argolas...)
# ----------------------------------------------------------------------------
CAMPOS_INSUMO = ["nome", "categoria", "unidade", "estoque_minimo", "custo_unitario", "observacoes", "ativo"]


def salvar_insumo(dados: dict, insumo_id: int | None = None) -> int:
    dados = {k: v for k, v in dados.items() if k in CAMPOS_INSUMO}
    with conectar(escrita=True) as con:
        if insumo_id is None:
            return _inserir(con, "insumos", {**dados, "quantidade": 0, "criado_em": agora()})
        _atualizar(con, "insumos", dados, insumo_id)
        return insumo_id


def listar_insumos(somente_ativos: bool = False) -> pd.DataFrame:
    filtro = "WHERE ativo = 1" if somente_ativos else ""
    return _ler(f"SELECT * FROM insumos {filtro} ORDER BY categoria, nome")


def excluir_insumo(insumo_id: int) -> None:
    with conectar(escrita=True) as con:
        con.execute(text("DELETE FROM insumos WHERE id = :i"), {"i": insumo_id})


def _movimentar(con, insumo_id: int, tipo: str, quantidade: float, custo_unitario: float | None = None,
                observacao: str | None = None, encomenda_id: int | None = None, data_mov=None) -> None:
    """quantidade: positiva entra, negativa sai. Entradas atualizam o custo médio."""
    atual = con.execute(
        text("SELECT quantidade, custo_unitario FROM insumos WHERE id = :i"), {"i": insumo_id}
    ).first()
    if atual is None:
        return
    nova_qtd = (atual.quantidade or 0) + quantidade
    novo_custo = atual.custo_unitario or 0
    if tipo == "Entrada" and quantidade > 0 and custo_unitario is not None:
        base = max(atual.quantidade or 0, 0)
        novo_custo = (base * novo_custo + quantidade * custo_unitario) / (base + quantidade)
    con.execute(
        text("UPDATE insumos SET quantidade = :q, custo_unitario = :c WHERE id = :i"),
        {"q": nova_qtd, "c": novo_custo, "i": insumo_id},
    )
    _inserir(con, "movimentacoes", {
        "insumo_id": insumo_id,
        "data": _iso(data_mov) or hoje().isoformat(),
        "tipo": tipo,
        "quantidade": quantidade,
        "custo_unitario": custo_unitario if custo_unitario is not None else novo_custo,
        "encomenda_id": encomenda_id,
        "observacao": observacao,
    })


def registrar_movimento(insumo_id: int, tipo: str, quantidade: float, custo_unitario: float | None = None,
                        observacao: str | None = None, data_mov=None) -> None:
    """tipo: 'Entrada' (compra), 'Saída' (uso/perda) ou 'Ajuste' (quantidade = saldo contado)."""
    with conectar(escrita=True) as con:
        if tipo == "Ajuste":
            atual = con.execute(text("SELECT quantidade FROM insumos WHERE id = :i"), {"i": insumo_id}).scalar_one()
            quantidade = quantidade - (atual or 0)
        elif tipo == "Saída":
            quantidade = -abs(quantidade)
        _movimentar(con, insumo_id, tipo, quantidade, custo_unitario, observacao, data_mov=data_mov)


def corrigir_insumo(insumo_id: int, quantidade: float, custo_unitario: float, observacao: str) -> None:
    """Corrige saldo e custo médio de um material cadastrado errado (registra um Ajuste)."""
    with conectar(escrita=True) as con:
        atual = con.execute(text("SELECT quantidade FROM insumos WHERE id = :i"), {"i": insumo_id}).scalar_one()
        con.execute(
            text("UPDATE insumos SET quantidade = :q, custo_unitario = :c WHERE id = :i"),
            {"q": quantidade, "c": custo_unitario, "i": insumo_id},
        )
        _inserir(con, "movimentacoes", {
            "insumo_id": insumo_id, "data": hoje().isoformat(), "tipo": "Ajuste",
            "quantidade": quantidade - (atual or 0), "custo_unitario": custo_unitario,
            "encomenda_id": None, "observacao": observacao,
        })


def listar_movimentos(limite: int = 300) -> pd.DataFrame:
    return _ler(
        """SELECT m.id, m.data, i.nome AS insumo, i.unidade, m.tipo, m.quantidade,
                  m.custo_unitario, m.encomenda_id, m.observacao
             FROM movimentacoes m JOIN insumos i ON i.id = m.insumo_id
            ORDER BY m.data DESC, m.id DESC LIMIT :lim""",
        {"lim": limite},
    )


def obter_composicao(produto_id: int) -> pd.DataFrame:
    return _ler(
        """SELECT pi.insumo_id, i.nome, i.unidade, pi.quantidade, i.custo_unitario
             FROM produto_insumos pi JOIN insumos i ON i.id = pi.insumo_id
            WHERE pi.produto_id = :p ORDER BY i.categoria, i.nome""",
        {"p": produto_id},
    )


def listar_composicoes() -> pd.DataFrame:
    return _ler("SELECT produto_id, insumo_id, quantidade FROM produto_insumos")


def salvar_composicao(produto_id: int, itens: list[dict]) -> None:
    """itens: [{'insumo_id': 1, 'quantidade': 85.0}, ...] (por unidade do produto)."""
    with conectar(escrita=True) as con:
        con.execute(text("DELETE FROM produto_insumos WHERE produto_id = :p"), {"p": produto_id})
        for it in itens:
            if it.get("insumo_id") and (it.get("quantidade") or 0) > 0:
                _inserir(con, "produto_insumos", {
                    "produto_id": produto_id, "insumo_id": int(it["insumo_id"]),
                    "quantidade": float(it["quantidade"]),
                })


def _baixar_estoque(con, encomenda_id: int) -> None:
    linhas = con.execute(
        text(
            """SELECT pi.insumo_id, SUM(pi.quantidade * i.quantidade) AS total
                 FROM itens_encomenda i JOIN produto_insumos pi ON pi.produto_id = i.produto_id
                WHERE i.encomenda_id = :e GROUP BY pi.insumo_id"""
        ),
        {"e": encomenda_id},
    ).all()
    for l in linhas:
        _movimentar(con, l.insumo_id, "Saída", -float(l.total), None,
                    f"Baixa automática - encomenda nº {encomenda_id}", encomenda_id)
    con.execute(text("UPDATE encomendas SET estoque_baixado = 1 WHERE id = :e"), {"e": encomenda_id})


def _estornar_estoque(con, encomenda_id: int) -> None:
    linhas = con.execute(
        text(
            """SELECT insumo_id, SUM(quantidade) AS total FROM movimentacoes
                WHERE encomenda_id = :e GROUP BY insumo_id"""
        ),
        {"e": encomenda_id},
    ).all()
    for l in linhas:
        if l.total:
            _movimentar(con, l.insumo_id, "Estorno", -float(l.total), None,
                        f"Estorno - encomenda nº {encomenda_id}", encomenda_id)
    con.execute(text("UPDATE encomendas SET estoque_baixado = 0 WHERE id = :e"), {"e": encomenda_id})


def _sincronizar_estoque(con, encomenda_id: int, itens_mudaram: bool = False) -> None:
    enc = con.execute(
        text("SELECT status, estoque_baixado FROM encomendas WHERE id = :e"), {"e": encomenda_id}
    ).first()
    if enc is None:
        return
    deve_baixar = enc.status in STATUS_CONSOME_ESTOQUE
    if enc.estoque_baixado and (not deve_baixar or itens_mudaram):
        _estornar_estoque(con, encomenda_id)
        baixado = False
    else:
        baixado = bool(enc.estoque_baixado)
    if deve_baixar and not baixado:
        _baixar_estoque(con, encomenda_id)


# ----------------------------------------------------------------------------
# Encomendas
# ----------------------------------------------------------------------------
def _iso(d) -> str | None:
    if d is None or d == "" or (not isinstance(d, str) and pd.isna(d)):
        return None
    if isinstance(d, (date, datetime)):
        return d.isoformat()[:10]
    return str(d)[:10]


CAMPOS_ENCOMENDA = [
    "cliente_id", "data_pedido", "data_entrega", "status", "status_pagamento",
    "forma_pagamento", "canal", "valor_pago", "desconto", "frete", "taxa_canal", "observacoes",
]


def salvar_encomenda(dados: dict, itens: list[dict], encomenda_id: int | None = None) -> int:
    valores = {k: dados.get(k) for k in CAMPOS_ENCOMENDA}
    valores["data_pedido"] = _iso(valores["data_pedido"]) or hoje().isoformat()
    valores["data_entrega"] = _iso(valores["data_entrega"])
    valores["status"] = valores["status"] or "Orçamento"
    valores["status_pagamento"] = valores["status_pagamento"] or "Pendente"
    for k in ("valor_pago", "desconto", "frete", "taxa_canal"):
        valores[k] = float(valores[k] or 0)
    with conectar(escrita=True) as con:
        if encomenda_id is None:
            encomenda_id = _inserir(con, "encomendas", {**valores, "criado_em": agora()})
        else:
            _atualizar(con, "encomendas", valores, encomenda_id)
            con.execute(text("DELETE FROM itens_encomenda WHERE encomenda_id = :e"), {"e": encomenda_id})
        for it in itens:
            _inserir(con, "itens_encomenda", {
                "encomenda_id": encomenda_id,
                "produto_id": int(it["produto_id"]) if it.get("produto_id") else None,
                "descricao": it["descricao"],
                "quantidade": int(it.get("quantidade") or 1),
                "preco_unitario": float(it.get("preco_unitario") or 0),
                "custo_unitario": float(it.get("custo_unitario") or 0),
            })
        _sincronizar_estoque(con, encomenda_id, itens_mudaram=True)
    return encomenda_id


def atualizar_status(encomenda_id: int, **campos) -> None:
    permitidos = {"status", "status_pagamento", "valor_pago", "data_entrega", "forma_pagamento"}
    campos = {k: v for k, v in campos.items() if k in permitidos}
    if not campos:
        return
    if "data_entrega" in campos:
        campos["data_entrega"] = _iso(campos["data_entrega"])
    with conectar(escrita=True) as con:
        _atualizar(con, "encomendas", campos, encomenda_id)
        _sincronizar_estoque(con, encomenda_id)


def excluir_encomenda(encomenda_id: int) -> None:
    with conectar(escrita=True) as con:
        _estornar_estoque(con, encomenda_id)
        con.execute(text("DELETE FROM encomendas WHERE id = :e"), {"e": encomenda_id})


def listar_itens(encomenda_ids: list[int] | None = None) -> pd.DataFrame:
    df = _ler(
        "SELECT id, encomenda_id, produto_id, descricao, quantidade, preco_unitario, custo_unitario "
        "FROM itens_encomenda ORDER BY encomenda_id, id"
    )
    if encomenda_ids is not None:
        df = df[df["encomenda_id"].isin(encomenda_ids)]
    return df


def obter_itens(encomenda_id: int) -> pd.DataFrame:
    return _ler(
        "SELECT produto_id, descricao, quantidade, preco_unitario, custo_unitario "
        "FROM itens_encomenda WHERE encomenda_id = :e ORDER BY id",
        {"e": encomenda_id},
    )


def obter_encomenda(encomenda_id: int) -> dict | None:
    with conectar() as con:
        l = con.execute(text("SELECT * FROM encomendas WHERE id = :e"), {"e": encomenda_id}).mappings().first()
    return dict(l) if l else None


def listar_encomendas() -> pd.DataFrame:
    """Uma linha por encomenda, com totais já calculados."""
    enc = _ler(
        """SELECT e.*, c.nome AS cliente, c.whatsapp AS cliente_whatsapp
             FROM encomendas e LEFT JOIN clientes c ON c.id = e.cliente_id
            ORDER BY e.data_pedido DESC, e.id DESC"""
    )
    if enc.empty:
        for col in ("subtotal", "custo", "pecas", "itens", "total", "lucro_bruto", "a_receber"):
            enc[col] = pd.Series(dtype=float)
        return enc
    itens = listar_itens()
    itens["receita"] = itens["quantidade"] * itens["preco_unitario"]
    itens["custo_total"] = itens["quantidade"] * itens["custo_unitario"]
    itens["texto"] = itens["quantidade"].astype(str) + "x " + itens["descricao"]
    agg = itens.groupby("encomenda_id").agg(
        subtotal=("receita", "sum"), custo=("custo_total", "sum"),
        pecas=("quantidade", "sum"), itens=("texto", ", ".join),
    )
    enc = enc.join(agg, on="id")
    enc[["subtotal", "custo", "pecas"]] = enc[["subtotal", "custo", "pecas"]].fillna(0)
    enc["itens"] = enc["itens"].fillna("")
    enc["total"] = enc["subtotal"] - enc["desconto"] + enc["frete"]
    # Frete é repassado ao cliente: não entra no lucro. Impostos são descontados no app.
    enc["lucro_bruto"] = enc["subtotal"] - enc["desconto"] - enc["custo"] - enc["taxa_canal"]
    enc["a_receber"] = (enc["total"] - enc["valor_pago"]).clip(lower=0)
    enc.loc[enc["status"] == "Cancelada", "a_receber"] = 0
    enc["cliente"] = enc["cliente"].fillna("(sem cliente)")
    return enc


# ----------------------------------------------------------------------------
# Backup (sempre um arquivo SQLite, qualquer que seja o banco em uso)
# ----------------------------------------------------------------------------
def _copiar_dados(origem: Engine, destino: Engine) -> None:
    with origem.connect() as co, destino.begin() as cd:
        tabelas_origem = set(inspect(co).get_table_names())
        for tabela in reversed(TABELAS):
            cd.execute(text(f"DELETE FROM {tabela}"))
        for tabela in TABELAS:
            if tabela not in tabelas_origem:
                continue
            col_origem = {c["name"] for c in inspect(co).get_columns(tabela)}
            col_destino = [c["name"] for c in inspect(cd).get_columns(tabela)]
            colunas = [c for c in col_destino if c in col_origem]
            linhas = [dict(r) for r in co.execute(text(f"SELECT {', '.join(colunas)} FROM {tabela}")).mappings()]
            for r in linhas:
                for k, v in r.items():
                    if isinstance(v, memoryview):
                        r[k] = bytes(v)
            if linhas:
                cd.execute(
                    text(f"INSERT INTO {tabela} ({', '.join(colunas)}) VALUES ({', '.join(':' + c for c in colunas)})"),
                    linhas,
                )
        if destino.dialect.name == "postgresql":
            for tabela in TABELAS:
                if tabela == "config":
                    continue
                cd.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{tabela}', 'id'), "
                    f"COALESCE((SELECT MAX(id) FROM {tabela}), 0) + 1, false)"
                ))


def gerar_backup() -> bytes:
    with tempfile.TemporaryDirectory() as pasta:
        caminho = Path(pasta) / "backup.db"
        destino = create_engine(f"sqlite:///{caminho}")
        _criar_esquema(destino)
        _copiar_dados(engine(), destino)
        destino.dispose()
        return caminho.read_bytes()


def restaurar_backup(conteudo: bytes) -> None:
    if not conteudo.startswith(b"SQLite format 3"):
        raise ValueError("O arquivo enviado não é um backup válido do Precificador 3D.")
    with tempfile.TemporaryDirectory() as pasta:
        caminho = Path(pasta) / "restaurar.db"
        caminho.write_bytes(conteudo)
        con = sqlite3.connect(caminho)
        tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        con.close()
        if not {"produtos", "encomendas"}.issubset(tabelas):
            raise ValueError("O arquivo enviado não é um backup válido do Precificador 3D.")
        origem = create_engine(f"sqlite:///{caminho}")
        _criar_esquema(origem)  # atualiza backups antigos para o esquema atual
        _copiar_dados(origem, engine())
        origem.dispose()
    for f in _ganchos_escrita:
        f()
