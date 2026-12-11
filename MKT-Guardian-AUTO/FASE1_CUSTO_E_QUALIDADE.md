# Fase 1 — Custo travado e qualidade do criativo definida

**Para o LEANDRO, em linguagem simples. Data: 09/12/2026, atualizado em 11/12/2026 (narração aprovada e modelo de roteiro Haiku 5.5). Só Guardian-AI. Sem campanha publicada ainda. Orçamento: R$ 200/mês.**

## O que mudou, em 1 minuto

1. **Vídeo caro deixou de ser padrão.** Kling só entra com a sua aprovação, para uma campanha que já provou que funciona. O padrão é imagem + vídeo simples feito no computador, sem pagar API de vídeo. A narração oficial, aprovada em 11/12/2026, é o ElevenLabs v4 (ver seção 2.1): cerca de US$ 0,013 por criativo.
2. **Todo criativo agora tem uma nota de qualidade, de 0 a 30** (6 critérios). Se tirar menos de 22, ou se algum critério tirar menos de 3, ele **não vai para publicação**. A QA técnica de antes continua, mas não basta mais.
3. **Todo gasto é registrado.** Cada criativo gera uma linha no arquivo `custo_criativos.jsonl`, com o custo estimado. Você vê quanto já gastou no mês com `python3 custo_resumo.py`.
4. **Os MP3 saem do Git.** Tem um script pronto para mandar as 6 trilhas (27 MB) para o Supabase Storage. Nada foi enviado nem apagado ainda — precisa da sua conferência.

## 1. Trava de custo — como funciona

**Metas combinadas:**
- Criativo estático: abaixo de **R$ 0,20**
- Vídeo simples: abaixo de **R$ 1,00**
- Mês inteiro: **R$ 200**
- Vídeo caro (Kling, estimado em R$ 3,50 por vídeo de 5s): só com aprovação explícita e só para vencedor

**O que já existia e eu confirmei no código:**
- Kling já vinha desligado por padrão (`KLING_ENABLED=false`). O problema era: bastava ligar para pagar tudo de novo, sem cache e sem teto.
- Não existia registro de custo por criativo, teto de gasto, nem log de tokens. O único freio era o saldo da Kling e o limite de 3 revisões — e cada revisão refazia tudo do zero.
- O modelo de texto/visão principal era o GPT-6 Luna via OpenCode (não o DeepSeek, que só aparece no README e nos logs antigos). Em 11/12/2026 ele foi trocado pelo Haiku 5.5 — ver seção 2.2. O Gemini é o fallback.

**Os 5 maiores vazamentos encontrados (auditoria completa no relatório da Fase 1):**
1. O loop de revisões multiplica tudo — até 4 vezes o custo de 1 criativo, sem reaproveitar nada aprovado.
2. Kling sem cache — cada geração é nova, mesmo com o prompt quase igual.
3. Imagem Gemini Pro em 2K, com 1 a 2 candidatas por criativo e até 3 tentativas cada.
4. QA multimodal repetida — até 5 chamadas de visão por criativo.
5. Copy e narração pagas antes de saber se a imagem vai funcionar — e o código apagava o MP3 antes de gerar de novo.

**O que eu mudei no código:**
- `cost_guard.py` (novo): teto mensal, preços estimados, cache por hash, registro de custo, e as funções `expensive_video_allowed()` e `elevenlabs_allowed()`.
- `mkt_agent_01.py`: `_generate_kling_video()` agora volta para o vídeo simples se a campanha não estiver aprovada para Kling — mesmo com `KLING_ENABLED=true`.
- `hybrid_tts.py`: desde 11/12/2026, `from_env()` usa `AUDIO_TTS_MODE=elevenlabs` (narração oficial aprovada) e `AUDIO_TTS_FALLBACK=false` por padrão — sem fallback, a qualidade não cai para o Chirp em silêncio. Chirp continua como alternativa explícita (`AUDIO_TTS_MODE=chirp`) e o modo `auto` continua existindo.
- `.env.example`: imagem padrão mudou de 2K para 1K, TTS padrão para Chirp, e entraram as variáveis `MKT_MONTHLY_BUDGET_BRL`, `MKT_ALLOW_KLING`, `MKT_KLING_APPROVED_IDS`, `MKT_ALLOW_ELEVENLABS`.

