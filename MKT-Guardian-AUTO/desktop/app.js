import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const state = {
  supabase: null,
  session: null,
  refreshTimer: null,
  refreshInFlight: false,
  campaignSignature: "",
  pendingCampaigns: null,
  recoveryMode: false,
};

const configPanel = document.querySelector("#config-panel");
const loginPanel = document.querySelector("#login-panel");
const dashboard = document.querySelector("#dashboard");
const commandsPanel = document.querySelector("#commands-panel");
const message = document.querySelector("#message");
const campaignList = document.querySelector("#campaign-list");
const emptyState = document.querySelector("#empty-state");
const commandList = document.querySelector("#command-list");
const creationRequestList = document.querySelector("#creation-request-list");
const sessionLabel = document.querySelector("#session-label");
const logoutButton = document.querySelector("#logout-button");
const resetConfigButton = document.querySelector("#reset-config-button");
const forgotPasswordButton = document.querySelector("#forgot-password-button");
const statusFilter = document.querySelector("#status-filter");
const creationForm = document.querySelector("#new-campaign-form");
const passwordResetPanel = document.querySelector("#password-reset-panel");
const passwordResetForm = document.querySelector("#password-reset-form");
const decisionDialog = document.querySelector("#decision-dialog");
const decisionDialogTitle = document.querySelector("#decision-dialog-title");
const decisionDialogHelp = document.querySelector("#decision-dialog-help");
const decisionDialogInput = document.querySelector("#decision-dialog-input");
const decisionDialogError = document.querySelector("#decision-dialog-error");
const decisionDialogCancel = document.querySelector("#decision-dialog-cancel");
const decisionDialogConfirm = document.querySelector("#decision-dialog-confirm");
let decisionDialogResolver = null;

const PUBLISHABLE_STATUSES = new Set([
  "APROVADA",
  "PUBLICADA",
]);
const EDITORIAL_STATUS = "AGUARDANDO_APROVACAO_FINAL";

function showMessage(text, kind = "") {
  message.textContent = text;
  message.className = `message${kind ? ` ${kind}` : ""}`;
  message.classList.toggle("hidden", !text);
}

function showPanelMessage(id, text, kind = "") {
  const target = document.querySelector(`#${id}`);
  if (!target) return;
  target.textContent = text;
  target.className = `message${kind ? ` ${kind}` : ""}`;
  target.classList.toggle("hidden", !text);
}

function errorText(error, fallback) {
  return error?.message || fallback;
}

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString("pt-BR");
}

function displayValue(value) {
  return value === null || value === undefined || value === "" ? "—" : String(value);
}

const PUBLIC_LABELS = {
  idosos: "Idosos e aposentados vulneráveis a fraudes financeiras e familiares.",
  pais: "Pais preocupados com a segurança e integridade dos filhos na internet.",
  empresarios: "Empresários e donos de comércios expostos a golpes e clonagem de contas.",
  escolas: "Dirigentes e professores focados na segurança de dados escolares.",
};

const PUBLIC_IDS = {
  idosos: "idosos",
  pais: "pais",
  empresarios: "profissionais",
  escolas: "escolas",
};

const SCAM_LABELS = {
  falso_parente: "Golpe do Falso Parente / Novo Número no WhatsApp pedindo dinheiro urgente.",
  pix_fantasma: "Golpe do PIX e transferências bancárias sob indução mecânica ou pânico.",
  falsa_central: "Golpe da Falsa Central Bancária simulando atendimento institucional de segurança.",
  grooming: "Grooming / Aliciamento digital de menores e exposição de crianças online.",
  phishing: "Links maliciosos de Phishing e páginas clonadas para roubo de senhas.",
  clonagem_whatsapp: "Clonagem de WhatsApp via engenharia social e roubo do código SMS.",
  link_malicioso: "Links maliciosos: promoções falsas, encomenda retida, APK falso ou atualização fraudulenta.",
  falso_emprego: "Golpe do falso emprego: vagas home office, taxa de admissão e captura de documentos.",
  falso_investimento: "Golpe do falso investimento: lucro garantido, cripto e grupos VIP no WhatsApp.",
};

function validateSupabaseUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" || (url.protocol === "http:" && url.hostname === "localhost");
  } catch {
    return false;
  }
}

function validatePublishableKey(value) {
  const key = value.trim();
  if (!key) return "Informe a chave publicável do Supabase.";
  if (key.startsWith("sb_secret_") || key.includes("service_role")) {
    return "Esta é uma chave secreta. Use a Publishable key.";
  }
  if (!key.startsWith("sb_publishable_") && !key.startsWith("eyJ")) {
    return "Use a Publishable key ou a chave pública anon legada.";
  }
  return "";
}

