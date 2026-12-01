# Y'shtola AI Helper

> Assistente local de perguntas e respostas sobre **Final Fantasy XIV**, com recuperação de informações em uma base de conhecimento própria, controle de spoilers por expansão e respostas geradas pelo Google Gemini.

O projeto foi pensado para funcionar no Windows. Os arquivos coletados, documentos preparados, embeddings e banco vetorial ficam no computador. O Gemini é usado online para redigir a resposta a partir dos trechos recuperados; a pergunta e o contexto enviado ao modelo saem do computador.

## O que a aplicação faz

O Y'shtola AI Helper combina busca semântica e geração de texto em um fluxo RAG (*Retrieval-Augmented Generation*):

1. O usuário envia uma pergunta pela página web ou pelo terminal.
2. O modelo local de embeddings transforma a pergunta em um vetor.
3. O ChromaDB procura até cinco trechos relevantes, respeitando o limite de expansão escolhido.
4. O projeto envia a pergunta e esses trechos ao Gemini.
5. O modelo redige a resposta usando o contexto recebido.
6. A aplicação retorna a resposta, as fontes recuperadas e, quando aplicável, um aviso de spoiler.

O projeto não envia toda a base local ao Gemini em cada consulta. A base é preparada e armazenada localmente; a geração de linguagem depende de uma chave válida e de acesso à API Gemini.

O tom da assistente é inspirado em Y'shtola: sereno, inteligente e elegante, com calor humano, humor discreto e um toque fofo sem infantilização. Esse estilo é aplicado tanto à interface web quanto ao chat de terminal; a precisão e as fontes continuam sendo prioridade.

## Prévia visual do chat

As prévias abaixo foram montadas a partir das imagens de referência enviadas para documentar a interface. A primeira mostra a saudação e as abas de conversas salvas. A segunda inclui um trecho de uma resposta gerada pelo chat sobre Emet-Selch e Amaurot, com limite de spoilers em Shadowbringers e fontes visíveis.

![Prévia do chat com conversas em abas](docs/screenshots/chat-tabs.svg)

![Prévia de uma resposta do chat com fontes](docs/screenshots/chat-answer.svg)

## O que pode perguntar

Dependendo do material coletado e indexado, a aplicação pode responder perguntas sobre:

- personagens, regiões, organizações e lore;
- expansões e acontecimentos da história;
- quests, itens, jobs/classes e ações que existam na base;
- diálogos que tenham sido importados de arquivos CSV ou JSON.

A cobertura depende dos dados presentes. A coleta da XIVAPI contém campos estruturados e resumidos; ela não fornece automaticamente todo o texto narrativo de quests ou cutscenes. O chatbot não deve inventar falas. Se o contexto for insuficiente, ele informa que não encontrou dados suficientes.

## Tipos de resposta

O resultado depende do que a busca encontra:

| Situação | O que o usuário recebe |
|---|---|
| Há contexto relevante e permitido | Resposta gerada pelo Gemini e uma lista das fontes recuperadas, com links quando disponíveis. |
| A busca encontra material em expansões posteriores | Aviso de spoiler. A busca principal permanece filtrada pelo limite escolhido; o conteúdo posterior não é enviado ao prompt. |
| Não há trechos relevantes | Mensagem informando que a base local não contém dados suficientes. O Gemini não é chamado nesse caso. |
| Há erro de configuração ou da API | A interface mostra uma mensagem de erro, por exemplo chave Gemini ausente/inválida ou modelo indisponível. |

As referências indicam os documentos recuperados, não uma validação independente de cada frase da resposta. A qualidade das respostas acompanha a qualidade, cobertura e metadados das fontes locais.

## Controle de spoilers

A página oferece um seletor de progresso. O limite é enviado junto com cada pergunta e usado nos filtros do ChromaDB:

| Código | Expansão |
|---|---|
| `ARR` | A Realm Reborn |
| `HW` | Heavensward |
| `SB` | Stormblood |
| `SHB` | Shadowbringers |
| `EW` | Endwalker |
| `DT` | Dawntrail |

