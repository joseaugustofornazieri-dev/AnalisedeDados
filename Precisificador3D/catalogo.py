"""Geração do catálogo de produtos: PDF, página HTML e mensagem para WhatsApp."""

from __future__ import annotations

import base64
import html
import io
import re
from datetime import date

from urllib.parse import quote

from fpdf import FPDF
from PIL import Image

import db


def dinheiro(valor: float) -> str:
    texto = f"R$ {valor:,.2f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def somente_digitos(telefone: str | None) -> str:
    return re.sub(r"\D", "", telefone or "")


def numero_whatsapp(telefone: str | None) -> str:
    """Converte (11) 98888-7777 em 5511988887777 (formato exigido pelo wa.me)."""
    d = somente_digitos(telefone)
    if not d:
        return ""
    if len(d) in (10, 11):  # DDD + número, sem código do país
        d = "55" + d
    return d


def link_whatsapp(telefone: str | None, mensagem: str) -> str:
    numero = numero_whatsapp(telefone)
    return f"https://wa.me/{numero}?text={quote(mensagem)}"


# ----------------------------------------------------------------------------
# Mensagem de texto
# ----------------------------------------------------------------------------
def mensagem_catalogo(produtos, nome_loja: str, saudacao: str = "", rodape: str = "", link_loja: str = "") -> str:
    linhas = []
    if saudacao:
        linhas += [saudacao.strip(), ""]
    linhas.append(f"*{nome_loja} — Catálogo*")
    linhas.append("")
    categoria_atual = None
    for p in produtos:
        cat = p.get("categoria") or "Outros"
        if cat != categoria_atual:
            if categoria_atual is not None:
                linhas.append("")
            linhas.append(f"▸ *{cat}*")
            categoria_atual = cat
        detalhe = f" ({p['cores']})" if p.get("cores") else ""
        linhas.append(f"• {p['nome']}{detalhe} — {dinheiro(p['preco_venda'])}")
    if link_loja:
        linhas += ["", f"🛒 Veja as fotos e faça seu pedido: {link_loja}"]
    if rodape:
        linhas += ["", rodape.strip()]
    return "\n".join(linhas)


def mensagem_encomenda(enc: dict, itens, nome_loja: str, chave_pix: str = "") -> str:
    """Resumo de uma encomenda para enviar ao cliente."""
    linhas = [f"*{nome_loja} — Pedido nº {enc['id']}*", ""]
    subtotal = 0.0
    for it in itens:
        valor = it["quantidade"] * it["preco_unitario"]
        subtotal += valor
        linhas.append(f"• {it['quantidade']}x {it['descricao']} — {dinheiro(valor)}")
    linhas.append("")
    if enc.get("desconto"):
        linhas.append(f"Desconto: -{dinheiro(enc['desconto'])}")
    if enc.get("frete"):
        linhas.append(f"Frete: {dinheiro(enc['frete'])}")
    total = subtotal - (enc.get("desconto") or 0) + (enc.get("frete") or 0)
    linhas.append(f"*Total: {dinheiro(total)}*")
    if enc.get("valor_pago"):
        linhas.append(f"Já pago: {dinheiro(enc['valor_pago'])}")
        restante = max(total - enc["valor_pago"], 0)
        if restante:
            linhas.append(f"Restante: {dinheiro(restante)}")
    if isinstance(enc.get("data_entrega"), str) and enc["data_entrega"]:
        d = enc["data_entrega"]
        linhas.append(f"Previsão de entrega: {d[8:10]}/{d[5:7]}/{d[0:4]}")
    linhas.append(f"Situação: {enc['status']}")
    if chave_pix and enc.get("status_pagamento") != "Pago":
        linhas += ["", f"Chave Pix: {chave_pix}"]
    return "\n".join(linhas)


# ----------------------------------------------------------------------------
# PDF
# ----------------------------------------------------------------------------
_TROCAS = {
    "—": "-", "–": "-", "“": '"', "”": '"', "‘": "'", "’": "'", "•": "-",
    "…": "...", "▸": ">", " ": " ",
}


def _latin1(texto) -> str:
    """As fontes padrão do PDF só aceitam latin-1 (que já cobre os acentos do português)."""
    texto = str(texto or "")
    for a, b in _TROCAS.items():
        texto = texto.replace(a, b)
    return texto.encode("latin-1", "ignore").decode("latin-1")


def _hex_para_rgb(cor: str) -> tuple[int, int, int]:
    cor = cor.lstrip("#")
    return tuple(int(cor[i : i + 2], 16) for i in (0, 2, 4))