function setAuthenticatedView(session) {
  state.session = session;
  const authenticated = Boolean(session);
  const recovering = state.recoveryMode;
  configPanel.classList.toggle("hidden", authenticated || Boolean(state.supabase));
  loginPanel.classList.toggle("hidden", !state.supabase || authenticated || recovering);
  passwordResetPanel.classList.toggle("hidden", !recovering);
  dashboard.classList.toggle("hidden", !authenticated || recovering);
  commandsPanel.classList.toggle("hidden", !authenticated || recovering);
  logoutButton.classList.toggle("hidden", !authenticated || recovering);
  sessionLabel.textContent = authenticated
    ? session.user.email || "Autenticado"
    : state.supabase
      ? "Não autenticado"
      : "Desconectado";
}

function isPasswordRecoveryUrl() {
  const query = new URLSearchParams(window.location.search);
  const hash = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  return query.get("type") === "recovery" || hash.get("type") === "recovery";
}

function initializeSupabase(url, key) {
  state.recoveryMode = isPasswordRecoveryUrl();
  state.supabase = createClient(url, key, {
    auth: { persistSession: false, autoRefreshToken: true, detectSessionInUrl: true },
  });
  state.supabase.auth.onAuthStateChange((eventName, session) => {
    if (eventName === "PASSWORD_RECOVERY") {
      state.recoveryMode = true;
      stopRefresh();
      setAuthenticatedView(session);
      return;
    }
    if (eventName === "SIGNED_OUT" || !session) {
      if (eventName === "SIGNED_OUT") state.recoveryMode = false;
      stopRefresh();
    }
    setAuthenticatedView(session);
    if (session && !state.recoveryMode) {
      startRefresh();
    }
  });
  setAuthenticatedView(null);
}

async function connectSupabase(event) {
  event.preventDefault();
  const url = document.querySelector("#supabase-url").value.trim();
  const key = document.querySelector("#publishable-key").value.trim();
  if (!validateSupabaseUrl(url)) {
    showPanelMessage("config-message", "Informe uma URL HTTPS v\u00e1lida do Supabase.", "error");
    return;
  }
  const keyError = validatePublishableKey(key);
  if (keyError) {
    showPanelMessage("config-message", keyError, "error");
    return;
  }
  initializeSupabase(url, key);
  showPanelMessage("config-message", "Supabase conectado. Fa\u00e7a login para continuar.", "success");
}

async function requestPasswordReset() {
  if (!state.supabase) return;
  const email = document.querySelector("#email").value.trim();
  if (!email) {
    showPanelMessage("password-recovery-message", "Digite seu e-mail acima e clique novamente em Esqueci minha senha.", "error");
    document.querySelector("#email").focus();
    return;
  }
  forgotPasswordButton.disabled = true;
  forgotPasswordButton.textContent = "Enviando...";
  showPanelMessage("password-recovery-message", "Solicitando o e-mail de recupera??o. Aguarde...", "");
  try {
    const redirectTo = `${window.location.origin}${window.location.pathname}`;
    const { error } = await state.supabase.auth.resetPasswordForEmail(email, { redirectTo });
    if (error) throw error;
    showPanelMessage(
      "password-recovery-message",
      "Link de recupera\u00e7\u00e3o enviado! Acesse sua caixa de entrada. Abra somente o e-mail mais recente e clique em Redefinir Senha.",
      "success",
    );
  } catch (error) {
    showPanelMessage(
      "password-recovery-message",
      errorText(error, "N\u00e3o foi poss\u00edvel enviar o e-mail de recupera\u00e7\u00e3o. Tente novamente em alguns minutos."),
      "error",
    );
  } finally {
    forgotPasswordButton.disabled = false;
    forgotPasswordButton.textContent = "Esqueci minha senha";
  }
}

async function signIn(event) {
  event.preventDefault();
  if (!state.supabase) return;
  const submitButton = event.currentTarget.querySelector("button[type=submit]");
  const email = document.querySelector("#email").value.trim();
  const password = document.querySelector("#password").value;
  submitButton.disabled = true;
  submitButton.textContent = "Entrando...";
  showPanelMessage("auth-message", "Validando acesso...", "");
  try {
    const { error } = await state.supabase.auth.signInWithPassword({ email, password });
    if (error) {
      showPanelMessage(
        "auth-message",
        `Não foi possível entrar: ${errorText(error, "credenciais inválidas")}`,
        "error",
      );
      return;
    }
    document.querySelector("#password").value = "";
    showMessage("Login realizado. Carregando campanhas...", "success");
  } catch (error) {
    const detail = errorText(error, "verifique a rede");
    const messageText = /invalid api key/i.test(detail)
      ? "Chave inválida para esta URL. Copie a Publishable key do mesmo projeto Supabase."
      : `Não foi possível conectar: ${detail}`;
    showPanelMessage(
      "auth-message",
      messageText,
      "error",
    );
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "Entrar";
  }
}

async function signOut() {
  if (!state.supabase) return;
  const { error } = await state.supabase.auth.signOut();
  if (error) showMessage(`N\u00e3o foi poss\u00edvel sair: ${errorText(error, "erro de sess\u00e3o")}`, "error");
}

