# Imagens para o X

Gera PNG de 1600×900 a partir de JSON, em três formatos: `news`, `data` e `daily`. O gerador só cria o arquivo: não publica nada.

## Executar

Uma vez por máquina:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/playwright install --with-deps chromium
```

Depois:

```bash
scripts/social social/examples/news.json      # um ou mais arquivos
scripts/social --edition today                # a edição do dia, direto da API (ou AAAA-MM-DD)
scripts/social - < pedido.json                # JSON pela entrada padrão
```

| Opção | O que faz |
| --- | --- |
| `-o DIR` | Pasta de saída. Padrão: `preview/social/`, fora do git |
| `--assets DIR` | Pasta extra de imagens, além de `social/assets/` |

### Uso por um bot

- **Entrada:** `scripts/social -`, com um objeto ou uma lista. Uma lista abre o navegador uma vez só, então é mais rápida que várias chamadas.
- **Saída:** código `0` e uma linha de JSON por imagem, com `file` (caminho absoluto), `template` e `alt` (texto alternativo pronto para o post).
- **Erro:** código `1` e `{"error": "..."}` na saída de erro. Campo desconhecido, dado faltando e texto que não cabe são erros: o gerador nunca corta texto. Encurte e tente de novo.
- **Edição do dia:** rode `--edition today` depois das 7h. Antes disso, ou em dia sem edição, dá erro.
- Os fatos e o texto seguem [content.md](content.md).

```bash
echo '{"template": "news", "name": "npm-tokens", "category": "segurança",
  "title": "Falha no npm expõe tokens", "highlight": "tokens",
  "source": "The Verge"}' | scripts/social -
```

## Parâmetros

Os textos saem em minúsculas sozinhos, menos as siglas (IA, CPU, GPT-Ada) e Brasília. Mande a grafia original: o texto alternativo usa ela.

Exemplos completos em `social/examples/`. Em negrito, os obrigatórios. Todo JSON aceita `name`, o nome do arquivo de saída (letras, números, `-` e `_`).

### `news`

| Campo | Valor |
| --- | --- |
| **`template`** | `"news"` |
| **`category`** | Assunto, em minúsculas |
| **`title`** | Manchete. Melhor até 60 caracteres |
| **`source`** | Quem publicou a notícia |
| `highlight` | Trecho da manchete marcado em verde-limão. Curto: uma a três palavras, iguais às de `title` |
| `deck` | Uma frase de apoio |
| `date` | Data da notícia, `AAAA-MM-DD` |
| `backdrop` | Painel: `lime`, `ink` ou `none`. Padrão: `ink` com `highlight`, `lime` sem |
| `image` | Opcional, ver abaixo. Sem `image` nem `logo`, a manchete ocupa a peça inteira |
| `logo` | Opcional: caminho do logo. Sozinho, ocupa o painel; com `image`, vira um selo no canto |

| Campo de `image` | Valor |
| --- | --- |
| **`src`** | Caminho dentro da pasta de assets |
| `mode` | `cutout` (padrão): recorte com fundo transparente. `photo`: foto inteira, preenche o painel |
| `treatment` | `print` (padrão): preto e branco com retícula. `none`: a arte já vem tratada |
| `width` | Largura do recorte em px. Padrão: 760 |
| `anchor` | Borda em que o recorte encosta: `bottom` (padrão) ou `top` |
| `x`, `y` | Deslocamento em px a partir do canto direito |
| `flip` | `true` espelha |

É um destaque verde-limão por peça: o trecho, o painel ou um elemento da foto.

### `data`

| Campo | Valor |
| --- | --- |
| **`template`** | `"data"` |
| **`category`**, **`title`**, **`source`** | Como em `news` |
| `deck`, `date` | Como em `news`. Use `deck` para dizer como foi medido |
| `chart` | Barras: **`groups`**, `unit` e `note` |
| `stat` | Um número grande: **`value`** (texto), **`label`** e `note` |

É preciso ter `chart` ou `stat`, um dos dois. Cada grupo tem **`rows`** e um `label` opcional; cada linha tem **`label`**, **`value`** (número, sem unidade) e `highlight`. São até seis barras no total, sempre a partir do zero e na mesma escala.

### `daily`

| Campo | Valor |
| --- | --- |
| **`template`** | `"daily"` |
| **`date`** | Data da edição, `AAAA-MM-DD` |
| **`headlines`** | De uma a cinco manchetes. A primeira é o destaque |

## Adicionar assets

- **Onde:** logos em `social/assets/logos/`, recortes e fotos em `social/assets/art/` (crie a pasta se não existir). No JSON, o caminho é relativo a `social/assets/`: `"logos/github.svg"`.
- **Imagem de uma notícia só:** deixe em outra pasta e passe `--assets DIR`; não precisa entrar no git.
- **Formatos:** SVG, PNG, WebP ou JPG. Recorte precisa de fundo transparente e largura igual ou maior que `width`.
- **Logo:** o arquivo oficial, sem recolorir. Escolha o `backdrop` que dá contraste.
- **Foto:** só com licença de uso.
- **Símbolo do Tech Digest:** `brand/digest.png` tem 180 px. Não amplie nem redesenhe.
- **Cores e fontes:** no começo de `social/style.css`, iguais às do site.
