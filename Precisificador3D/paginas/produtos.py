"""Produtos: vitrine interna com custo atualizado pelo estoque."""

import streamlit as st

import db
import gestao_comum as g
import nucleo
from nucleo import dinheiro, pct_br

g.iniciar_estado()
g.cabecalho("Produtos", "Fotos, preços e margens, com o custo atualizado pelo estoque", "🛍️")

produtos_df = nucleo.produtos()

t1, t2, t3, t4, t5 = st.columns([3, 2, 1.3, 1.4, 1.6])
busca = t1.text_input("Buscar", placeholder="Nome, cor, material...", label_visibility="collapsed")
cat_sel = t2.selectbox("Categoria", ["Todas as categorias"] + db.listar_categorias(), label_visibility="collapsed")
mostrar_inativos = t3.toggle("Inativos", value=False)
modo = t4.segmented_control("Exibição", ["Cards", "Tabela"], default="Cards", label_visibility="collapsed")
if t5.button("Novo produto", type="primary", icon=":material/add:", width="stretch"):
    g.dialogo_produto(None, base={})

if produtos_df.empty:
    st.info(
        "Nenhum produto cadastrado ainda. Crie em **Novo produto** ou calcule o preço em "
        "**Precificação** e clique em **Salvar como produto**."
    )
    st.stop()

# Custo atual de cada produto (materiais pelo custo médio do estoque)
produtos_df = produtos_df.copy()
produtos_df["custo_atual"] = [g.custo_produto(p) for _, p in produtos_df.iterrows()]
produtos_df["margem_atual"] = [g.margem_direta(pv, c) for pv, c in zip(produtos_df["preco_venda"], produtos_df["custo_atual"])]

desatualizados = produtos_df[(produtos_df["custo_atual"] - produtos_df["custo_unitario"]).abs() > 0.05]
if not desatualizados.empty:
    with st.container(border=True):
        a1, a2 = st.columns([4, 1.4])
        subiu = int((desatualizados["custo_atual"] > desatualizados["custo_unitario"]).sum())
        a1.markdown(
            f"**{len(desatualizados)} produto(s) com custo diferente do salvo** "
            f"({subiu} ficaram mais caros) porque o custo dos materiais ou das Configurações mudou."
        )
        if a2.button("Atualizar custos", icon=":material/sync:", width="stretch"):
            for _, p in desatualizados.iterrows():
                db.salvar_produto({"custo_unitario": round(float(p["custo_atual"]), 2)}, int(p["id"]))
            st.session_state.aviso = f"Custo de {len(desatualizados)} produto(s) atualizado."
            st.rerun()
        with a1.expander("Ver detalhes"):
            st.dataframe(
                desatualizados[["nome", "custo_unitario", "custo_atual", "preco_venda", "margem_atual"]],
                hide_index=True, width="stretch",
                column_config={
                    "nome": "Produto", "custo_unitario": st.column_config.NumberColumn("Custo salvo", format="R$ %.2f"),
                    "custo_atual": st.column_config.NumberColumn("Custo atual", format="R$ %.2f"),
                    "preco_venda": st.column_config.NumberColumn("Preço na loja", format="R$ %.2f"),
                    "margem_atual": st.column_config.NumberColumn("Margem atual", format="%.1f%%"),
                },
            )

vis = produtos_df
if not mostrar_inativos:
    vis = vis[vis["ativo"] == 1]
if cat_sel != "Todas as categorias":
    vis = vis[vis["categoria"] == cat_sel]
if busca:
    texto = vis[["nome", "descricao", "cores", "material", "categoria"]].fillna("").agg(" ".join, axis=1).str.lower()
    vis = vis[texto.str.contains(busca.lower(), regex=False)]

m1, m2, m3, m4 = st.columns(4)
ativos = produtos_df[produtos_df["ativo"] == 1]
m1.metric("Produtos ativos", len(ativos))
m2.metric("Margem média (loja)", pct_br(float(ativos["margem_atual"].mean()) if len(ativos) else 0))
m3.metric("Sem foto", int((ativos["qtd_fotos"] == 0).sum()))
m4.metric("Peças vendidas", int(produtos_df["qtd_vendida"].sum()))

st.caption(f"{len(vis)} produto(s) exibido(s)")

if modo == "Tabela":
    st.dataframe(
        vis[["nome", "categoria", "preco_venda", "custo_atual", "margem_atual", "qtd_vendida", "qtd_fotos", "ativo"]]
        .assign(ativo=lambda d: d["ativo"].astype(bool)),
        hide_index=True, width="stretch",
        column_config={
            "nome": "Produto", "categoria": "Categoria",
            "preco_venda": st.column_config.NumberColumn("Preço", format="R$ %.2f"),
            "custo_atual": st.column_config.NumberColumn("Custo atual", format="R$ %.2f"),
            "margem_atual": st.column_config.ProgressColumn("Margem (loja)", format="%.1f%%", min_value=0, max_value=100),
            "qtd_vendida": "Vendidos", "qtd_fotos": "Fotos", "ativo": "Ativo",
        },
    )
    ids = vis["id"].tolist()
    e1, e2 = st.columns([3, 1])
    alvo = e1.selectbox("Editar produto", ids, format_func=lambda i: vis.set_index("id").loc[i, "nome"], label_visibility="collapsed")
    if e2.button("Editar", icon=":material/edit:", width="stretch") and alvo:
        g.dialogo_produto(int(alvo))
else:
    colunas = st.columns(4)
    for i, (_, p) in enumerate(vis.iterrows()):
        with colunas[i % 4]:
            with st.container(border=True):
                img = nucleo.miniatura(int(p["id"]), p["atualizado_em"])
                if img:
                    st.image(img, width="stretch")
                else:
                    st.markdown(
                        "<div style='aspect-ratio:1;background:#F2F4F7;display:flex;align-items:center;"
                        "justify-content:center;color:#98A2B3;border-radius:8px'>sem foto</div>",
                        unsafe_allow_html=True,
                    )
                selo = "⭐ " if p["destaque"] else ""
                inativo = " · *inativo*" if not p["ativo"] else ""
                st.markdown(f"**{selo}{p['nome']}**{inativo}")
                st.markdown(f"#### {dinheiro(p['preco_venda'])}")
                st.caption(
                    f"Custo {dinheiro(p['custo_atual'])} · margem {pct_br(p['margem_atual'], 0)}  \n"
                    f"{int(p['qtd_vendida'])} vendido(s) · {int(p['qtd_fotos'])} foto(s)"
                )
                b1, b2 = st.columns(2)
                if b1.button("Editar", key=f"edit_{p['id']}", icon=":material/edit:", width="stretch"):
                    g.dialogo_produto(int(p["id"]))
                if b2.button("Vender", key=f"vender_{p['id']}", icon=":material/add_shopping_cart:", width="stretch",
                             help="Adicionar a uma encomenda"):
                    g.adicionar_ao_carrinho(p["nome"], 1, p["preco_venda"], p["custo_atual"], int(p["id"]))
                    st.toast(f"{p['nome']} adicionado. Finalize em Encomendas.", icon="📋")