async function updatePassword(event) {
  event.preventDefault();
  if (!state.supabase || !state.recoveryMode) return;
  const submitButton = passwordResetForm.querySelector("button[type=submit]");
  const password = document.querySelector("#new-password").value;
  const confirmation = document.querySelector("#confirm-password").value;
  if (password.length < 8) {
    showPanelMessage("password-reset-message", "A senha deve ter pelo menos 8 caracteres.", "error");
    return;
  }
  if (password !== confirmation) {
    showPanelMessage("password-reset-message", "As senhas n\u00e3o s\u00e3o iguais.", "error");
    return;
  }
  submitButton.disabled = true;
  submitButton.textContent = "Salvando...";
  showPanelMessage("password-reset-message", "Atualizando sua senha...", "");
  try {
    const { error } = await state.supabase.auth.updateUser({ password });
    if (error) throw error;
    passwordResetForm.reset();
    state.recoveryMode = false;
    await state.supabase.auth.signOut();
    setAuthenticatedView(null);
    showPanelMessage("auth-message", "Senha atualizada. Entre com a nova senha.", "success");
  } catch (error) {
    showPanelMessage(
      "password-reset-message",
      errorText(error, "N\u00e3o foi poss\u00edvel atualizar a senha."),
      "error",
    );
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "Salvar nova senha";
  }
}

function resetConfiguration() {
  stopRefresh();
  state.supabase = null;
  state.session = null;
  state.recoveryMode = false;
  document.querySelector("#publishable-key").value = "";
  document.querySelector("#password").value = "";
  setAuthenticatedView(null);
  showPanelMessage(
    "config-message",
    "Informe novamente a URL e a chave do projeto.",
    "success",
  );
}

async function loadCampaigns() {
  const status = statusFilter.value;
  let query = state.supabase
    .from("mkt_campaigns")
    .select(
      "campaign_id,version,status,publico,golpe,canal,midia,basename," +
      "storage_bucket,storage_path,legenda,roteiro,preset,metadata,plataforma," +
      "id_retornado,mensagem_erro,aprovado_por,data_criacao,data_aprovacao,data_publicacao,atualizado_em",
    )
    .order("data_criacao", { ascending: false })
    .limit(50);
  if (status) query = query.eq("status", status);
  const { data, error } = await query;
  if (error) throw error;
  return (data || []).slice().sort((left, right) => {
    const created = String(right.data_criacao || "").localeCompare(String(left.data_criacao || ""));
    if (created) return created;
    return String(right.atualizado_em || "").localeCompare(String(left.atualizado_em || ""));
  });
}

async function loadCommands() {
  const { data, error } = await state.supabase
    .from("mkt_campaign_commands")
    .select("id,campaign_id,action,status,requested_by,result,created_at,completed_at")
    .order("created_at", { ascending: false })
    .limit(20);
  if (error) throw error;
  return data || [];
}

async function loadCreationRequests() {
  const { data, error } = await state.supabase
    .from("mkt_campaign_creation_requests")
    .select("id,status,config,result,error_message,created_at,claimed_at,completed_at")
    .order("created_at", { ascending: false })
    .limit(20);
  if (error) throw error;
  return data || [];
}

function creationStatusText(status) {
  return {
    PENDING: "Na fila",
    CLAIMED: "Gerando",
    SUCCEEDED: "Pronta para revisão",
    FAILED: "Falhou",
    CANCELLED: "Cancelada",
  }[status] || status || "Desconhecido";
}

function renderCreationRequests(requests) {
  creationRequestList.replaceChildren();
  if (!requests.length) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.textContent = "Nenhuma solicitação recente.";
    creationRequestList.append(empty);
    return;
  }
  for (const request of requests) {
    const row = document.createElement("article");
    row.className = "creation-request-row";
    const heading = document.createElement("div");
    heading.className = "creation-request-heading";
    const title = document.createElement("strong");
    title.textContent = creationStatusText(request.status);
    const status = document.createElement("span");
    status.className = `status-pill request-${String(request.status || "").toLowerCase()}`;
    status.textContent = request.status || "—";
    heading.append(title, status);

    const details = document.createElement("p");
    details.className = "creation-request-details";
    const campaignId = String(request.result?.campaign_id || "").trim();
    const campaignText = campaignId ? ` - campanha ${campaignId}` : "";
    const requestConfig = request.config || {};
    const requestSummary = [requestConfig.publico_slug, requestConfig.golpe_id, requestConfig.midia]
      .filter(Boolean)
      .join(" \u00b7 ");
    details.textContent = `Solicita\u00e7\u00e3o ${request.id}${campaignText} - criada em ${formatDate(request.created_at)}${requestSummary ? ` ? ${requestSummary}` : ""}`;

    const explanation = document.createElement("p");
    explanation.className = "creation-request-explanation";
    if (request.status === "FAILED") {
      explanation.textContent = request.error_message || "O worker não conseguiu concluir a geração.";
    } else if (request.status === "SUCCEEDED") {
      explanation.textContent =
        "Geração concluída. Verifique a campanha na lista abaixo e faça a aprovação editorial.";
    } else if (request.status === "CLAIMED") {
      explanation.textContent = request.result?.message || "O worker Linux est\u00e1 processando a solicita\u00e7\u00e3o.";
    } else if (request.status === "PENDING") {
      explanation.textContent = "Aguardando o worker Linux iniciar o processamento.";
    } else {
      explanation.textContent = "A solicitação não será processada.";
    }
    row.append(heading, details, explanation);
    creationRequestList.append(row);
  }
}