Documentos com uma classificação posterior ao limite não entram na recuperação principal. Se a pergunta mencionar um nome próprio que corresponda a um título da base, a aplicação também procura esse título em expansões posteriores e pode exibir um aviso sem revelar o conteúdo encontrado.

**A proteção depende dos metadados de expansão.** Artigos da wiki usam categorias quando disponíveis; registros sem classificação adequada podem receber a expansão padrão do processador. Quests da XIVAPI incluem expansão, mas NPCs, itens, ações e jobs são catalogados de forma simplificada e podem receber classificação genérica. Portanto, o filtro reduz spoilers, mas não é uma garantia perfeita para toda a base.

## Tecnologias

- **Python** — aplicação e coletores.
- **FastAPI e Uvicorn** — API local e servidor web.
- **Google Gemini (`google-genai`)** — geração de respostas online.
- **Sentence Transformers (`intfloat/multilingual-e5-small`)** — embeddings multilíngues calculados localmente.
- **ChromaDB** — armazenamento vetorial persistente e busca semântica.
- **Pydantic Settings** — configuração pelo arquivo `.env`.
- **HTTPX e Tenacity** — chamadas HTTP e tentativas com espera para os coletores.
- **Pytest** — suíte de testes existente no repositório.

## Estrutura

```text
.
├── data/
│   ├── raw/                    # Arquivos originais coletados/importados
│   │   ├── xivapi/
│   │   ├── wiki/
│   │   └── dialogues/
│   └── processed/              # Documentos normalizados e divididos em trechos
├── storage/
│   └── chroma_db/              # Banco local padrão (pode ser alterado no .env)
├── src/
│   ├── api.py                  # API FastAPI e início do servidor web
│   ├── main.py                 # Chat interativo no terminal
│   ├── config.py               # Configurações e valores padrão
│   ├── models.py               # Expansões e documentos de conhecimento
│   ├── collectors/
│   │   ├── xivapi.py           # Coletor paginado da XIVAPI v2
│   │   ├── wiki.py             # Coletor pela API do MediaWiki
│   │   └── dialogues.py        # Importador local de CSV/JSON
│   ├── processing/
│   │   └── text_processor.py   # Limpeza, normalização, chunking e indexação
│   ├── database/
│   │   └── vector_store.py     # Embeddings, ChromaDB, busca e filtro de spoilers
│   ├── chatbot/
│   │   ├── rag.py              # Orquestração da recuperação e geração
│   │   ├── prompts.py          # Instruções e montagem do contexto
│   │   └── gemini.py           # Cliente Gemini e fallback de modelos
│   └── static/
│       └── index.html          # Interface web da Y'shtola AI Helper
├── tests/                      # Testes automatizados
├── .env.example                # Modelo de configuração
├── .gitignore
├── requirements.txt
└── README.md
```

Os diretórios `data/raw`, `data/processed`, `storage`, o ambiente virtual e o arquivo `.env` são locais e ignorados pelo Git. O projeto não inclui dumps completos do jogo nem uma base preenchida no repositório.

## Requisitos