**Como liberar um vídeo caro, quando você quiser:**
No `.env`, coloque `MKT_ALLOW_KLING=true` e o id da campanha em `MKT_KLING_APPROVED_IDS` (ex: `MKT_KLING_APPROVED_IDS=campanha-123`). Sem o id na lista, continua bloqueado. O ElevenLabs já vem liberado (`MKT_ALLOW_ELEVENLABS=true` é o padrão desde 11/12/2026).

**Preços são estimativas, não fatura.** Os valores em `cost_guard.py` são de referência. Ajuste em `cost_prices.json` quando souber o preço real. O controle serve para decidir e registrar — não para prometer o preço exato do fornecedor.

## 2. Régua de qualidade do criativo — os 6 critérios

**Atualização 09/12/2026 — o 6º critério:** a régua de 5 critérios só lia texto. No mesmo dia, o criativo original da Dona Helena tirou 24/25 no texto, mas era um vídeo quadrado 1080x1080, de 24 e 40,7 segundos, com uma foto parada — e a régua aprovou. O 6º critério fecha esse buraco. Agora cada critério vale de 0 a 5. Total de 0 a 30.

| # | Critério | Pergunta simples |
|---|----------|------------------|
| 1 | Gancho nos 3 primeiros segundos | A pessoa entende o perigo logo no começo, ou passa direto? |
| 2 | Clareza do golpe | Dá para entender qual golpe é, quem está falando e o que o golpista quer? |
| 3 | Clareza do que fazer | Está óbvio o que a pessoa deve fazer agora? |
| 4 | Credibilidade | Parece real e honesto, sem promessa exagerada? |
| 5 | CTA | O botão/chamada final é único, curto e claro? |
| 6 | Formato e movimento | É vertical 9:16, dura até 15 segundos, tem 3 ou mais cenas e tem movimento de verdade? |

**Regra para publicar: 22 ou mais no total (de 30) E nenhum critério abaixo de 3.**

**Como a nota é calculada:** por regras claras do texto e dos dados do vídeo, sem pagar chamada de IA — custo zero. Cada nota vem com o motivo escrito. Exemplos:
- Gancho com “PIX URGENTE DO FILHO?” = 5. Gancho vazio = 0.
- Texto sem dizer o que fazer = 2. Texto com “Proteja seu WhatsApp agora” = 5.
- Promessa como “100% garantido” ou “ganhe dinheiro” = credibilidade 2.
- Formato e movimento: +2 se vertical 9:16, +1 se dura até 15s, +1 se tem 3 ou mais cenas, +1 se tem vídeo real ou captura do app. Sem ser vertical, no máximo 2. Só zoom lento numa foto não ganha o ponto de movimento.
- Sem nenhum dado de vídeo, o 6º critério vale 3 (neutro) e a régua de texto continua valendo — imagem de feed não é reprovada por aqui.

**Prova com o caso real da Dona Helena (09/12/2026):**
- Original (quadrado, 40,7s, 1 cena, foto parada): texto 23 + formato 0 = **23/30 — REPROVADO**, com o bloqueio `regua_criativa_abaixo_minimo: formato_movimento abaixo de 3`. Antes, com 5 critérios, ele passava com 24/25.
- Remake (vertical 9:16, 15,0s, 3 cenas, só zoom lento): texto 23 + formato 4 = **27/30 — APROVADO**. O ponto que falta é o vídeo real — continua sendo foto com zoom, não captura do app.
- A auditoria agora mede duração e dimensões direto do MP4 (ffprobe), em vez de confiar no que foi declarado. A régua roda depois da checagem de mídia para usar esses números.