async function requestCampaignCreation(event) {
  event.preventDefault();
  if (!state.supabase || !state.session) return;
  const submitButton = creationForm.querySelector("button[type=submit]");
  const publicoSlug = document.querySelector("#new-publico").value;
  const golpeId = document.querySelector("#new-golpe").value;
  const mediaKey = document.querySelector("#new-midia").value;
  const channelKey = document.querySelector("#new-canal").value;
  const objectiveKey = document.querySelector("#new-objetivo").value;
  if (!publicoSlug || !golpeId || !mediaKey || !channelKey || !objectiveKey) {
    showPanelMessage("creation-message", "Preencha as seis etapas da campanha.", "error");
    return;
  }
  if (mediaKey === "imagem" && channelKey !== "meta") {
    showPanelMessage(
      "creation-message",
      "Imagem estática só pode ser criada para Meta Ads.",
      "error",
    );
    return;
  }
  const mediaLabels = {
    imagem: "Imagem Estática Square (1080x1080)",
    video: "Vídeo Vertical Animado",
  };
  const channelLabels = {
    meta: "Meta Ads (Instagram/Facebook)",
    tiktok: "TikTok / YouTube Shorts",
  };
  const objectiveLabels = {
    install: "Instalação do Aplicativo (Downloads)",
    leads: "Geração de Leads Qualificados",
  };
  const config = {
    publico: PUBLIC_LABELS[publicoSlug],
    publico_id: PUBLIC_IDS[publicoSlug],
    publico_slug: publicoSlug,
    golpe: SCAM_LABELS[golpeId],
    golpe_id: golpeId,
    midia: mediaLabels[mediaKey],
    canal: channelLabels[channelKey],
    objetivo: objectiveLabels[objectiveKey],
    aprovacao_desktop: true,
    aprovacao_telegram: false,
    aprovacao_terminal: false,
    postar_instagram: false,
  };
  submitButton.disabled = true;
  submitButton.textContent = "Enfileirando...";
  try {
    const { data: userData, error: userError } = await state.supabase.auth.getUser();
    if (userError || !userData?.user?.id) {
      throw userError || new Error("Sessão autenticada não encontrada.");
    }
    const { data, error } = await state.supabase
      .from("mkt_campaign_creation_requests")
      .insert({
        source: "DESKTOP",
        requested_by: userData.user.id,
        requester_label: "Desktop",
        config,
      })
      .select("id,status,created_at")
      .single();
    if (error) throw new Error("Não foi possível enfileirar a campanha.");
    showPanelMessage(
      "creation-message",
      `Campanha enfileirada com sucesso. Solicitação ${data.id} — o worker Linux iniciará a geração.`,
      "success",
    );
    creationForm.reset();
    const creationRequests = await loadCreationRequests();
    renderCreationRequests(creationRequests);
    showPanelMessage("creation-queue-message", "Solicita\u00e7\u00e3o registrada e acompanhamento atualizado.", "success");
    void refreshData();
  } catch (error) {
    showPanelMessage(
      "creation-message",
      errorText(error, "Não foi possível criar a campanha."),
      "error",
    );
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "Enfileirar geração";
  }
}

async function resolvePlayableStoragePath(campaign) {
  const storagePath = String(campaign.storage_path || "");
  if (!storagePath) {
    return "";
  }
  if (storagePath.toLowerCase().endsWith(".mp4")) {
    return storagePath;
  }
  const videoPath = storagePath.replace(/\.[a-zA-Z0-9]+$/, ".mp4");
  if (videoPath === storagePath) {
    return storagePath;
  }
  const { data, error } = await state.supabase.storage
    .from(campaign.storage_bucket || "mkt-campaign-assets")
    .createSignedUrl(videoPath, 300);
  if (!error && data?.signedUrl) {
    return videoPath;
  }
  return storagePath;
}

async function createPreview(assetFrame, campaign) {
  const storagePath = await resolvePlayableStoragePath(campaign);
  if (!storagePath) {
    const placeholder = document.createElement("p");
    placeholder.className = "asset-placeholder";
    placeholder.textContent = "Asset ainda não disponível.";
    assetFrame.append(placeholder);
    return "";
  }
  const { data, error } = await state.supabase.storage
    .from(campaign.storage_bucket || "mkt-campaign-assets")
    .createSignedUrl(storagePath, 300);
  if (error || !data?.signedUrl) {
    const placeholder = document.createElement("p");
    placeholder.className = "asset-placeholder";
    placeholder.textContent = "Não foi possível carregar a prévia.";
    assetFrame.append(placeholder);
    return "";
  }
  const url = new URL(data.signedUrl);
  if (url.protocol !== "https:") {
    throw new Error("URL de prévia insegura.");
  }
  const isVideo = storagePath.toLowerCase().endsWith(".mp4");
  const media = document.createElement(isVideo ? "video" : "img");
  media.src = url.href;
  media.alt = `Prévia da campanha ${campaign.campaign_id}`;
  if (isVideo) {
    media.controls = true;
    media.playsInline = true;
    media.preload = "metadata";
    media.addEventListener("ended", flushPendingCampaigns);
  }
  assetFrame.append(media);
  return url.href;
}

