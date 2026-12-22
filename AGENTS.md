# AGENTS.md

## Projeto
Tech Digest: pipeline self-hosted que coleta notícias de tecnologia (RSS/Atom, Hacker News, Lobsters, Techmeme), junta os links em histórias, deixa um editor de IA (Workers AI, guia em `config/editor.md`) escolher as cinco do dia, rotula as escolhidas com TypeSafe Jev (`typesafe-sdk`) e envia um digest diário por email (Resend). Também serve o site público (digest.joaoac.com) e a API de inscrição. Em produção em uma VPS (Docker Compose: um processo `app` com API e agendador, SQLite em `./data`, exposto por Cloudflare Tunnel).

## O produto em poucas linhas
- **O que é:** e-mail grátis, todo dia às 7h de Brasília, com até cinco links do que aconteceu de importante em tecnologia. Site: `digest.joaoac.com`; X: `@techdigestbr`.
- **Objetivo:** quem abre o e-mail sabe o que aconteceu sem caçar notícia. Bom: "ainda bem que assino"; ruim: "e daí?".
- **Público:** brasileiro que trabalha com software (dev, líder técnico, fundador) e usa IA todo dia.
- **Idioma:** português do Brasil; o site também existe em inglês. Links abrem no idioma original e só os títulos são traduzidos.
- **Voz:** um colega bem informado. Concreta, simples, em minúsculas, sem exagero, emoji ou hashtag.
- **Visual:** preto e branco com um único destaque verde-limão (`#c4fa45`).
- **Não é:** resumo de artigo, portal, recomendação personalizada nem curadoria feita à mão.

**Antes de escrever qualquer texto ou criar qualquer peça, leia [`docs/brand.md`](docs/brand.md) (marca, público, voz, visual) e [`docs/content.md`](docs/content.md) (fatos, receitas, links, conferência).** Conteúdo sai como rascunho: publicar em qualquer canal só com o OK do João para aquela peça.

## Stack e comandos
Python 3.12, stdlib-first (`http.server`, `sqlite3`, `unittest`), deps em `requirements.txt` (pip + `.venv`); ferramentas de dev em `requirements-dev.txt`.
- Instalar deps: `python -m pip install -r requirements.txt -r requirements-dev.txt`
- Rodar local: `set -a && source .env && set +a && python -m app.server` (jobs avulsos: `python -m app.main`, `app.process_daily`, `app.digest`, `app.send_digest`)
- Testes: `python -m unittest discover -s tests -v`
- Verificação completa: `scripts/check` (usa `.venv/bin` automaticamente)

## Como o Digest funciona
- **Coleta** (`app.main`, a cada 4h e 06:45): lê os feeds de `config/sources.yaml` e o que Hacker News, Lobsters e Techmeme estão destacando (`app/signals.py`); grava só metadados e sinais. Agregador é sinal, nunca a fonte mostrada ao leitor.
- **Escolha** (`app.process_daily`, 06:50): `app/desk.py` agrupa links em histórias e pesa cada uma; `app/newsroom.py` pede ao editor (`app/editor.py`) as finalistas, abre as páginas e pede a ordem final; o plano do dia fica em `articles.desk` e `desk_rank`. O Jev rotula só as finalistas. Se o editor cair, vale a ordem por peso. Detalhes e regras em `docs/curation.md`.
- **Envio** (`app.send_digest`, 07:00): `build_digest()` pega o plano na ordem do editor e aplica os limites de `config/digest.yaml` (IA, leituras, site, Hacker News, sem repetir história dos últimos 5 dias), até 5 links; o título do primeiro é o assunto do email; um email por assinante via Resend; no primeiro envio aceito, os artigos viram `delivered_at` (isso é a "edição" pública do dia) e o site é revalidado. Sem artigos, não há email.
- **Mudar o que entra na edição:** comece por `config/editor.md` (critério) e `config/sources.yaml` (fontes). Código só para o que nunca pode depender do modelo.
- **Nota autoral** (`app.notes`, opcional): texto escrito pelo autor, depois das notícias da edição. Só entra se estiver `approved`; sai uma única vez. O `url` é opcional (comentário curto sem post). Fluxo em `docs/editorial.md`.
- **Agendador** (`app/scheduler.py`): roda dentro do processo da API, horário de Brasília; cada slot roda uma vez (`job_runs`) e um job por vez (`pipeline_lock`).
- **Site:** `digest.joaoac.com` fica no repo `joaoac.com` (pasta `digest/`) e consome `POST /subscribe`, `GET /digests`, `GET /digests/<data>` e `/unsubscribe/<token>` desta API.
- **Inscrição:** `POST /subscribe` deixa o endereço `pending` e manda um e-mail; só o botão de `/confirm/<token>` ativa. `POST /webhooks/resend` tira da lista quem dá bounce permanente ou marca spam (`app/webhooks.py`). Só `active` recebe.

