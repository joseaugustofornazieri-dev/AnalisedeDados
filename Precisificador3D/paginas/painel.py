"""Painel: Visão geral das vendas."""

from datetime import timedelta

import streamlit as st

import db
import gestao_comum as g
import nucleo
from nucleo import data_br, dinheiro

g.iniciar_estado()
REGRAS = g.regras()
LOJA = nucleo.dados_loja()
g.cabecalho("Painel", "Visão geral das vendas", "📈")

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
    vendas["lucro"] = vendas["lucro_bruto"] - (vendas["subtotal"] - vendas["desconto"]) * g.impostos() / 100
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