function addMetaItem(container, label, value) {
  const term = document.createElement("dt");
  term.textContent = label;
  const description = document.createElement("dd");
  description.textContent = displayValue(value);
  container.append(term, description);
}

function campaignStatusText(status) {
  return {
    GERANDO: "Gerando",
    PRODUZIDA: "Em valida\u00e7\u00e3o autom\u00e1tica",
    AGUARDANDO_APROVACAO_FINAL: "Aguardando sua aprova\u00e7\u00e3o",
    AJUSTE_SOLICITADO: "Ajuste solicitado",
    APROVADA: "Aprovada por voc\u00ea",
    REJEITADA: "Rejeitada",
    PUBLICADA: "Publicada",
    ERRO_PUBLICACAO: "Erro de publica\u00e7\u00e3o",
  }[status] || status || "Desconhecido";
}

function isTikTokCampaign(campaign) {
  return String(campaign.canal || "").toLowerCase().includes("tiktok");
}

function isApprovedForPublication(campaign) {
  return PUBLISHABLE_STATUSES.has(campaign.status);
}

function verticalStoragePath(campaign) {
  return String(campaign.metadata?.vertical_storage_path || "").trim();
}

function exportableStoragePath(campaign) {
  return verticalStoragePath(campaign) || String(campaign.storage_path || "");
}

function canExportVertical(campaign) {
  return isApprovedForPublication(campaign) && Boolean(verticalStoragePath(campaign));
}

function canExportTikTok(campaign) {
  return isApprovedForPublication(campaign) && isTikTokCampaign(campaign);
}

function canRequestPublication(campaign) {
  return isApprovedForPublication(campaign) && !isTikTokCampaign(campaign);
}

function canReviewCampaign(campaign) {
  return campaign.status === EDITORIAL_STATUS;
}

function closeDecisionDialog(value) {
  decisionDialog.classList.add("hidden");
  const resolve = decisionDialogResolver;
  decisionDialogResolver = null;
  decisionDialogInput.value = "";
  decisionDialogError.textContent = "";
  decisionDialogError.classList.add("hidden");
  if (resolve) resolve(value);
}

function openDecisionDialog(action) {
  const rejecting = action === "REJECT";
  decisionDialogTitle.textContent = rejecting ? "Informe o motivo da rejei\u00e7\u00e3o" : "Descreva o ajuste necess\u00e1rio";
  decisionDialogHelp.textContent = rejecting
    ? "Explique por que a campanha foi rejeitada. Esse motivo ficar\u00e1 registrado no hist\u00f3rico."
    : "Descreva o ajuste que dever\u00e1 ser aplicado \u00e0 campanha.";
  decisionDialogInput.placeholder = rejecting ? "Ex.: headline sem rela\u00e7\u00e3o com o tema..." : "Digite o ajuste necess\u00e1rio...";
  decisionDialogConfirm.textContent = rejecting ? "Confirmar rejei\u00e7\u00e3o" : "Enviar ajuste";
  decisionDialog.classList.remove("hidden");
  window.setTimeout(() => decisionDialogInput.focus(), 0);
  return new Promise((resolve) => {
    decisionDialogResolver = resolve;
  });
}

function wait(milliseconds) {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
}

async function refreshAfterEditorialDecision() {
  state.pendingCampaigns = null;
  await refreshData({ forceCampaigns: true });
}

async function waitForEditorialCommand(commandId, action) {
  const successMessages = {
    APPROVE: "Campanha aprovada com sucesso.",
    REJECT: "Campanha rejeitada com sucesso.",
    REQUEST_REVISION: "Solicita??o de ajuste enviada para processamento.",
  };
  for (let attempt = 0; attempt < 40; attempt += 1) {
    await wait(1500);
    const { data, error } = await state.supabase
      .from("mkt_campaign_commands")
      .select("id,status,result")
      .eq("id", commandId)
      .single();
    if (error) throw error;
    if (data.status === "SUCCEEDED") {
      if (action === "APPROVE" && statusFilter.value === EDITORIAL_STATUS) {
        statusFilter.value = "";
      }
      await refreshAfterEditorialDecision();
      showMessage(successMessages[action] || "Decis?o conclu?da com sucesso.", "success");
      return true;
    }
    if (data.status === "FAILED") {
      throw new Error(data.result?.error || "O worker n?o conseguiu concluir a decis?o.");
    }
  }
  showMessage(
    "Decis?o registrada e ainda em processamento. O status ser? atualizado automaticamente.",
    "success",
  );
  return false;
}