## Produção (para agents)
Leia `docs/production.md` antes de qualquer ação em produção. Resumo:
- Checkout de produção na VPS: `~/apps/tech-digest`, sempre `master` limpo. Nunca desenvolva nem edite arquivos nele; o desenvolvimento acontece em outro clone.
- Comandos dentro do container: `scripts/prod <módulo> [args]` (ex.: `scripts/prod app.backup --check`, `scripts/prod app.notes list`).
- Deploy é automático a cada push na `master` com `check` verde; manualmente, `scripts/deploy` no checkout de produção.
- **Nunca sem pedido explícito de uma pessoa:** rodar `app.send_digest` (envia email real para todos), aprovar uma nota, editar `data/digest.db`, apagar backups, mexer em `.env`.
- **Notas autorais:** o agent salva o texto que recebeu do autor, sem escrever, resumir nem traduzir. Salvar é `save`; `approve` só quando o autor mandar.
- Sem artigos no dia (`reason=no_articles`) deixou de ser normal: olhe `event=newsroom` e `event=collect_signals` no log.

## Estrutura
- `app/`: módulos planos por responsabilidade (`rss`, `signals`, `desk`, `editor`, `newsroom`, `content`, `classifier`, `scoring`, `digest`, `email`, `subscribers`, `server`, `scheduler`...). Entry points rodam com `python -m app.<modulo>`.
- `app/db.py`: todo o acesso ao SQLite e o schema (`init_db`, migrações incrementais por coluna). Mudança aqui exige registro em `.harness/allow-schema`.
- `config/`: guia do editor (`editor.md`), fontes, interesses (rótulos) e limites do digest.
- `social/`: gerador das imagens para o X (`scripts/social`, HTML/CSS com Playwright). Não roda em produção nem publica nada. Uso em `docs/social.md`.
- `tests/test_<modulo>.py`: um arquivo por módulo.
- `typings/`: stubs locais para libs sem tipos (ex: `feedparser`). Prefira stub a `ignore_missing_imports`.
- `docs/`: marca e voz (`brand.md`), produção de conteúdo (`content.md`), arquitetura, operações, produção (`production.md`), curadoria (`curation.md`), notas autorais (`editorial.md`), scoring e roadmap; mantenha atualizados quando o comportamento mudar.
- `compose.prod.yaml`, `scripts/deploy`, `scripts/prod`: produção na VPS. `compose.yaml` é só para desenvolvimento local.

## Convenções deste repo
- Testes com `unittest` (não pytest). Cada arquivo começa com `runpy.run_path(.../_bootstrap.py)` para ajustar `sys.path`/cwd; banco em arquivo temporário com `patch.object(db, "DB_PATH", ...)`; rede/IO externos via `unittest.mock.patch`.
- Erros: exceções da stdlib (`ValueError` para entrada inválida), sem tipo Result. Falhas de artigo individual não derrubam o pipeline.
- Dados circulam como `dict` vindos do SQLite; `dataclass(frozen=True)` para valores novos (ex: `subscribers.py`).
- Não armazenar nem republicar conteúdo integral de artigos: o texto extraído é temporário.
- Sem frameworks novos (web, ORM, test runner) sem pedir.

<!-- harness:start -->
## Agent harness
Este repo usa o [agent-harness](https://github.com/joaoantoniocoelho/agent-harness).
- **Verificação:** `scripts/check` é a definição de pronto (guardrails, teste junto da mudança, format, lint, typecheck, testes, build). O CI roda o mesmo script.
- **Planos:** `docs/plans/<slug>.md` (fora do git). Issues com label `agent-ready` já são o plano aprovado.
- **Precedência:** as convenções deste arquivo e as configs do repo prevalecem sobre os defaults globais do harness.
- **Schema/migrations:** autorizações registradas em `.harness/allow-schema`; statements destrutivos sempre exigem aprovação explícita.
<!-- harness:end -->
