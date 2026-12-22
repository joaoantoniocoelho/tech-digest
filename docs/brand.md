# Marca, público e voz

O que o Tech Digest é, para quem, como fala e como se parece. Leia antes de escrever qualquer texto ou criar qualquer peça. Como produzir cada formato está em [content.md](content.md).

Este guia vale para o e-mail, o site, as redes e qualquer material de divulgação. Quando ele e o código discordarem sobre um texto que já está no ar, vale o que está no ar: corrija o guia.

Promessa, público, idiomas, critério editorial, textos citados, cores e letras vêm do produto como ele está em produção. O vocabulário, a pontuação e os "nunca" são recomendações tiradas desse mesmo material, para manter a voz igual. O João pode mudar qualquer uma; quando mudar, registre aqui.

## Em uma frase

**O Tech Digest é um e-mail grátis, todo dia às 7h, com até cinco links do que aconteceu de importante em tecnologia, em português.**

| | |
| --- | --- |
| Nome | Tech Digest. Nas peças da marca, em minúsculas: `tech digest` |
| Site | <https://digest.joaoac.com> |
| X | [@techdigestbr](https://x.com/techdigestbr) |
| Remetente | `Tech Digest <digest@digest.joaoac.com>` |
| Quem faz | João Coelho, engenheiro de software sênior ([joaoac.com](https://www.joaoac.com)) |
| Preço | Grátis, sem criar conta |
| Código | Aberto: [joaoantoniocoelho/tech-digest](https://github.com/joaoantoniocoelho/tech-digest) |

## Objetivo

Quem abre o e-mail às 7h sabe o que aconteceu em tecnologia sem passar o dia caçando notícia, e encontra pelo menos uma coisa que não veria em outro lugar.

O teste de tudo, da edição ao post, é a reação do leitor:

- **Boa:** "ainda bem que assino, senão talvez nem ficasse sabendo disso".
- **Ruim:** "e daí?".

O objetivo de todo conteúdo de divulgação é um só: a pessoa certa assinar o e-mail. Curtida e alcance são meio.

## Público

Brasileiro que trabalha com software: desenvolvedor, líder técnico, fundador. Usa IA e agentes de programação todo dia.

- **O que quer:** ficar por dentro e ter assunto no trabalho, gastando poucos minutos.
- **O que incomoda:** muita fonte para acompanhar, notícia repetida, título que esconde o fato, texto de divulgação disfarçado de notícia.
- **O que já sabe:** o básico da área. Não explique o que é uma API, um framework ou um modelo de linguagem. Explique o que é específico: um projeto pouco conhecido, uma sigla rara, o tamanho de uma falha.
- **Inglês:** muitos leem, e a maioria dos links abre em inglês. O valor é saber em português o que aconteceu e decidir se vale abrir.

Não é para quem procura análise de celular, dica de compra, cotação de ação ou curso de programação.

## O que é e o que não é

| É | Não é |
| --- | --- |
| Uma seleção: até cinco links por dia | Um portal ou um feed sem fim |
| O título, a fonte e o assunto; a leitura é no site original | Resumo ou cópia do artigo |
| A mesma edição para todo mundo | Recomendação personalizada |
| Primeiro notícia, e às vezes uma leitura longa | Lista de tutoriais |
| Escolhido por uma IA que segue um guia escrito pelo projeto | Escolhido à mão, link por link, pelo João |
| Projeto gratuito de um engenheiro que também assina | Uma redação ou uma empresa grande |

O critério editorial completo (o que entra, o que fica de fora, como ordenar) está em [`config/editor.md`](../config/editor.md), e o caminho de um link em [curation.md](curation.md). Não repita as regras em outro lugar: aponte para lá.

### Como falar da IA

A IA escolhe os links e traduz os títulos. Isso é dito abertamente no site, sem alarde e sem esconder. A IA não é o motivo para assinar: o motivo é saber o que aconteceu.

- **Diga:** "uma ia compara o que saiu com o que está repercutindo e fica com o que mais importa."
- **Não diga:** "curadoria 100% humana", "o joão lê tudo e escolhe", "powered by AI", "revolucionário".

## Idioma

- **Português do Brasil é o idioma da marca:** e-mail, redes e site na raiz.
- **O site também existe em inglês**, em `/en`. Toda página em inglês que convida a assinar avisa que o e-mail é em português.
- **Os links abrem no idioma original.** Diga isso quando a pessoa puder estranhar.
- **Os títulos das notícias são traduzidos** a partir da edição de 22/12/2026. As anteriores ficaram em inglês. Se a tradução falhar em um dia, o título sai no original.
- **A nota do João** fica no idioma em que ele escreveu. Ninguém traduz, resume nem corrige.

### Como traduzir um título

A mesma regra vale para o e-mail (`PROMPT` em `app/translation.py`) e para quem escreve um post:

1. Fiel: a mesma informação, nada a mais, nada a menos.
2. Natural para um desenvolvedor brasileiro, não palavra por palavra.
3. Nome próprio, código e termo que a área usa em inglês ficam como estão: deploy, bug, framework, open source, feature flag, prompt.

| Original | Tradução |
| --- | --- |
| Moving our bindings from Node to Workers | Migrando nossos bindings do Node para Workers |
| Feature flags are not a deploy strategy | Feature flags não são estratégia de deploy |
| Attention Is All You Need, eight years later | Attention Is All You Need, oito anos depois |

## Voz

Um colega da área, bem informado, que conta em uma frase o que aconteceu e segue o dia. Direto, calmo e útil.

- **Concreta:** diz o fato, o nome e a consequência. Não anuncia que vai dizer.
- **Simples:** palavra comum, frase curta, voz ativa.
- **Próxima:** "você", "dá para", "conhece alguém que ia gostar?". Um "tá" nas redes cabe; gíria do momento, não.
- **Sem exagero:** a notícia grande já é grande. Nada de urgência fabricada.
- **Honesta:** se não sabemos, não dizemos. Se é rumor, chamamos de rumor.

### Quem fala

| Onde | Pessoa | Exemplo no ar |
| --- | --- | --- |
| E-mail e páginas do site | O produto, falando com "você" | "todo dia às 7h de Brasília, você recebe até cinco links" |
| X da marca (@techdigestbr) | O produto; "nós" quando precisar | "por isso criamos o tech digest" |
| "Quem está por trás", no site | João, em primeira pessoa | "fiz o tech digest para ficar por dentro de tecnologia sem passar o dia caçando notícia" |
| Nota da edição e redes pessoais do João (LinkedIn incluído) | João, em primeira pessoa | Só com texto dele ou aprovado por ele |

A marca tem perfil próprio só no X. No LinkedIn, por enquanto, o rascunho é para o perfil do João; se a marca ganhar uma página lá, ela fala como o X.

Não ponha opinião na boca do João. Se o texto precisa dela, pergunte a ele.

### Forma

- **Minúsculas** nos textos da marca: site, corpo do e-mail e posts, inclusive no começo da frase e em nome de empresa ou produto no meio do texto ("anúncios de empresas como openai, google e cloudflare"). Mantêm a grafia original: Brasília, siglas, títulos de notícia e o nome da fonte quando aparece como crédito ao lado do link ("The Verge · 21 dez"). Nas imagens do X, manchete e fonte também vão em minúsculas; só as siglas ficam.
- **Nas redes pessoais do João**, a caixa é escolha dele. O blog dele também é em minúsculas.
- **Exceções com maiúscula:** o assunto do e-mail (é o título da notícia, cortado em 90 caracteres; nos e-mails de inscrição, "Boas-vindas ao Tech Digest") e o nome do remetente.
- **Nas minúsculas, "ia" pode confundir** com o verbo ("ia sair"). Nas redes, escreva "IA", como na bio do X. O site usa "ia" no texto corrido e "IA" nos rótulos de assunto.
- **Hora:** "às 7h" em português; "7:00 AM, Brasília time" em inglês. Diga "horário de Brasília" quando a pessoa puder estar em outro fuso.
- **Quantidade:** "até cinco links". Há limite de cinco, não garantia de cinco.
- **Pontuação:** ponto, vírgula e dois-pontos resolvem. Evite travessão, reticências e exclamação.
- **Emoji:** nenhum texto da marca usa. A seta `↓` ou `→` para apontar um link é o máximo.
- **Hashtag:** nenhum texto da marca usa.

### Vocabulário

| Prefira | Evite |
| --- | --- |
| e-mail, edição, links | newsletter, na chamada principal (tudo bem como categoria) |
| assinar, quero receber | inscreva-se já, garanta sua vaga |
| de graça, grátis | 100% gratuito, sem pagar nada |
| o que aconteceu, o que importa | fique antenado, por dentro de tudo |
| destaque do dia | manchete bombástica, notícia imperdível |
| sair da lista, cancelar inscrição | descadastrar |
| fonte original | portal parceiro |

### Antes e depois

Os exemplos de "assim não" foram inventados para este guia. Os de "assim" estão no ar.

| Assim não | Assim |
| --- | --- |
| Descubra as principais novidades do universo tech! 🚀 | o que importa hoje em tecnologia |
| Economize tempo com nossa curadoria inteligente | leia cinco títulos. saiba o que aconteceu. |
| Fique sempre à frente com insights exclusivos | acorde sabendo o que aconteceu. |
| Cancele a qualquer momento sem burocracia | dá para sair quando quiser. |
| Ops! Algo deu errado | não deu para concluir agora. tente de novo daqui a pouco. |

## Frases prontas

Textos que estão no ar. A fonte é [`digest/src/lib/copy.ts`](https://github.com/joaoantoniocoelho/joaoac.com/blob/master/digest/src/lib/copy.ts); confira lá antes de citar.

| Uso | Português | Inglês |
| --- | --- | --- |
| Título | o que importa hoje em tecnologia | the tech news that matters today |
| Promessa | leia cinco títulos. saiba o que aconteceu. | read five headlines. know what happened. |
| Fechamento | acorde sabendo o que aconteceu. | wake up knowing what happened. |
| Condições | até cinco links por dia, de graça. dá para sair quando quiser. | up to five links a day, free, in Brazilian Portuguese. unsubscribe anytime. |
| Botão | quero receber | sign me up |

**Descrição curta:** todo dia às 7h, um e-mail grátis com até cinco links: o que aconteceu de importante em tecnologia, software e ia, direto na fonte original.

**Descrição longa:** todo dia às 7h, um e-mail com até cinco links: os lançamentos, as falhas de segurança, as notícias que vão virar assunto no trabalho e, de vez em quando, um texto que merece mais tempo.

## Identidade visual

Preto e branco com um único destaque em verde-limão. A ideia por trás: no meio de muito recorte de jornal, uma mão escolhe o que importa.

### Arquivos

Ficam em [`digest/public`](https://github.com/joaoantoniocoelho/joaoac.com/tree/master/digest/public), no repo `joaoac.com`, e abrem direto pelo site:

| Arquivo | O que é | Uso |
| --- | --- | --- |
| [`digest.png`](https://digest.joaoac.com/digest.png) | Símbolo: "d" preto com três linhas de velocidade sobre verde-limão | Avatar, ícone, assinatura de peça. Arquivo pequeno (cerca de 180 px): não amplie |
| [`digest.jpg`](https://digest.joaoac.com/digest.jpg) | Imagem de compartilhamento, 1200×630, com o nome e a arte da mão | Prévia de link, peça institucional |
| [`selection.webp`](https://digest.joaoac.com/selection.webp) | A arte da mão escolhendo o recorte, 1000×490, sem texto | Banners e composições |

Precisa de um tamanho maior ou de vetor? Peça o original ao João. Não redesenhe o símbolo nem gere outro por IA.

### Cores

| Nome | Hex | Uso |
| --- | --- | --- |
| Verde-limão | `#c4fa45` | O destaque: botão, etiqueta, fundo do símbolo |
| Preto | `#080808` | Texto sobre o verde-limão, símbolo (no e-mail, `#1d1d1f`) |
| Texto | `#1d1d1f` | Títulos e texto sobre fundo claro |
| Bloco escuro | `#000000` | Um bloco de contraste por página, com texto `#f5f5f7` |
| Texto secundário | `#424245` | Descrições |
| Apagado | `#606065` | Fonte, data, legendas |
| Branco | `#ffffff` | Fundo principal |
| Cinza claro | `#f5f5f7` | Blocos e fundo de arte |
| Linha | `#d2d2d7` | Bordas no site (`#e5e5ea` no e-mail) |

- O verde-limão é **fundo ou marca, nunca cor de letra sobre branco**: não dá leitura. Sobre ele, o texto é sempre preto.
- Sobre o bloco escuro, o verde-limão pode ser cor de letra, como no contador do site.
- Um destaque por peça, além do símbolo. Se tudo é verde, nada é.
- O fundo é claro e não há modo escuro. O bloco preto é contraste dentro de uma peça clara, não um tema.

### Letras

| Uso | Fonte |
| --- | --- |
| Títulos | Inter Tight, peso 850, espaçamento apertado (`-0.035em`). O título da página inicial vai a 900 e `-0.045em` |
| Nome da marca | Inter Tight, peso 900, em minúsculas, `-0.045em` |
| Texto | IBM Plex Sans |
| Texto nas imagens do X | Inter (`social/style.css`) |
| Etiquetas pequenas | Monoespaçada do sistema, sobre verde-limão |
| E-mail | Fonte do sistema (webfont não carrega no Gmail) |

Cantos: 14 px em blocos, 8 px em botões. Os valores vivem em [`global.css`](https://github.com/joaoantoniocoelho/joaoac.com/blob/master/digest/src/styles/global.css) e, para o e-mail, no começo de `app/email.py`; mudou um, mude o outro.

### Arte

- Foto em preto e branco com textura de impressão (retícula), objeto recortado sobre fundo claro e liso.
- Um único elemento da foto em verde-limão: o que foi escolhido.
- Metáfora de seleção e de jornal: recorte, mão, pilha.
- **Nunca:** robô, cérebro brilhante, placa de circuito, degradê, neon, 3D, foto de banco de imagem, logo de outra empresa como se fosse parceira.
- Texto entra na composição, com a fonte da marca. Não peça para a IA escrever dentro da imagem.

Não confunda com o site pessoal `joaoac.com`, que usa laranja (`#fca052`) e títulos em Fraunces. Essas regras não valem para o Tech Digest.