class _PDFCatalogo(FPDF):
    def __init__(self, nome_loja: str, contato: str, cor: tuple[int, int, int]):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.nome_loja = nome_loja
        self.contato = contato
        self.cor = cor
        self.set_auto_page_break(auto=False)
        self.set_margins(12, 12, 12)

    def header(self):
        self.set_fill_color(*self.cor)
        self.rect(0, 0, 210, 26, style="F")
        self.set_text_color(255, 255, 255)
        self.set_xy(12, 7)
        self.set_font("Helvetica", "B", 18)
        self.cell(120, 8, _latin1(self.nome_loja))
        self.set_font("Helvetica", "", 9)
        self.set_xy(12, 16)
        self.cell(120, 5, _latin1(f"Catálogo de produtos - {date.today():%d/%m/%Y}"))
        if self.contato:
            self.set_xy(110, 11)
            self.cell(88, 5, _latin1(self.contato), align="R")
        self.set_text_color(30, 30, 30)

    def footer(self):
        self.set_y(-10)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(140, 140, 140)
        self.cell(0, 5, _latin1("Preços sujeitos a alteração. Peças feitas sob encomenda em impressão 3D."), align="L")
        self.cell(0, 5, f"{self.page_no()}", align="R")


def _imagem_quadrada(b: bytes, lado: int = 600) -> io.BytesIO:
    img = Image.open(io.BytesIO(b)).convert("RGB")
    w, h = img.size
    m = min(w, h)
    img = img.crop(((w - m) // 2, (h - m) // 2, (w - m) // 2 + m, (h - m) // 2 + m))
    img = img.resize((lado, lado))
    saida = io.BytesIO()
    img.save(saida, format="JPEG", quality=82)
    saida.seek(0)
    return saida


def gerar_pdf(produtos, nome_loja: str, contato: str = "", cor_hex: str = "#2E5A88",
              mostrar_descricao: bool = True) -> bytes:
    cor = _hex_para_rgb(cor_hex)
    pdf = _PDFCatalogo(nome_loja, contato, cor)

    colunas, gap = 2, 8
    largura = (210 - 24 - gap * (colunas - 1)) / colunas  # ~89 mm
    altura_foto = 62
    altura_card = altura_foto + (34 if mostrar_descricao else 20)
    topo, fundo = 32, 297 - 14

    pdf.add_page()
    x_idx, y = 0, topo
    for p in produtos:
        if y + altura_card > fundo:
            pdf.add_page()
            y = topo
        x = 12 + x_idx * (largura + gap)

        pdf.set_draw_color(225, 225, 225)
        pdf.set_fill_color(255, 255, 255)
        pdf.rect(x, y, largura, altura_card, style="DF", round_corners=True, corner_radius=2)

        foto = db.foto_principal(int(p["id"]))
        if foto:
            pdf.image(_imagem_quadrada(foto), x=x + (largura - altura_foto) / 2, y=y + 2,
                      w=altura_foto, h=altura_foto)
        else:
            pdf.set_fill_color(242, 242, 242)
            pdf.rect(x + 2, y + 2, largura - 4, altura_foto, style="F")
            pdf.set_xy(x, y + altura_foto / 2)
            pdf.set_font("Helvetica", "I", 9)
            pdf.set_text_color(150, 150, 150)
            pdf.cell(largura, 5, "sem foto", align="C")

        ty = y + altura_foto + 4
        pdf.set_text_color(30, 30, 30)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_xy(x + 3, ty)
        pdf.cell(largura - 6, 5, _latin1(p["nome"])[:48])

        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(*cor)
        pdf.set_xy(x + 3, ty + 6)
        pdf.cell(largura - 6, 6, _latin1(dinheiro(p["preco_venda"])))

        extras = " | ".join(
            str(v) for v in (p.get("cores"), p.get("dimensoes")) if v
        )
        if extras:
            pdf.set_font("Helvetica", "", 8)
            pdf.set_text_color(110, 110, 110)
            pdf.set_xy(x + 3 + 30, ty + 6.5)
            pdf.cell(largura - 36, 5, _latin1(extras)[:60], align="R")

        if mostrar_descricao and p.get("descricao"):
            pdf.set_font("Helvetica", "", 8.5)
            pdf.set_text_color(70, 70, 70)
            pdf.set_xy(x + 3, ty + 13)
            desc = _latin1(p["descricao"]).replace("\n", " ")
            if len(desc) > 170:
                desc = desc[:167].rsplit(" ", 1)[0] + "..."
            pdf.multi_cell(largura - 6, 4, desc, max_line_height=4, align="L")

        x_idx += 1
        if x_idx == colunas:
            x_idx = 0
            y += altura_card + gap

    return bytes(pdf.output())


# ----------------------------------------------------------------------------
# HTML (página única, com as fotos embutidas)
# ----------------------------------------------------------------------------
def gerar_html(produtos, nome_loja: str, contato: str = "", whatsapp: str = "",
               cor_hex: str = "#2E5A88") -> str:
    cards = []
    for p in produtos:
        foto = db.foto_principal(int(p["id"]))
        if foto:
            b64 = base64.b64encode(_imagem_quadrada(foto, 500).getvalue()).decode()
            img = f'<img src="data:image/jpeg;base64,{b64}" alt="{html.escape(p["nome"])}">'
        else:
            img = '<div class="semfoto">sem foto</div>'
        botao = ""
        if whatsapp:
            msg = f"Olá! Tenho interesse no produto: {p['nome']} ({dinheiro(p['preco_venda'])})"
            botao = f'<a class="btn" href="{link_whatsapp(whatsapp, msg)}" target="_blank">Quero este</a>'
        extras = " · ".join(html.escape(str(v)) for v in (p.get("cores"), p.get("dimensoes")) if v)
        cards.append(
            f"""<article class="card" data-cat="{html.escape(p.get('categoria') or 'Outros')}">
              {img}
              <div class="info">
                <h3>{html.escape(p['nome'])}</h3>
                <p class="preco">{dinheiro(p['preco_venda'])}</p>
                {f'<p class="extra">{extras}</p>' if extras else ''}
                {f'<p class="desc">{html.escape(p.get("descricao") or "")}</p>' if p.get('descricao') else ''}
                {botao}
              </div>
            </article>"""
        )
    categorias = sorted({p.get("categoria") or "Outros" for p in produtos})
    filtros = "".join(
        f'<button onclick="filtrar(this, \'{html.escape(c)}\')">{html.escape(c)}</button>' for c in categorias
    )
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(nome_loja)} — Catálogo</title>
<style>
 :root {{ --cor: {cor_hex}; }}
 * {{ box-sizing: border-box; }}
 body {{ margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; background: #f6f7f9; color: #222; }}
 header {{ background: var(--cor); color: #fff; padding: 28px 20px; text-align: center; }}
 header h1 {{ margin: 0 0 6px; font-size: 1.8rem; }}
 header p {{ margin: 0; opacity: .9; }}
 nav {{ display: flex; gap: 8px; flex-wrap: wrap; justify-content: center; padding: 16px; }}
 nav button {{ border: 1px solid var(--cor); background: #fff; color: var(--cor); border-radius: 20px; padding: 6px 14px; cursor: pointer; }}
 nav button.ativo {{ background: var(--cor); color: #fff; }}
 main {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 16px; padding: 0 16px 32px; max-width: 1100px; margin: 0 auto; }}
 .card {{ background: #fff; border-radius: 12px; overflow: hidden; box-shadow: 0 1px 4px rgba(0,0,0,.08); display: flex; flex-direction: column; }}
 .card img, .semfoto {{ width: 100%; aspect-ratio: 1; object-fit: cover; background: #eee; }}
 .semfoto {{ display: flex; align-items: center; justify-content: center; color: #999; }}
 .info {{ padding: 12px 14px 16px; display: flex; flex-direction: column; gap: 4px; flex: 1; }}
 .info h3 {{ margin: 0; font-size: 1rem; }}
 .preco {{ margin: 0; font-weight: 700; color: var(--cor); font-size: 1.15rem; }}
 .extra {{ margin: 0; font-size: .8rem; color: #777; }}
 .desc {{ margin: 4px 0 0; font-size: .85rem; color: #555; }}
 .btn {{ margin-top: auto; align-self: flex-start; background: #25D366; color: #fff; text-decoration: none; padding: 8px 14px; border-radius: 8px; font-size: .9rem; font-weight: 600; }}
 footer {{ text-align: center; font-size: .8rem; color: #888; padding: 20px; }}
</style></head>
<body>
<header><h1>{html.escape(nome_loja)}</h1><p>{html.escape(contato)}</p></header>
<nav><button class="ativo" onclick="filtrar(this, '')">Todos</button>{filtros}</nav>
<main>{''.join(cards)}</main>
<footer>Catálogo atualizado em {date.today():%d/%m/%Y}. Preços sujeitos a alteração.</footer>
<script>
function filtrar(b, cat) {{
  document.querySelectorAll('nav button').forEach(x => x.classList.remove('ativo'));
  b.classList.add('ativo');
  document.querySelectorAll('.card').forEach(c => c.style.display = (!cat || c.dataset.cat === cat) ? '' : 'none');
}}
</script>
</body></html>"""
