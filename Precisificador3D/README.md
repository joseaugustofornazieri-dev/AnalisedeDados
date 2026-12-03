# 🖨️ Precificador 3D — loja on-line + gestão de vendas

App em Streamlit para quem vende impressão 3D:

- **🛍️ Loja on-line** (pública): vitrine com fotos, categorias, busca, carrinho e pedido.
  O pedido entra sozinho em Encomendas como **🔔 Novo pedido** e o cliente avisa você pelo WhatsApp.
  Cada produto tem link próprio (`seu-app.streamlit.app/?produto=12`) para usar no Instagram/TikTok.
- **🔒 Gestão** (com senha, em `seu-app.streamlit.app/vendedor`), com menu lateral por seções:

| Seção | Página | O que faz |
|---|---|---|
| | 📊 Painel | Faturamento, lucro, comissões, resultado por canal, atrasos, materiais para repor. |
| Vendas | 🧾 Encomendas | Pedidos da loja, WhatsApp e marketplaces. Comissão do canal calculada sozinha. |
| | 👥 Clientes | Cadastro, histórico e valores em aberto. |
| Produtos | 🧮 Precificação | Custo pelos **materiais do estoque** (custo médio + perda), tempo e mão de obra; preço por canal. **Simulação de venda** com comissão, impostos, frete, lucro por canal e checagem de estoque. |
| | 🛍️ Produtos | Fotos, preços e margens com o **custo atualizado pelo estoque**; atualiza todos os custos com um clique. |
| | 📦 Estoque | Filamentos, saquinhos, argolas... Custo médio, mínimo, baixa automática, “dá para fazer X”. |
| | 📣 Divulgação | Catálogo em PDF e página HTML + mensagem pronta para WhatsApp. |
| Sistema | ⚙️ Configurações | Custos de produção, taxas dos canais, dados da loja, backup e ajuda. |

A barra lateral mostra o resumo do negócio (pedidos novos, atrasos, estoque para repor, vendas do mês).

---|---|
| 🧮 Calcular preço | Custo da peça e preço sugerido **em cada canal** (loja, Shopee, Mercado Livre, TikTok Shop). |
| 🛍️ Produtos | Fotos, cores, preço, custo, margem, vendidos e materiais usados por unidade. |
| 📋 Encomendas | Pedidos da loja, WhatsApp e marketplaces. Comissão do canal calculada sozinha. |
| 👥 Clientes | Cadastro, histórico e valores em aberto. |
| 📦 Estoque | Filamentos, saquinhos, argolas... Custo médio, mínimo, baixa automática, “dá para fazer X”. |
| 📈 Painel | Faturamento, lucro, comissões, resultado por canal, atrasos, materiais para repor. |
| 📤 Catálogo | PDF e página HTML com fotos + mensagem pronta para WhatsApp. |
| 💱 Taxas dos canais | Comissões por faixa de preço de cada plataforma (editáveis) + simulador. |

---

## Colocar no ar (Streamlit Cloud + Supabase, gratuito)

### 1. Criar o banco no Supabase
1. Crie uma conta em [supabase.com](https://supabase.com) e clique em **New project**.
   Escolha a região **South America (São Paulo)** e anote a **senha do banco**.
2. No projeto, clique em **Connect** (no topo) → **Session pooler** e copie o endereço.
   Ele se parece com:
   `postgresql://postgres.abcdefgh:[YOUR-PASSWORD]@aws-0-sa-east-1.pooler.supabase.com:5432/postgres`
3. Troque `[YOUR-PASSWORD]` pela senha do banco.

> Use o **Session pooler**: o Streamlit Cloud só fala IPv4, e a conexão direta do Supabase é IPv6.
> As tabelas são criadas sozinhas na primeira vez que o app abre.

### 2. Configurar o Streamlit Cloud
No app → **⋮ → Settings → Secrets**, cole (veja `.streamlit/secrets.toml.example`):

```toml
DATABASE_URL = "postgresql://postgres.abcdefgh:SUA_SENHA@aws-0-sa-east-1.pooler.supabase.com:5432/postgres"
ADMIN_SENHA = "uma-senha-forte-so-sua"
```

Salve. O app reinicia. Depois:
- **Loja:** `https://seu-app.streamlit.app`
- **Gestão:** `https://seu-app.streamlit.app/vendedor`

Na gestão, abra **Configurações → Dados da loja**, preencha nome, WhatsApp, Pix e o
endereço da loja, e salve. Em **Configurações → Custos de produção**, informe energia,
desgaste da máquina, mão de obra e impostos.

### 3. Manter a loja acordada
No plano gratuito, o Streamlit Cloud coloca o app para dormir após 12 h sem visitas, e o Supabase
pausa o banco após 7 dias sem uso. O workflow `.github/workflows/manter-loja-acordada.yml` abre a
loja a cada 6 horas e evita as duas coisas. Para ativar:

GitHub → seu repositório → **Settings → Secrets and variables → Actions → aba Variables →
New repository variable**: nome `LOJA_URL`, valor `https://seu-app.streamlit.app`.

Teste em **Actions → Manter loja acordada → Run workflow**.
(O GitHub desliga agendamentos de repositórios sem nenhum commit por 60 dias. Se acontecer, é só
reativar na aba Actions.)

### 4. Levar dados antigos para a nuvem (opcional)
Se você já usava o app no computador: na versão local, **🗄️ Backup → Baixar backup**; na versão
na nuvem, **🗄️ Backup → Restaurar**. Backups da versão anterior também funcionam.

---

## Rodar no computador

```bash
pip install -r requirements.txt
streamlit run app.py
```

Sem `DATABASE_URL`, os dados ficam em `dados/precificador3d.db` (SQLite) e a gestão abre sem senha.

## Sobre as taxas das plataformas

Os valores iniciais de **Configurações → Taxas dos canais** são referências pesquisadas em dez/2026:

- **Shopee** (desde 01/10/2026): até R$ 79,99 → 20% + R$ 4,50; R$ 80–99,99 → 14% + R$ 16;
  R$ 100–199,99 → 14% + R$ 20; acima → 14% + R$ 26 (por item).
- **Mercado Livre:** Clássico 10–14% e Premium 15–19% conforme a categoria (o app usa 12% e 17%),
  mais custo fixo abaixo de R$ 79 no envio próprio/Flex.
- **TikTok Shop** (desde 15/07/2026): abaixo de R$ 50 → 10% + R$ 4; a partir de R$ 50 → 6% + R$ 6.

As plataformas mudam as regras com frequência. Confira na central do vendedor e ajuste na aba.

## Arquivos

- `app.py` — entrada: decide entre loja (pública) e gestão (com senha) e monta o menu
- `paginas/` — uma tela por arquivo (loja, entrar, painel, encomendas, clientes, precificacao,
  produtos, estoque, divulgacao, configuracoes)
- `gestao_comum.py` — visual, barra lateral, janela de produto e funções da gestão
- `nucleo.py` — custo pelo estoque, preço por canal, simulação de venda, cache, login
- `.streamlit/config.toml` — tema visual
- `db.py` — banco (Supabase/PostgreSQL ou SQLite), estoque, backup
- `catalogo.py` — PDF, HTML e mensagens de WhatsApp
- `manter_acordado.py` — usado pelo workflow que mantém a loja acordada