**Onde a régua entra no código (não é só um documento):**
- `creative_ruler.py` (novo): calcula as 6 notas.
- `creative_asset_audit.py`: a função `_audit_creative_ruler()` roda dentro de `audit_creative_assets()`. Se reprovar, cria o bloqueio `regua_criativa_abaixo_minimo` e a campanha não vai para aprovação.
- `campaign_orchestrator.py`: a evidência da régua vai para `qa_evidence` (`creative_ruler_passed`, `creative_ruler_total`) e a publicação no Instagram é bloqueada se a régua estiver reprovada.
- A QA multimodal continua existindo. A régua complementa o que ela não mede: gancho de 3 segundos, clareza do golpe, clareza da ação e credibilidade. Não duplica o CTA e a coerência do roteiro, que a QA já avalia.

**Relação com os planos que já existiam no repo:**
- O Plano de Melhoria de Criatividade (2026-07-30) já tinha memória anti-repetição e rotação de headlines — fases 0 a 5 concluídas. A régua nova não duplica isso.
- O Plano de Criativos Profissionais (rev. 2026-09-19) já tinha medido um baseline de 10 criativos: média 3,38/5 em 10 critérios. A régua de 5 critérios é um recorte simples desse baseline, para você avaliar sem saber marketing.
- O arquivo MELHORIAS FUTURAS lembra que a imagem estática vira Reel em MP4 hoje. Isso continua pendente e não foi mexido na Fase 1.

## 2.1 Narração oficial — ElevenLabs v4 (aprovada em 11/12/2026)

**O que foi aprovado:** o criativo da Dona Helena com narração ElevenLabs v4, voz `QttbagfgqUCm9K0VgUyT` (a mesma dos criativos antigos), stability 0.65, similarity_boost 0.9, style 0.25, texto começando com "Uma voz clonada pode pedir PIX!". Narração de 14,64s no vídeo de 14,84s, volume geral de -20 LUFS. O LEANDRO aprovou em 11/12/2026: "ficou ótimo agora". **Ainda não foi publicado.**

**Custo:** cerca de US$ 0,013 por criativo de ~168 caracteres (US$ 0,08 por 1.000 caracteres no v4). Na tabela de preços do `cost_guard.py`, `elevenlabs_tts_1000_chars` vale R$ 0,44 (estimativa a ~R$ 5,50/US$, não é fatura). Em 90 criativos/mês, cerca de US$ 1,21 — dentro do orçamento de R$ 200/mês. O Chirp continua como alternativa gratuita, mas com tom mais chapado.

**Plano/licença — pendente de confirmação:** não foi possível verificar o plano da conta pela chave de API (a leitura da assinatura retornou HTTP 401, a chave não tem esse escopo). Se a conta estiver no plano gratuito, o áudio serve para ouvir e comparar, mas **não pode ser publicado** — para publicar precisa do Starter, US$ 6/mês. Confirmar o plano no painel do ElevenLabs antes de publicar.

**Duas checagens novas, automáticas (`narration_qa.py`):**
1. **Dicção por transcrição:** o áudio é transcrito com Whisper `small`, palavra por palavra com probabilidade. Palavra de conteúdo ouvida como outra palavra, ou abaixo de ~0,60 de probabilidade, reprova (`narracao_diccao`). Exceção: "Guardian", "AI", "WhatsApp" e "PIX", que o transcritor em português ouve mal mesmo com a pronúncia certa — o "AI" tem que sair em inglês ("ei-ai") e quem confirma é o ouvido do LEANDRO. Foi assim que se pegou o defeito real: `[urgent]` no início fazia "Voz clonada pode pedir PIX" sair como "Você clonada... primeiro PIX".
2. **Volume por frase:** cada frase é medida em LUFS. Frase mais de 3 dB abaixo da frase mais alta reprova (`narracao_volume_segmento`). Foi assim que se pegou o outro defeito real: `[slowly]` derrubou "Era a voz clonada" para -26,7 LUFS, cerca de 7 dB abaixo do resto.

**Regras gravadas no código:** `[urgent]`/`[rushed]` no início e `[slowly]` em qualquer lugar são removidos automaticamente antes de gerar (`sanitize_elevenlabs_text`). Sem `faster-whisper`/`ffmpeg` no ambiente, as checagens viram aviso, não erro — a auditoria não quebra.



## 2.2 Modelo de roteiro — Haiku 5.5 principal, Sonnet 5.5 só para vencedor (11/12/2026)