- Windows 10/11 e PowerShell.
- Python 3.11 ou superior (Python 3.12 é recomendado).
- Conexão com a internet para instalar dependências, coletar fontes e consultar o Gemini.
- Uma chave da Gemini API criada no [Google AI Studio](https://aistudio.google.com/apikey).
- Espaço em disco para os dados locais e o modelo de embeddings. A primeira execução pode baixar os pesos do modelo.

O plano gratuito do Google AI Studio está sujeito a cotas e disponibilidade. Embeddings e busca semântica são locais; a geração de resposta não é offline.

## Instalação no Windows

Abra o PowerShell na pasta do projeto e execute:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Se o PowerShell bloquear a ativação do ambiente virtual, use o executável diretamente nos comandos abaixo, por exemplo `.\.venv\Scripts\python.exe -m src.api`.

### Configurar o `.env`

Edite `.env` e preencha a chave sem aspas:

```dotenv
GEMINI_API_KEY=sua_chave_do_google_ai_studio
GEMINI_MODEL=gemini-3.8-flash
EMBEDDING_MODEL=intfloat/multilingual-e5-small
RETRIEVAL_MAX_DISTANCE=0.16
CHROMA_DB_PATH=storage/chroma_db
DEFAULT_MAX_EXPANSION=DT
```

Não publique nem envie a chave Gemini. O arquivo `.env` está no `.gitignore`.

`CHROMA_DB_PATH` pode ser relativo à pasta do projeto ou um caminho absoluto. Se o projeto estiver em OneDrive ou se o SQLite informar que o banco está somente para leitura, use uma pasta local fora da pasta sincronizada, por exemplo:

```dotenv
CHROMA_DB_PATH=C:/Users/SEU_USUARIO/AppData/Local/FFXIV-AI/chroma_db
```

Substitua `SEU_USUARIO` pelo nome da conta do Windows. O `DEFAULT_MAX_EXPANSION` aceita `ARR`, `HW`, `SB`, `SHB`, `EW` ou `DT`. O [modelo multilíngue E5](https://huggingface.co/intfloat/multilingual-e5-small) ajuda a aproximar perguntas em português de documentos da wiki em inglês. `RETRIEVAL_MAX_DISTANCE` define a distância cosseno máxima dos resultados semânticos; resultados acima do limite não são enviados ao Gemini. Perguntas que citam um nome presente como título na base também usam uma busca exata por esse título.

## Montar ou atualizar a base local

Execute os coletores primeiro; depois, processe e indexe os arquivos. Pare o servidor web antes de reindexar para evitar concorrência sobre o banco.

### XIVAPI v2

O coletor consulta a [XIVAPI v2](https://v2.xivapi.com/docs/) e salva os registros originais em `data/raw/xivapi/`. As planilhas configuradas são `Quest`, `ENpcResident`, `ClassJob`, `Action` e `Item`.

```powershell
# Coleta incremental das planilhas configuradas
python -m src.collectors.xivapi

# Coleta limitada para uma primeira execução ou inspeção
python -m src.collectors.xivapi --sheets Quest ClassJob --max-pages 3

# Recomeça a planilha do início
python -m src.collectors.xivapi --sheets Quest --full
```

A coleta incremental salva o cursor e pode ser retomada. Uma coleta completa pode fazer muitas requisições; use `--max-pages` para limitar a quantidade por execução. O coletor aplica um pequeno intervalo entre páginas e tentativas para alguns erros HTTP.

### Artigos da wiki

O código consulta a API MediaWiki da [ConsoleGamesWiki de FFXIV](https://ffxiv.consolegameswiki.com/), não faz scraping de páginas HTML.

```powershell
# Busca títulos específicos
python -m src.collectors.wiki --titles "Emet-Selch" "Hydaelyn" "Zodiark" "Amaurot"

# Pesquisa artigos pelo termo e coleta até o limite pedido
python -m src.collectors.wiki --search "Shadowbringers" --limit 10

# Atualiza artigos já salvos
python -m src.collectors.wiki --titles "Dawntrail" --refresh
```

Os artigos originais são guardados em `data/raw/wiki/pages.json`, incluindo título, URL, categorias, revisão e wikitext. O processamento remove marcações básicas da wiki e usa categorias para tentar determinar a expansão.

### Diálogos locais em CSV ou JSON

O projeto não baixa nem fornece dumps de diálogos automaticamente. Use arquivos que você tenha obtido e esteja autorizado a processar, colocando-os em `data/raw/dialogues/`.

Exemplo CSV com cabeçalho:

```csv
id,speaker,quest,expansion,location,dialogue_type,language,text
dlg-001,Nome do NPC,Nome da Quest,SHB,Amaurot,cutscene,en,Texto original da fala
```

O importador reconhece campos equivalentes como `Text`, `dialogue`, `npc`, `Quest`, `lang` e `type`. Em JSON, pode ser uma lista de objetos ou um objeto com a propriedade `dialogues`. Os metadados incluem falante, quest, expansão, localização, tipo, idioma e identificador da fonte.

```powershell
python -m src.collectors.dialogues
# Ou indique um caminho específico
python -m src.collectors.dialogues --input data/raw/dialogues/meus_dialogos.csv
```

### Processar e indexar

```powershell
python -m src.processing.text_processor
```

O processador limpa os conteúdos, gera documentos normalizados, divide textos longos em trechos de aproximadamente 900 caracteres com sobreposição de 150 e faz *upsert* no ChromaDB. A indexação pode demorar, especialmente em CPU. O modelo de embeddings é carregado localmente e permanece em cache após o primeiro download.

Ao iniciar o servidor web, a aplicação processa e indexa automaticamente os arquivos que já existem em `data/raw/` na primeira execução e novamente quando a última atualização tiver 90 dias ou mais. A coleção vetorial é reconstruída quando a atualização vence, o que também remove documentos antigos que deixaram de existir nas fontes locais. A data, o modelo de embeddings e a versão do índice ficam registrados em `data/processed/refresh_state.json`. Use o botão **Atualizar base** na interface para forçar uma nova reindexação quando sentir falta de informações. Essa ação reprocessa os arquivos locais; ela não baixa novas fontes da internet. Para coletar dados novos, execute os coletores XIVAPI e Wiki descritos acima e depois atualize a base.

## Executar a aplicação

### Como conversar no chat web

O cabeçalho identifica a assistente e traz o seletor de expansão. Escolha a expansão mais recente que você já concluiu antes de perguntar: esse limite é enviado junto com cada consulta e filtra a recuperação no ChromaDB.

A barra de conversas permite abrir várias conversas em abas e alternar entre elas. **+ Nova conversa** cria uma conversa separada; cada aba recebe automaticamente o título da primeira pergunta. O botão × fecha e exclui uma conversa salva, pedindo confirmação.

1. Digite uma pergunta no campo na parte inferior e pressione **Enviar**. Você também pode usar os botões de sugestões para começar.
2. Enquanto a consulta acontece, o chat mostra que está procurando na base e formulando a resposta.
3. A resposta aparece em uma mensagem, com formatação para negrito, itálico, títulos, listas, links Markdown e blocos de código. As referências recuperadas aparecem abaixo como etiquetas; quando existe URL, clique para abrir a fonte em outra aba.
4. Se a busca identificar material possivelmente relacionado a expansões futuras, aparece um aviso de spoiler. Se não encontrar contexto suficiente, a assistente informa isso em vez de inventar uma resposta.
5. A linha de status informa a conexão local e a quantidade de trechos disponíveis.

A imagem do cabeçalho é opcional. Para usá-la, coloque um arquivo chamado yshtola-avatar.png em src/static/. A interface exibe a imagem em um círculo com o ícone Meteor sobreposto. Se o arquivo não existir, uma inicial aparece no lugar. O visual usa fundo grafite inspirado no fundo do avatar, com detalhes lavanda e rosa claro.

O seletor de expansão fica salvo junto com cada conversa. As mensagens e referências ficam no armazenamento local do navegador (`localStorage`), neste computador e perfil do navegador; não são enviadas ao Gemini como histórico em consultas futuras. Limpar os dados do navegador apaga essas conversas. Para iniciar uma conversa nova, use o botão **+ Nova conversa**. Para iniciar a aplicação, rode o comando abaixo.

### Interface web

```powershell
python -m src.api
```

Abra [http://127.0.0.1:8000](http://127.0.0.1:8000). O endereço usa loopback: a interface foi configurada para uso local neste computador. Ao iniciar, a API abre o ChromaDB e pré-carrega o modelo de embeddings.

Para encerrar, pressione `Ctrl+C` no terminal em que o servidor foi iniciado.

### Chat no terminal

```powershell
python -m src.main
```

Comandos disponíveis durante a conversa:

```text
/expansion SHB    altera o limite de spoilers para Shadowbringers
/sair             encerra o chat
```

Pergunta única:

```powershell
python -m src.main --expansion SHB --question "Quem é Emet-Selch?"
```

## API local

O FastAPI também oferece documentação interativa em [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) enquanto o servidor está rodando.

### `GET /api/health`

Informa se a API está respondendo, o total de trechos no ChromaDB e a expansão padrão.

Exemplo:

```json
{
  "status": "ok",
  "indexed_chunks": 10035,
  "default_expansion": "DT"
}
```

### `POST /api/chat`

Entrada:

```json
{
  "question": "Quem é Emet-Selch?",
  "max_expansion": "SHB"
}
```

`question` deve conter entre 1 e 2.000 caracteres. `max_expansion` aceita as siglas das expansões listadas acima.

Resposta de sucesso:

```json
{
  "answer": "Resposta redigida a partir das fontes recuperadas.",
  "max_expansion": "SHB",
  "max_expansion_name": "Shadowbringers",
  "spoiler_warning": null,
  "sources": [
    {
      "title": "Emet-Selch",
      "source_type": "wiki",
      "source_id": "Emet-Selch",
      "expansion": "Shadowbringers",
      "source_url": "https://ffxiv.consolegameswiki.com/wiki/Emet-Selch"
    }
  ]
}
```

Os valores acima são apenas um exemplo de formato. A lista `sources` pode estar vazia se não houver contexto suficiente; nesse caso, `answer` informa a limitação da base. `spoiler_warning` contém um texto quando foram detectados resultados posteriores ao progresso escolhido.

Erros comuns: `400` para código de expansão inválido, `500` para configuração da chave e `502` para falhas da API Gemini ou do pipeline de resposta.

## Como a recuperação e as fontes funcionam

Cada documento indexado mantém título, tipo de fonte, identificador, URL quando disponível, idioma, categoria e metadados de expansão. O ChromaDB usa distância de cosseno para recuperar até cinco trechos. Quando a pergunta contém nomes próprios que correspondem exatamente a títulos indexados, esses artigos têm prioridade sobre resultados semânticos aproximados. O filtro de expansão é aplicado antes da chamada ao Gemini. Resultados semânticos que ultrapassam `RETRIEVAL_MAX_DISTANCE` são descartados; se nenhum trecho for relevante, o Gemini não é chamado.

As fontes são exibidas em cartões com rótulo de origem (`xivapi`, `wiki` ou `dialogue`), título e expansão; quando o documento tem URL, o link fica clicável na página. Os cartões são a lista de fontes da resposta, então a assistente não deve repetir marcadores como `[Fonte 1]` nem uma seção “Fontes consultadas” no texto. A resposta é gerada em português quando a pergunta está em português, embora grande parte das fontes esteja em inglês.

## Limitações e uso responsável

- A base não é uma cópia completa de FFXIV. Coletores e fontes comunitárias têm cobertura variável.
- A XIVAPI coleta apenas os campos definidos no projeto; quests estruturadas não equivalem ao roteiro integral de uma quest.
- Falas só podem ser respondidas se existirem literalmente nos dados importados e recuperados.
- A detecção e o bloqueio de spoilers dependem da expansão atribuída aos documentos; confira o limite selecionado e os metadados da base.
- O Gemini recebe a pergunta e os trechos escolhidos para gerar a resposta. Não use o chat para conteúdo privado.
- Disponibilidade, nomes de modelos e cotas do Gemini podem mudar. Se a API responder com 401, confirme a chave no AI Studio; se responder com 404, confira o modelo configurado em `GEMINI_MODEL`.
- Respeite os termos das APIs e as licenças/direitos dos materiais comunitários importados. O projeto não redistribui dumps do jogo.

## Testes

Para executar a suíte existente:

```powershell
pytest -v
```

Os testes cobrem modelos/configuração, coletores, processamento, busca RAG e endpoints da API. Eles não substituem a validação das chaves e cotas do serviço Gemini.

## Licença e créditos

Este repositório é um projeto de estudo e portfólio. Final Fantasy XIV e seus elementos pertencem aos respectivos titulares. As fontes de dados mantêm seus próprios termos, atribuições e licenças; consulte-as antes de reutilizar ou redistribuir conteúdo. Não há intenção de redistribuir arquivos extraídos do jogo.

