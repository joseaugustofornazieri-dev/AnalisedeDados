"""Divulgação: Catálogo em PDF, página e mensagem para WhatsApp."""


import streamlit as st

import catalogo
import db
import gestao_comum as g
import nucleo

g.iniciar_estado()
REGRAS = g.regras()
LOJA = nucleo.dados_loja()
g.cabecalho("Divulgação", "Catálogo em PDF, página e mensagem para WhatsApp", "📤")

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
    contato_padrao = " · ".join(x for x in (LOJA["loja_whatsapp"], LOJA["loja_instagram"]) if x)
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
                        lista_prod, LOJA["loja_nome"], contato, LOJA["loja_cor"], mostrar_desc,
                    )
            if "cat_pdf" in st.session_state:
                st.download_button("⬇️ Baixar catálogo em PDF", st.session_state.cat_pdf,
                                   file_name=f"catalogo_{db.hoje():%Y-%m-%d}.pdf", mime="application/pdf", width="stretch")
            st.caption("Ideal para anexar no WhatsApp ou imprimir.")
        with f2:
            if st.button("🌐 Gerar página HTML", width="stretch"):
                st.session_state.cat_html = catalogo.gerar_html(
                    lista_prod, LOJA["loja_nome"], contato,
                    LOJA["loja_whatsapp"], LOJA["loja_cor"],
                )
            if "cat_html" in st.session_state:
                st.download_button("⬇️ Baixar página do catálogo", st.session_state.cat_html.encode("utf-8"),
                                   file_name="catalogo.html", mime="text/html", width="stretch")
            st.caption("Funciona sem internet, com botão “Quero este” para o WhatsApp.")

        st.markdown("##### 2. Mensagem para o WhatsApp")
        saudacao = st.text_input("Saudação", value="Olá! Segue nosso catálogo de peças em impressão 3D 😊")
        rodape = st.text_input("Rodapé", value="Fazemos peças personalizadas sob encomenda. Me chame para um orçamento!")
        msg = catalogo.mensagem_catalogo(lista_prod, LOJA["loja_nome"], saudacao, rodape, LOJA["loja_url"])
        st.code(msg, language=None)
        if not LOJA["loja_url"]:
            st.caption("Dica: preencha o *Endereço da loja on-line* em Configurações → Dados da loja para o link da loja entrar na mensagem.")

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