**O que foi decidido:** em teste cego com o mesmo tema (idosos + falsa central bancária), os três modelos disponíveis no OpenCode do LEANDRO geraram o roteiro sem identificação: Haiku 5.5 (22/25 no texto), Sonnet 5.5 (24/25) e GPT-6 Luna (21/25). O LEANDRO escolheu o roteiro do **Haiku 5.5** e aprovou: Haiku é o modelo principal da fábrica; o Sonnet 5.5 fica só para lapidar criativo que já provou resultado, nunca como padrão automático. O Gemini 4 Hydrogen não está disponível no OpenCode dele, e o Sonnet 5 está desativado no workspace — o 5.5 funciona.

**Custo medido no teste (1 roteiro):** Luna US$ 0,00060; Haiku US$ 0,00097 (preço de lista, cobrado via plano Go); Sonnet 5.5 US$ 0,01487 — cerca de 15 vezes o Haiku. Por milhão de tokens: Haiku e Luna US$ 0,10 de entrada / US$ 0,50 de saída; Sonnet cerca de US$ 2 / US$ 10. Ou seja, trocar Luna por Haiku não aumenta o custo.

**Onde entrou no código:** `opencode_client.py` — padrão `OPENCODE_MODEL=claude-haiku-5-5` e nova variável `OPENCODE_POLISH_MODEL=claude-sonnet-5-5` (só configurável; nenhum fluxo usa sozinho). O Haiku responde no endpoint Go; o Sonnet 5.5 não está incluído no Go, então, quando o Go responde que o modelo não está incluído, o código tenta automaticamente o endpoint Zen (`https://opencode.ai/zen/v1/chat/completions`). Modelos GPT-6/GPT-5 configurados manualmente continuam pela Responses API. Na trava de custo, entrou `opencode_polish_text` (R$ 0,08 estimado por lapidação).

## 3. Controle de custo por criativo — como usar

**Arquivo de registro:** `custo_criativos.jsonl` (1 linha por item, local, não vai para o Git).

**Ver o resumo do mês:**
```
python3 custo_resumo.py
python3 custo_resumo.py --csv
```

**Exemplo (não é dado real — é só o formato):** ver `custo_criativos_exemplo.csv`.
Uma campanha simples deve custar por volta de R$ 0,32: imagem 1K R$ 0,15 + copy R$ 0,10 + narração ElevenLabs ~R$ 0,07 (168 caracteres) + vídeo simples R$ 0,00. Com 60 criativos no mês (1 por dia em 2 canais), isso dá cerca de R$ 20 — dentro dos R$ 200. Um vídeo Kling sozinho (R$ 3,50) já custa mais que 10 criativos simples.

## 4. Trilhas sonoras — saída do Git para o Supabase Storage

**Hoje:** 6 MP3, 27 MB, dentro do Git. Isso deixa o clone lento e mistura áudio com código.

**Plano:**
1. Criar o bucket `mkt-trilhas-sonoras` no painel do Supabase (plano pago, Storage, bucket privado).
2. Rodar `python3 migrate_trilhas_supabase.py` — só gera o relatório e o `trilhas_manifest.json`, não envia nada.
3. Rodar `python3 migrate_trilhas_supabase.py --upload` — envia os 6 arquivos. Precisa de `SUPABASE_URL` e `SUPABASE_SERVICE_ROLE_KEY` no `.env`. Nunca coloque essas chaves no chat.
4. Conferir no painel do Supabase (baixar 1 arquivo e comparar o código SHA-256 do manifesto).
5. **Só depois da conferência e com a sua aprovação:** `git rm --cached` dos MP3 e commit. Isso tira os MP3 do Git, mas não apaga o histórico antigo nem os arquivos do seu computador.

**O que já foi feito:** o script existe, o manifesto pode ser gerado, e o `.gitignore` já ignora `trilhas_sonoras/*.mp3`, `.cache_geracao/` e `custo_criativos.jsonl`. **Nada foi enviado e nada foi apagado.** As licenças em texto continuam no Git — são pequenas e precisam ficar.

## 5. Testes

Rodei `python3 -m unittest discover -s tests -v` depois das mudanças.

