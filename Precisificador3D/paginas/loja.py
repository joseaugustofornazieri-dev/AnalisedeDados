"""Loja on-line pública: vitrine, carrinho e pedido que entra direto nas encomendas."""

import html

import streamlit as st

import catalogo
import db
import nucleo
from nucleo import dinheiro

LOJA = nucleo.dados_loja()
COR = LOJA["loja_cor"] or "#2E5A88"
MAX_PEDIDOS_POR_SESSAO = 5

st.markdown(
    f"""
<style>
  #MainMenu, footer {{visibility: hidden;}}
  .loja-topo {{background: {COR}; color: #fff; border-radius: 14px; padding: 26px 28px; margin-bottom: 12px;}}
  .loja-topo h1 {{color: #fff; margin: 0; padding: 0; font-size: 2rem;}}
  .loja-topo p {{margin: 4px 0 0; opacity: .92;}}
  .preco-loja {{color: {COR}; font-weight: 700; font-size: 1.25rem; margin: 0;}}
  .nome-loja {{font-weight: 600; font-size: 1rem; margin: 6px 0 2px; min-height: 2.6em;}}
  .aviso-loja {{background: #FFF4D6; border-radius: 10px; padding: 10px 14px; margin-bottom: 10px;}}
</style>
""",
    unsafe_allow_html=True,
)

if "carrinho_loja" not in st.session_state:
    st.session_state.carrinho_loja = []  # [{produto_id, nome, cor, quantidade}]
    st.session_state.pedidos_sessao = 0

contato = " · ".join(x for x in (LOJA["loja_instagram"], LOJA["loja_whatsapp"]) if x)
st.markdown(
    f"""<div class="loja-topo"><h1>{html.escape(LOJA['loja_nome'])}</h1>
    <p>{html.escape(LOJA['loja_slogan'] or '')}</p>
    <p style="font-size:.85rem">{html.escape(contato)}</p></div>""",
    unsafe_allow_html=True,
)
if nucleo.tem_texto(LOJA["loja_aviso"]):
    st.markdown(f'<div class="aviso-loja">📢 {html.escape(LOJA["loja_aviso"])}</div>', unsafe_allow_html=True)

loja_aberta = bool(LOJA["loja_aberta"])
if not loja_aberta:
    st.info("A loja está temporariamente fechada para novos pedidos. Você ainda pode ver os produtos e nos chamar no WhatsApp.")

produtos = nucleo.produtos(somente_ativos=True)
por_id = produtos.set_index("id") if not produtos.empty else None


def quantidade_no_carrinho() -> int:
    return sum(i["quantidade"] for i in st.session_state.carrinho_loja)


def itens_carrinho_atualizados() -> list[dict]:
    """Preços sempre vêm do banco, nunca do carrinho guardado na sessão."""
    itens = []
    for i in st.session_state.carrinho_loja:
        if por_id is None or i["produto_id"] not in por_id.index:
            continue
        p = por_id.loc[i["produto_id"]]
        nome = p["nome"] + (f" ({i['cor']})" if i.get("cor") else "")
        itens.append({
            "produto_id": int(i["produto_id"]),
            "descricao": nome,
            "quantidade": int(i["quantidade"]),
            "preco_unitario": float(p["preco_venda"]),
            "custo_unitario": float(p["custo_unitario"]),
        })
    return itens


def adicionar(produto_id: int, nome: str, cor: str | None, quantidade: int):
    for i in st.session_state.carrinho_loja:
        if i["produto_id"] == produto_id and i.get("cor") == cor:
            i["quantidade"] = min(i["quantidade"] + quantidade, 99)
            break
    else:
        st.session_state.carrinho_loja.append(
            {"produto_id": produto_id, "nome": nome, "cor": cor, "quantidade": quantidade}
        )