async function requestEditorialDecision(campaign, action, button) {
  if (!canReviewCampaign(campaign)) {
    showMessage("Esta campanha não aguarda decisão editorial.", "error");
    return;
  }
  let feedback = "";
  if (action === "REQUEST_REVISION" || action === "REJECT") {
    const promptLabel = action === "REJECT"
      ? "Informe o motivo da rejeição:"
      : "Descreva o ajuste necessário:";
    feedback = window.prompt(promptLabel, "")?.trim() || "";
    if (!feedback) {
      showMessage("Informe o motivo da decisão.", "error");
      return;
    }
  }
  const labels = {
    APPROVE: "aprovar",
    REJECT: "rejeitar",
    REQUEST_REVISION: "solicitar ajuste para",
  };
  if (!window.confirm(`Confirma ${labels[action]} a campanha ${campaign.campaign_id}?`)) {
    return;
  }
  button.disabled = true;
  try {
    const { data: userData, error: userError } = await state.supabase.auth.getUser();
    if (userError || !userData?.user?.id) {
      throw userError || new Error("Sessão autenticada não encontrada.");
    }
    const { data: command, error } = await state.supabase
      .from("mkt_campaign_commands")
      .insert({
        campaign_id: campaign.campaign_id,
        action,
        requested_by: userData.user.id,
        payload: {
          confirmed: true,
          confirmed_at: new Date().toISOString(),
          version: campaign.version,
          feedback,
        },
      })
      .select("id")
      .single();
    if (error || !command?.id) {
      throw new Error("J? existe uma decis?o pendente ou a campanha n?o est? acess?vel.");
    }
    showMessage("Aprova\u00e7\u00e3o enviada. Confirmando o novo status...", "success");
    await waitForEditorialCommand(command.id, action);
  } catch (error) {
    showMessage(errorText(error, "Não foi possível registrar a decisão."), "error");
  } finally {
    button.disabled = false;
  }
}

async function exportTikTokAsset(campaign, button) {
  button.disabled = true;
  try {
    const storagePath = exportableStoragePath(campaign);
    if (!storagePath) {
      showMessage("Esta campanha ainda n\u00e3o tem arquivo para exportar.", "error");
      return;
    }
    const { data, error } = await state.supabase.storage
      .from(campaign.storage_bucket || "mkt-campaign-assets")
      .createSignedUrl(storagePath, 300);
    if (error || !data?.signedUrl) {
      throw new Error("N\u00e3o foi poss\u00edvel gerar o link de exporta\u00e7\u00e3o.");
    }
    const url = new URL(data.signedUrl);
    if (url.protocol !== "https:") {
      throw new Error("URL de exporta\u00e7\u00e3o insegura.");
    }
    const link = document.createElement("a");
    link.href = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.click();
  } catch (error) {
    showMessage(errorText(error, "N\u00e3o foi poss\u00edvel exportar a campanha."), "error");
  } finally {
    button.disabled = false;
  }
}

async function requestPublication(campaign, button) {
  if (!canRequestPublication(campaign)) {
    showMessage("Esta campanha não pode ser publicada automaticamente.", "error");
    return;
  }
  const republish = campaign.status === "PUBLICADA";
  const confirmed = window.confirm(
    republish
      ? `Confirma a republicação da campanha ${campaign.campaign_id} no Instagram?`
      : `Confirma a publicação da campanha ${campaign.campaign_id} no Instagram?`,
  );
  if (!confirmed) return;
  button.disabled = true;
  try {
    const { data: userData, error: userError } = await state.supabase.auth.getUser();
    if (userError || !userData?.user?.id) {
      throw userError || new Error("Sessão autenticada não encontrada.");
    }
    const { error } = await state.supabase.from("mkt_campaign_commands").insert({
      campaign_id: campaign.campaign_id,
      action: "PUBLISH",
      requested_by: userData.user.id,
      payload: { confirmed: true, confirmed_at: new Date().toISOString() },
    });
    if (error) {
      throw new Error("Já existe um comando pendente ou a campanha não está acessível.");
    }
    showMessage("Comando criado. O Linux processará a publicação.", "success");
    await refreshData();
  } catch (error) {
    showMessage(errorText(error, "Não foi possível criar o comando."), "error");
  } finally {
    button.disabled = false;
  }
}

function campaignRenderSignature(campaigns) {
  return JSON.stringify(
    campaigns.map((campaign) => [
      campaign.campaign_id,
      campaign.status,
      campaign.version,
      campaign.atualizado_em,
      campaign.storage_path,
      campaign.aprovado_por,
      campaign.metadata?.headline,
      campaign.metadata?.revisao,
      campaign.metadata?.qa?.overall_score,
      campaign.metadata?.media_generation?.mode,
      campaign.metadata?.media_generation?.fallback_reason,
      campaign.metadata?.vertical_storage_path,
    ]),
  );
}

