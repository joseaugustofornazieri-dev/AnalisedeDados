"""Configurações: custos de produção, taxas dos canais, dados da loja, backup e ajuda."""

import pandas as pd
import streamlit as st

import db
import gestao_comum as g
import nucleo
from nucleo import dinheiro

g.iniciar_estado()
CFG = g.cfg()
REGRAS = g.regras()
LOJA = nucleo.dados_loja()
g.cabecalho("Configurações", "Custos de produção, comissões, dados da loja e backup", "⚙️")

aba_custos, aba_taxas, aba_loja, aba_backup, aba_ajuda = st.tabs(
    ["Custos de produção", "Taxas dos canais", "Dados da loja", "Backup", "Como usar"]
)

# ============================================================================
# CUSTOS DE PRODUÇÃO
# ============================================================================
with aba_custos:
    st.caption(
        "Valores usados em toda precificação. O custo dos materiais (filamento, embalagens, acessórios) "
        "vem do **Estoque**, pelo custo médio de cada item."
    )
    with st.form("form_custos"):
        st.markdown("**Impressora e energia**")
        c1, c2, c3 = st.columns(3)
        consumo = c1.number_input("Consumo médio da impressora (W)", min_value=0.0, value=CFG["consumo_w"], step=10.0)
        tarifa = c2.number_input("Energia elétrica (R$/kWh)", min_value=0.0, value=CFG["tarifa_kwh"], step=0.05)
        maquina = c3.number_input(
            "Manutenção e desgaste (R$/hora)", min_value=0.0, value=CFG["custo_maquina_hora"], step=0.25,
            help="Reserva por hora de impressão para bicos, mesa, correias e depreciação.",
        )
        st.markdown("**Material e mão de obra**")
        c4, c5, c6 = st.columns(3)
        perda = c4.number_input(
            "Perda de filamento (%)", min_value=0.0, max_value=300.0, value=CFG["desperdicio_pct"], step=1.0,
            help="Somada ao peso do filamento: suportes, purga, brim e falhas.",
        )
        mao_obra = c5.number_input("Sua mão de obra (R$/hora)", min_value=0.0, value=CFG["valor_hora_mao_obra"], step=5.0)
        preco_kg = c6.number_input(
            "Preço padrão do filamento (R$/kg)", min_value=0.0, value=CFG["preco_kg"], step=5.0,
            help="Só é usado quando a peça não indica um filamento do estoque.",
        )
        st.markdown("**Impostos**")
        impostos = st.number_input(
            "Impostos sobre a venda (%)", min_value=0.0, max_value=99.0, value=CFG["impostos_pct"], step=0.5,
            help="Ex.: alíquota do Simples Nacional ou valor fixo do MEI convertido em %. Confirme com seu contador.",
        )
        if st.form_submit_button("Salvar custos", type="primary", icon=":material/save:"):
            db.salvar_config({
                "consumo_w": consumo, "tarifa_kwh": tarifa, "custo_maquina_hora": maquina,
                "desperdicio_pct": perda, "valor_hora_mao_obra": mao_obra, "preco_kg": preco_kg,
                "impostos_pct": impostos,
            })
            st.session_state.aviso = "Custos de produção salvos."
            st.rerun()

    v1, v2, v3 = st.columns(3)
    v1.metric("Energia por hora de impressão", dinheiro(CFG["consumo_w"] / 1000 * CFG["tarifa_kwh"]))
    v2.metric("Máquina + energia por hora", dinheiro(CFG["consumo_w"] / 1000 * CFG["tarifa_kwh"] + CFG["custo_maquina_hora"]))
    v3.metric("Mão de obra por minuto", dinheiro(CFG["valor_hora_mao_obra"] / 60))