@st.dialog("Detalhes do produto", width="large")
def detalhes(produto_id: int):
    p = por_id.loc[produto_id]
    c1, c2 = st.columns([3, 2])
    with c1:
        imagens = nucleo.fotos(produto_id, p["atualizado_em"])
        if imagens:
            idx = 0
            if len(imagens) > 1:
                idx = st.radio(
                    "Foto", range(len(imagens)), format_func=lambda i: f"{i + 1}",
                    horizontal=True, label_visibility="collapsed",
                )
            st.image(imagens[idx]["imagem"], width="stretch")
        else:
            st.caption("Produto sem foto")
    with c2:
        st.subheader(p["nome"])
        st.markdown(f'<p class="preco-loja">{dinheiro(p["preco_venda"])}</p>', unsafe_allow_html=True)
        if nucleo.tem_texto(p["descricao"]):
            st.write(p["descricao"])
        detalhes_txt = []
        if nucleo.tem_texto(p["material"]):
            detalhes_txt.append(f"**Material:** {p['material']}")
        if nucleo.tem_texto(p["dimensoes"]):
            detalhes_txt.append(f"**Dimensões:** {p['dimensoes']}")
        if p["prazo_dias"] and p["prazo_dias"] == p["prazo_dias"]:
            detalhes_txt.append(f"**Prazo de produção:** {int(p['prazo_dias'])} dia(s)")
        if detalhes_txt:
            st.markdown("  \n".join(detalhes_txt))
        cores = [c.strip() for c in str(p["cores"] or "").split(",") if c.strip()] if nucleo.tem_texto(p["cores"]) else []
        cor = st.selectbox("Cor", cores) if cores else None
        qtd = st.number_input("Quantidade", min_value=1, max_value=99, value=1, step=1)
        if loja_aberta:
            if st.button("🛒 Adicionar ao carrinho", type="primary", width="stretch"):
                adicionar(produto_id, p["nome"], cor, int(qtd))
                st.session_state.aviso_loja = f"{p['nome']} adicionado ao carrinho."
                st.rerun()
        elif LOJA["loja_whatsapp"]:
            st.link_button(
                "💬 Perguntar no WhatsApp",
                catalogo.link_whatsapp(LOJA["loja_whatsapp"], f"Olá! Tenho interesse em: {p['nome']}"),
                width="stretch",
            )
        if nucleo.tem_texto(LOJA.get("loja_url")):
            link = f"{LOJA['loja_url'].rstrip('/')}/?produto={produto_id}"
            st.caption(f"Link deste produto: {link}")


@st.dialog("Finalizar pedido", width="large")
def finalizar():
    itens = itens_carrinho_atualizados()
    if not itens:
        st.info("Seu carrinho está vazio.")
        return
    total = sum(i["quantidade"] * i["preco_unitario"] for i in itens)
    for i in itens:
        st.markdown(f"- {i['quantidade']}x {i['descricao']} — {dinheiro(i['quantidade'] * i['preco_unitario'])}")
    st.markdown(f"**Total dos produtos: {dinheiro(total)}**")
    st.caption("O frete (se houver) é combinado com a loja pelo WhatsApp.")

    with st.form("checkout"):
        c1, c2 = st.columns(2)
        nome = c1.text_input("Seu nome *", max_chars=80)
        whatsapp = c2.text_input("Seu WhatsApp (com DDD) *", placeholder="(11) 98888-7777", max_chars=20)
        c3, c4 = st.columns(2)
        cidade = c3.text_input("Cidade", max_chars=60)
        entrega = c4.radio("Como prefere receber?", ["Retirar com a loja", "Envio/entrega"], horizontal=True)
        endereco = st.text_area("Endereço completo (se for envio)", height=70, max_chars=300)
        pagamento = st.selectbox("Forma de pagamento preferida", ["Pix", "Cartão", "Dinheiro"])
        obs = st.text_area("Observações (personalização, nome, data que precisa...)", height=70, max_chars=500)
        enviar = st.form_submit_button("✅ Enviar pedido", type="primary", width="stretch")

    if enviar:
        digitos = "".join(c for c in whatsapp if c.isdigit())
        if len(nome.strip()) < 2 or len(digitos) < 10:
            st.error("Preencha seu nome e um WhatsApp com DDD para a loja confirmar o pedido.")
            return
        if entrega == "Envio/entrega" and len(endereco.strip()) < 8:
            st.error("Informe o endereço para envio.")
            return
        if st.session_state.pedidos_sessao >= MAX_PEDIDOS_POR_SESSAO:
            st.error("Muitos pedidos seguidos. Fale com a loja pelo WhatsApp.")
            return
        cliente_id = db.buscar_cliente_por_whatsapp(whatsapp)
        if cliente_id is None:
            cliente_id = db.salvar_cliente({"nome": nome.strip(), "whatsapp": whatsapp.strip(), "cidade": cidade.strip() or None})
        observacoes = "\n".join(
            x for x in [
                f"Pedido feito pela loja on-line. Entrega: {entrega}.",
                f"Endereço: {endereco.strip()}" if endereco.strip() else "",
                f"Cidade: {cidade.strip()}" if cidade.strip() else "",
                f"Obs. do cliente: {obs.strip()}" if obs.strip() else "",
            ] if x
        )
        numero = db.salvar_encomenda(
            {
                "cliente_id": cliente_id,
                "data_pedido": db.hoje(),
                "status": "Novo pedido",
                "status_pagamento": "Pendente",
                "forma_pagamento": {"Pix": "Pix", "Cartão": "Cartão de crédito", "Dinheiro": "Dinheiro"}[pagamento],
                "canal": "Site",
                "observacoes": observacoes,
            },
            itens,
        )
        st.session_state.pedidos_sessao += 1
        linhas = [f"Olá! Acabei de fazer o pedido nº {numero} na loja on-line:"]
        linhas += [f"• {i['quantidade']}x {i['descricao']}" for i in itens]
        linhas += [f"Total dos produtos: {dinheiro(total)}", f"Nome: {nome.strip()}", f"Entrega: {entrega}"]
        st.session_state.pedido_feito = {"numero": numero, "mensagem": "\n".join(linhas), "total": total}
        st.session_state.carrinho_loja = []
        st.rerun()