function hasEngagedCampaignVideo() {
  return Array.from(campaignList.querySelectorAll("video")).some(
    (video) => Number(video.currentTime) > 0 && !video.ended,
  );
}

function renderCampaignsIfChanged(campaigns, { force = false } = {}) {
  const signature = campaignRenderSignature(campaigns);
  if (!force && signature === state.campaignSignature) return false;
  if (!force && hasEngagedCampaignVideo()) {
    state.pendingCampaigns = { campaigns, signature };
    return false;
  }
  renderCampaigns(campaigns);
  state.campaignSignature = signature;
  state.pendingCampaigns = null;
  return true;
}

function flushPendingCampaigns() {
  if (!state.pendingCampaigns || hasEngagedCampaignVideo()) return;
  const { campaigns, signature } = state.pendingCampaigns;
  renderCampaigns(campaigns);
  state.campaignSignature = signature;
  state.pendingCampaigns = null;
}

function renderCampaigns(campaigns) {
  campaignList.replaceChildren();
  emptyState.classList.toggle("hidden", campaigns.length > 0);
  for (const campaign of campaigns) {
    const card = document.querySelector("#campaign-template").content.cloneNode(true);
    card.querySelector(".campaign-id").textContent = campaign.campaign_id;
    card.querySelector(".campaign-title").textContent =
      campaign.metadata?.headline || campaign.golpe || "Campanha Guardian AI";
    card.querySelector(".campaign-copy").textContent =
      campaign.legenda || campaign.roteiro || "Sem legenda registrada.";
    const status = card.querySelector(".status-pill");
    status.textContent = campaignStatusText(campaign.status);
    status.classList.add(`status-${String(campaign.status).toLowerCase()}`);
    const meta = card.querySelector(".campaign-meta");
    addMetaItem(meta, "Público", campaign.publico);
    addMetaItem(meta, "Canal", campaign.canal);
    addMetaItem(meta, "Mídia", campaign.midia);
    addMetaItem(meta, "Atualizada", formatDate(campaign.atualizado_em));
    card.querySelector(".campaign-script").textContent =
      campaign.roteiro || "Roteiro não registrado.";
    const qa = campaign.metadata?.qa || {};
    const qaText = qa.multimodal_passed === true
      ? `QA multimodal aprovada${qa.overall_score ? ` · nota ${qa.overall_score}/10` : ""}`
      : "QA multimodal pendente ou não aprovada";
    card.querySelector(".campaign-qa").textContent = qaText;

    const mediaGeneration = campaign.metadata?.media_generation || {};
    const mediaStatus = card.querySelector(".campaign-media-status");
    if (mediaGeneration.mode === "static_fallback") {
      mediaStatus.textContent = `V\u00eddeo em fallback est\u00e1tico: ${mediaGeneration.fallback_reason || "movimento Kling indispon\u00edvel."}`;
      mediaStatus.classList.add("media-warning");
    } else if (mediaGeneration.mode === "kling_native") {
      mediaStatus.textContent = "Vídeo animado gerado pelo Kling.";
    } else if (campaign.metadata?.vertical_available || verticalStoragePath(campaign)) {
      mediaStatus.textContent = "Feed 1:1 pronto. Vertical 9:16 disponível para Reels/TikTok.";
    } else {
      mediaStatus.textContent = "";
    }

    const editorialActions = card.querySelector(".editorial-actions");
    editorialActions.classList.toggle("hidden", !canReviewCampaign(campaign));
    const approveButton = card.querySelector(".approve-button");
    const revisionButton = card.querySelector(".revision-button");
    const rejectButton = card.querySelector(".reject-button");
    approveButton.addEventListener("click", () =>
      void requestEditorialDecision(campaign, "APPROVE", approveButton)
    );
    revisionButton.addEventListener("click", () =>
      void requestEditorialDecision(campaign, "REQUEST_REVISION", revisionButton)
    );
    rejectButton.addEventListener("click", () =>
      void requestEditorialDecision(campaign, "REJECT", rejectButton)
    );

    const button = card.querySelector(".publish-button");
    const exportVerticalButton = card.querySelector(".export-vertical-button");
    const showPublish = canRequestPublication(campaign) || canExportTikTok(campaign);
    button.classList.toggle("hidden", !showPublish);
    if (canExportTikTok(campaign)) {
      button.textContent = "Exportar para publicacao manual no TikTok";
      button.disabled = false;
      button.addEventListener("click", () => void exportTikTokAsset(campaign, button));
    } else if (canRequestPublication(campaign)) {
      button.textContent = (
        campaign.status === "PUBLICADA"
          ? "Republicar no Instagram"
          : "Publicar agora no Instagram"
      );
      button.addEventListener("click", () => void requestPublication(campaign, button));
      button.disabled = false;
    } else {
      button.disabled = true;
    }
    const showVerticalExport = canExportVertical(campaign);
    exportVerticalButton.classList.toggle("hidden", !showVerticalExport);
    if (showVerticalExport) {
      exportVerticalButton.textContent = " Exportar 9:16 Reels/TikTok\;
 exportVerticalButton.disabled = false;
      exportVerticalButton.addEventListener("click", () => void exportTikTokAsset(campaign, exportVerticalButton));
    }
    const assetFrame = card.querySelector(".asset-frame");
    campaignList.append(card);
    void createPreview(assetFrame, campaign)
      .then(() => undefined)
      .catch(() => {
        assetFrame.replaceChildren();
        const placeholder = document.createElement("p");
        placeholder.className = "asset-placeholder";
        placeholder.textContent = "N\u00e3o foi poss\u00edvel carregar a pr\u00e9via.";
        assetFrame.append(placeholder);
      });
  }
}