**Resultado exato, verificado:**
- Antes das mudanças (código limpo, sem Fase 1): 143 testes, 17 erros.
- Depois das mudanças: 155 testes, 17 erros — **os mesmos 17, nenhum erro novo**.
- Os 12 testes novos passam todos: `test_cost_guard.py` (5), `test_creative_ruler.py` (5), `test_creative_ruler_gate.py` (2).
- Atualização 11/12/2026 (narração oficial + gate de dicção/volume): 174 testes, **os mesmos 17 erros pré-existentes, nenhuma falha nova**. Testes novos: `test_narration_qa.py` (13) e o padrão ElevenLabs em `test_cost_guard.py`.
- Os 17 erros são pré-existentes neste computador: falta instalar as dependências do projeto (`google-genai`, `python-dotenv` e outras do `requirements.txt`) — os módulos de teste nem chegam a importar. Não são causados pela Fase 1. Para rodar a suíte completa, instale as dependências num ambiente virtual (`pip install -r requirements.txt`) e rode de novo.

Mudanças intencionais de comportamento, documentadas:
- Narração padrão: primeiro mudou de `auto` para `chirp` (09/12) e depois, com a aprovação de 11/12/2026, para `elevenlabs` (v4, voz aprovada), sem fallback automático. Os testes do roteador usam modo explícito, então não quebram — o comportamento novo é só no `from_env()`, que é o usado em produção.
- A auditoria agora pode reprovar criativos que antes passavam, quando a régua reprova. Isso é intencional: é o gate novo. Testes novos cobrem isso (`test_creative_ruler.py`, `test_creative_ruler_gate.py`, `test_cost_guard.py`).

## 6. O que ficou pendente — precisa de você

1. **Campanhas de teste no seu PC:** `C:\Users\63652\Documents\LEANDRO\MKT MOTOR\output_campanha\Campanhas teste`. Não tenho acesso a esse caminho daqui — não há dispositivo pareado. Para auditar essas campanhas (a maioria, segundo você, com erro ou qualidade ruim), você precisa enviar um zip ou os arquivos. **Nenhum dado dessas campanhas foi inventado neste documento.** Sem elas, não dá para calibrar a régua com criativos reais nem medir o custo real por criativo.
2. **Upload das trilhas:** criar o bucket no Supabase e rodar o script com `--upload`, depois aprovar o `git rm --cached`.
3. **Preços reais:** confirmar os preços dos fornecedores que você usa (Gemini, OpenCode, Chirp, ElevenLabs, Kling) e ajustar `cost_prices.json`. Os valores atuais são estimativas.
4. **Decisão — ChatGPT/GEO:** confirmado por você que não é prioridade e não é canal. Fica fora da Fase 1 e da Fase 2 inicial.
5. **Plano do ElevenLabs:** confirmar no painel se a conta é gratuita ou Starter. Áudio do plano gratuito não pode ser publicado; Starter custa US$ 6/mês. A chave de API não permite ler a assinatura (HTTP 401), então isso só dá para confirmar no painel.
6. **Vídeo real ou captura do app:** o criativo aprovado ainda é foto com zoom lento — é o ponto que falta para 28/30 na régua. Melhoria da próxima etapa, não pendência da Fase 1.
7. **Imagem 2K vs 1K:** o padrão agora é 1K para caber na meta de R$ 0,20. Se você achar a qualidade da imagem 1K insuficiente, me diga — aí a meta de custo precisa ser revista, não a imagem escondida.

## 7. Próximos passos — Fase 2 (não iniciada)

1. Ingestão real de performance: Meta Business Suite e TikTok Analytics (gratuitos), com entrada manual no Supabase — nada de API paga no começo.
2. Dashboard simples verde/amarelo/vermelho, com regra de matar/escalar para orçamento baixo.
3. Calibrar a régua com as suas campanhas de teste, quando você enviar os arquivos.
4. Testar a publicação de imagem JPG pura no Feed (item pendente do MELHORIAS FUTURAS).
5. Quebrar os monolitos `campaign_orchestrator.py` (3.040 linhas) e `mkt_agent_01.py` (2.316 linhas) antes de plugar o analytics — senão o analytics vira o terceiro monolito.