# ---------------------------------------------------------------------------
# Confirmação do pedido
# ---------------------------------------------------------------------------
if "pedido_feito" in st.session_state:
    ped = st.session_state.pedido_feito
    with st.container(border=True):
        st.success(f"🎉 Pedido nº {ped['numero']} recebido! A loja vai confirmar os detalhes com você.")
        if LOJA["loja_whatsapp"]:
            st.link_button(
                "💬 Avisar a loja no WhatsApp (recomendado)",
                catalogo.link_whatsapp(LOJA["loja_whatsapp"], ped["mensagem"]),
                type="primary",
            )
        if nucleo.tem_texto(LOJA["loja_pix"]):
            st.markdown(f"**Chave Pix:** `{LOJA['loja_pix']}`  (pague após a loja confirmar o pedido e o frete)")
        if st.button("Fechar"):
            del st.session_state.pedido_feito
            st.rerun()

if "aviso_loja" in st.session_state:
    st.toast(st.session_state.pop("aviso_loja"), icon="🛒")

if produtos.empty:
    st.info("Em breve, novos produtos por aqui!")
    st.stop()

# ---------------------------------------------------------------------------
# Barra de busca, categorias e carrinho
# ---------------------------------------------------------------------------
b1, b2 = st.columns([4, 1])
busca = b1.text_input("Buscar", placeholder="🔎 Buscar produtos...", label_visibility="collapsed")
qtd_carrinho = quantidade_no_carrinho()
with b2.popover(f"🛒 Carrinho ({qtd_carrinho})", width="stretch"):
    itens = itens_carrinho_atualizados()
    if not itens:
        st.caption("Seu carrinho está vazio.")
    else:
        for idx, i in enumerate(itens):
            l1, l2 = st.columns([5, 1])
            l1.markdown(f"{i['quantidade']}x {i['descricao']}  \n**{dinheiro(i['quantidade'] * i['preco_unitario'])}**")
            if l2.button("✕", key=f"rm_{idx}", help="Remover"):
                st.session_state.carrinho_loja.pop(idx)
                st.rerun()
        st.divider()
        st.markdown(f"**Total: {dinheiro(sum(i['quantidade'] * i['preco_unitario'] for i in itens))}**")
        if loja_aberta and st.button("Finalizar pedido", type="primary", width="stretch"):
            finalizar()

categorias = sorted({c for c in produtos["categoria"].dropna() if c})
categoria = st.pills("Categorias", ["Todos"] + categorias, default="Todos", label_visibility="collapsed") if categorias else "Todos"

vis = produtos
if categoria and categoria != "Todos":
    vis = vis[vis["categoria"] == categoria]
if busca:
    texto = vis[["nome", "descricao", "cores", "categoria"]].fillna("").agg(" ".join, axis=1).str.lower()
    vis = vis[texto.str.contains(busca.lower(), regex=False)]

# Link direto para um produto: https://seu-app.streamlit.app/?produto=12
alvo = st.query_params.get("produto")
if alvo and not st.session_state.get("link_aberto") and alvo.isdigit() and int(alvo) in por_id.index:
    st.session_state.link_aberto = True
    detalhes(int(alvo))

# ---------------------------------------------------------------------------
# Vitrine
# ---------------------------------------------------------------------------
if vis.empty:
    st.caption("Nenhum produto encontrado.")
colunas = st.columns(4)
for n, (_, p) in enumerate(vis.iterrows()):
    with colunas[n % 4]:
        with st.container(border=True):
            img = nucleo.miniatura(int(p["id"]), p["atualizado_em"])
            if img:
                st.image(img, width="stretch")
            else:
                st.markdown(
                    "<div style='aspect-ratio:1;background:#f0f0f0;border-radius:8px;display:flex;"
                    "align-items:center;justify-content:center;color:#999'>sem foto</div>",
                    unsafe_allow_html=True,
                )
            selo = "⭐ " if p["destaque"] else ""
            st.markdown(f'<p class="nome-loja">{selo}{html.escape(p["nome"])}</p>', unsafe_allow_html=True)
            st.markdown(f'<p class="preco-loja">{dinheiro(p["preco_venda"])}</p>', unsafe_allow_html=True)
            if st.button("Ver detalhes", key=f"ver_{p['id']}", width="stretch"):
                detalhes(int(p["id"]))

st.divider()
rodape = st.columns(3)
if LOJA["loja_whatsapp"]:
    rodape[0].link_button("💬 Fale conosco no WhatsApp", catalogo.link_whatsapp(LOJA["loja_whatsapp"], "Olá! Vim pela loja on-line."))
if nucleo.tem_texto(LOJA["loja_instagram"]):
    usuario = LOJA["loja_instagram"].lstrip("@")
    rodape[1].link_button("📷 Instagram", f"https://instagram.com/{usuario}")
rodape[2].caption("Peças produzidas sob encomenda em impressão 3D. Cores e acabamento podem variar levemente.")