function renderCommands(commands) {
  commandList.replaceChildren();
  if (!commands.length) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.textContent = "Nenhum comando registrado.";
    commandList.append(empty);
    return;
  }
  for (const command of commands) {
    const row = document.createElement("div");
    row.className = "command-row";
    const id = document.createElement("span");
    id.className = "command-id";
    id.textContent = `${command.campaign_id} · ${command.action}`;
    const status = document.createElement("span");
    status.className = "status-pill";
    status.textContent = command.status;
    const date = document.createElement("time");
    date.className = "command-id";
    date.textContent = formatDate(command.completed_at || command.created_at);
    row.append(id, status, date);
    commandList.append(row);
  }
}

async function refreshData({ forceCampaigns = false } = {}) {
  if (!state.supabase || !state.session) return;
  if (state.refreshInFlight && !forceCampaigns) return;
  state.refreshInFlight = true;
  const tasks = [
    loadCreationRequests()
      .then((requests) => {
        renderCreationRequests(requests);
        showPanelMessage("creation-queue-message", "", "");
      })
      .catch((error) => {
        showPanelMessage(
          "creation-queue-message",
          errorText(error, "N\u00e3o foi poss\u00edvel atualizar o acompanhamento das solicita\u00e7\u00f5es."),
          "error",
        );
      }),
    loadCampaigns()
      .then((campaigns) => {
        renderCampaignsIfChanged(campaigns, { force: forceCampaigns });
      })
      .catch((error) => {
        showMessage(errorText(error, "N\u00e3o foi poss\u00edvel carregar as campanhas."), "error");
      }),
    loadCommands()
      .then(renderCommands)
      .catch((error) => {
        showMessage(errorText(error, "N\u00e3o foi poss\u00edvel carregar os comandos."), "error");
      }),
  ];
  try {
    await Promise.allSettled(tasks);
  } finally {
    state.refreshInFlight = false;
  }
}

function startRefresh() {
  stopRefresh();
  void refreshData({ forceCampaigns: true });
  state.refreshTimer = window.setInterval(() => void refreshData(), 5000);
}

function stopRefresh() {
  if (state.refreshTimer) window.clearInterval(state.refreshTimer);
  state.refreshTimer = null;
}

document.querySelector("#config-form").addEventListener("submit", (event) => {
  void connectSupabase(event);
});
document.querySelector("#login-form").addEventListener("submit", (event) => {
  void signIn(event);
});
logoutButton.addEventListener("click", () => void signOut());
resetConfigButton.addEventListener("click", resetConfiguration);
forgotPasswordButton.addEventListener("click", () => void requestPasswordReset());
document.querySelector("#refresh-button").addEventListener("click", () =>
  void refreshData({ forceCampaigns: true }),
);
statusFilter.addEventListener("change", () =>
  void refreshData({ forceCampaigns: true }),
);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && state.session) void refreshData();
});
creationForm.addEventListener("submit", (event) => void requestCampaignCreation(event));
passwordResetForm.addEventListener("submit", (event) => void updatePassword(event));
decisionDialogCancel.addEventListener("click", () => closeDecisionDialog(null));
decisionDialogConfirm.addEventListener("click", () => {
  const value = decisionDialogInput.value.trim();
  if (!value) {
    decisionDialogError.textContent = "Informe o motivo antes de confirmar.";
    decisionDialogError.classList.remove("hidden");
    decisionDialogInput.focus();
    return;
  }
  closeDecisionDialog(value);
});
decisionDialogInput.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeDecisionDialog(null);
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    decisionDialogConfirm.click();
  }
});
decisionDialog.addEventListener("click", (event) => {
  if (event.target === decisionDialog) closeDecisionDialog(null);
});

const runtimeConfig = window.GUARDIAN_CONFIG || {};
const configuredUrl = String(runtimeConfig.supabaseUrl || "").trim();
const configuredKey = String(runtimeConfig.publishableKey || "").trim();
if (validateSupabaseUrl(configuredUrl) && !validatePublishableKey(configuredKey)) {
  document.querySelector("#supabase-url").value = configuredUrl;
  document.querySelector("#publishable-key").value = configuredKey;
  initializeSupabase(configuredUrl, configuredKey);
} else {
  setAuthenticatedView(null);
}
