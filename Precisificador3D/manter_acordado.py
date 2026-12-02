"""Visita a loja para que o Streamlit Cloud não a coloque para dormir.

O Streamlit Cloud hiberna apps sem visitas por 12 horas, e uma simples requisição
HTTP não acorda o app: é preciso abrir a página num navegador de verdade. Este
script faz isso com o Playwright. Cada visita também consulta o banco, o que evita
a pausa por inatividade do Supabase no plano gratuito.

Uso: LOJA_URL=https://sua-loja.streamlit.app python manter_acordado.py
"""

import os
import sys

from playwright.sync_api import sync_playwright

url = os.environ.get("LOJA_URL", "").strip()
if not url:
    print("Defina a variável LOJA_URL (Settings → Secrets and variables → Actions → Variables).")
    sys.exit(0)

with sync_playwright() as p:
    navegador = p.chromium.launch()
    pagina = navegador.new_page()
    pagina.goto(url, wait_until="domcontentloaded", timeout=90_000)
    botao = pagina.get_by_role("button", name="Yes, get this app back up!")
    try:
        botao.wait_for(timeout=10_000)
        print("App estava dormindo. Acordando...")
        botao.click()
        pagina.wait_for_timeout(60_000)
    except Exception:
        print("App já estava acordado.")
        pagina.wait_for_timeout(20_000)
    navegador.close()
print("Visita concluída:", url)