# ============================================================================
# TAXAS DOS CANAIS
# ============================================================================
with aba_taxas:
    st.write(
        "Cada linha é uma faixa de preço. Por peça vendida a plataforma cobra **% sobre o preço + valor fixo** "
        "(o fixo nunca passa da metade do preço da peça). Deixe *Até (R$)* vazio na última faixa."
    )
    st.info(
        "Valores iniciais pesquisados em dezembro de 2026 (Shopee desde 01/10/2026, TikTok Shop desde 15/07/2026, "
        "Mercado Livre Clássico 12% e Premium 17% com envio próprio). As plataformas mudam as regras com frequência "
        "e a comissão do Mercado Livre varia por categoria: confira na central do vendedor e ajuste aqui.",
        icon=":material/info:",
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
    r1, r2, _ = st.columns([1, 1.4, 2])
    if r1.button("Salvar taxas", type="primary", icon=":material/save:", width="stretch"):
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
    if r2.button("Voltar aos valores de referência", icon=":material/restart_alt:", width="stretch"):
        db.salvar_config({"regras_canais": nucleo.REGRAS_PADRAO})
        st.session_state.tabela_v += 1
        st.session_state.aviso = "Taxas restauradas."
        st.rerun()

    st.markdown("#### Quanto sobra em cada canal")
    s1, s2 = st.columns(2)
    preco_sim = s1.number_input("Preço de venda (R$)", min_value=0.0, value=50.0, step=1.0)
    custo_sim = s2.number_input("Custo da peça (R$)", min_value=0.0, value=20.0, step=1.0)
    linhas = []
    for canal in db.CANAIS_VENDA:
        taxa = nucleo.taxa_item(preco_sim, canal, REGRAS)
        imp = preco_sim * CFG["impostos_pct"] / 100
        linhas.append({"Canal": canal, "Comissão": taxa, "Impostos": imp, "Você recebe": preco_sim - taxa,
                       "Lucro": preco_sim - taxa - imp - custo_sim,
                       "Margem": nucleo.margem_real(preco_sim, custo_sim, CFG["impostos_pct"], canal, REGRAS)})
    st.dataframe(pd.DataFrame(linhas), hide_index=True, width="stretch", column_config={
        "Comissão": g.FORMATO_MOEDA, "Impostos": g.FORMATO_MOEDA, "Você recebe": g.FORMATO_MOEDA,
        "Lucro": g.FORMATO_MOEDA, "Margem": st.column_config.NumberColumn(format="%.1f%%"),
    })
    st.caption("Não inclui frete pago pelo vendedor, anúncios nem programas opcionais das plataformas. "
               "Para um pedido completo, use Precificação → Simular uma venda.")

# ============================================================================
# DADOS DA LOJA
# ============================================================================
with aba_loja:
    with st.form("form_loja"):
        c1, c2 = st.columns(2)
        nome = c1.text_input("Nome da loja", value=LOJA["loja_nome"])
        slogan = c2.text_input("Frase de apresentação", value=LOJA["loja_slogan"])
        c3, c4, c5 = st.columns(3)
        whats = c3.text_input("WhatsApp", value=LOJA["loja_whatsapp"], placeholder="(11) 98888-7777")
        insta = c4.text_input("Instagram", value=LOJA["loja_instagram"], placeholder="@minhaloja3d")
        pix = c5.text_input("Chave Pix", value=LOJA["loja_pix"])
        c6, c7 = st.columns([3, 1])
        url = c6.text_input("Endereço da loja on-line", value=LOJA["loja_url"], placeholder="https://minhaloja3d.streamlit.app")
        cor = c7.color_picker("Cor da loja", value=LOJA["loja_cor"] or g.COR)
        aviso = st.text_input("Aviso no topo da loja", value=LOJA["loja_aviso"], placeholder="Ex.: Pedidos de Natal até 15/12!")
        aberta = st.toggle("Loja aberta para pedidos", value=bool(LOJA["loja_aberta"]))
        if st.form_submit_button("Salvar dados da loja", type="primary", icon=":material/save:"):
            db.salvar_config({
                "loja_nome": nome.strip() or "Minha Loja 3D", "loja_slogan": slogan.strip(), "loja_whatsapp": whats.strip(),
                "loja_instagram": insta.strip(), "loja_pix": pix.strip(), "loja_url": url.strip(), "loja_cor": cor,
                "loja_aviso": aviso.strip(), "loja_aberta": aberta,
            })
            st.session_state.aviso = "Dados da loja salvos."
            st.rerun()

# ============================================================================
# BACKUP
# ============================================================================
with aba_backup:
    st.markdown(f"Banco em uso: **{db.descricao_banco()}**")
    st.caption(
        "O backup é um arquivo único com produtos, fotos, clientes, encomendas, estoque e configurações. "
        "Também serve para levar os dados do computador para a nuvem."
    )
    b1, b2 = st.columns(2)
    with b1.container(border=True):
        st.markdown("**Baixar backup**")
        if st.button("Preparar backup", icon=":material/backup:"):
            with st.spinner("Gerando backup..."):
                st.session_state.backup = db.gerar_backup()
        if "backup" in st.session_state:
            st.download_button(
                "Baixar arquivo", data=st.session_state.backup, icon=":material/download:",
                file_name=f"precificador3d_backup_{db.hoje():%Y-%m-%d}.db", mime="application/octet-stream",
            )
    with b2.container(border=True):
        st.markdown("**Restaurar backup**")
        arquivo = st.file_uploader("Arquivo .db", type=["db"], label_visibility="collapsed")
        if arquivo is not None:
            confirma = st.checkbox("Entendo que os dados atuais serão substituídos")
            if confirma and st.button("Restaurar", icon=":material/settings_backup_restore:"):
                try:
                    with st.spinner("Restaurando..."):
                        db.restaurar_backup(arquivo.getvalue())
                    st.session_state.aviso = "Backup restaurado."
                    st.rerun()
                except ValueError as erro:
                    st.error(str(erro))

# ============================================================================
# COMO USAR
# ============================================================================
with aba_ajuda:
    st.markdown(
        """
        **Fluxo sugerido**

        1. **Configurações:** preencha os custos de produção, os dados da loja e confira as taxas dos canais.
        2. **Estoque:** cadastre filamentos (em gramas, com o valor pago no rolo), saquinhos, argolas, caixas...
        3. **Precificação:** monte a peça escolhendo os materiais do estoque, o tempo de impressão e o canal.
           O preço sugerido já desconta a comissão da plataforma e os impostos. Salve como produto e adicione fotos.
        4. **Simular uma venda:** antes de fechar um pedido grande ou de anunciar num marketplace,
           monte o pedido e compare o lucro em cada canal.
        5. **Encomendas:** pedidos da loja chegam como *Novo pedido*. Vendas da Shopee, Mercado Livre e TikTok Shop
           você registra escolhendo o canal; a comissão é calculada sozinha.
        6. **Em produção** dá baixa automática nos materiais. **Cancelada** devolve ao estoque.
        7. Quando o custo de um material muda (nova compra), **Produtos** avisa quais custos ficaram
           desatualizados e atualiza todos com um clique.

        **Fórmula do preço sugerido**

        `Preço = (Custo + taxa fixa da plataforma) ÷ (1 − margem − impostos − comissão)`

        Como as plataformas cobram por faixa de preço, o sistema testa cada faixa e escolhe o menor preço
        que entrega a margem desejada.
        """
    )
    st.warning(
        "Margem não é acréscimo sobre o custo. Para 30% de margem, divida o custo por 0,70 "
        "(antes de impostos e comissões); somar 30% ao custo dá uma margem menor."
    )
