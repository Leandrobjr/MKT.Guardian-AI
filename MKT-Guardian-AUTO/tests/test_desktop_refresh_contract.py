import os
import unittest


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestDesktopRefreshContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(BASE_DIR, "desktop", "app.js"), encoding="utf-8") as file:
            cls.source = file.read()

    def test_polling_nao_recria_cards_sem_mudanca(self):
        self.assertIn("function campaignRenderSignature", self.source)
        self.assertIn("signature === state.campaignSignature", self.source)
        self.assertIn("renderCampaignsIfChanged(campaigns", self.source)

    def test_video_em_uso_adia_atualizacao_dos_cards(self):
        self.assertIn("function hasEngagedCampaignVideo", self.source)
        self.assertIn("Number(video.currentTime) > 0 && !video.ended", self.source)
        self.assertIn("state.pendingCampaigns = { campaigns, signature }", self.source)
        self.assertIn('media.addEventListener("ended", flushPendingCampaigns)', self.source)

    def test_fila_continua_atualizando_a_cada_cinco_segundos(self):
        self.assertIn("window.setInterval(() => void refreshData(), 5000)", self.source)

    def test_botoes_de_publicacao_por_canal(self):
        self.assertIn("function canExportTikTok", self.source)
        self.assertIn("function exportTikTokAsset", self.source)
        self.assertIn('.order("data_criacao", { ascending: false })', self.source)
        self.assertIn("function isApprovedForPublication", self.source)
        self.assertIn("aprovado_por,data_criacao", self.source)
        self.assertIn("Exportar para publicacao manual no TikTok", self.source)
        self.assertIn("Publicar agora no Instagram", self.source)
        self.assertIn("Republicar no Instagram", self.source)
        self.assertIn('"PUBLICADA"', self.source)
        self.assertNotIn("Ja publicada", self.source)


    def test_enfileirar_geracao_nao_usa_campanha_inexistente(self):
        start = self.source.index("async function requestCampaignCreation")
        end = self.source.index("async function createPreview")
        block = self.source[start:end]
        self.assertNotIn("campaign.status", block)
        self.assertNotIn("campaign.campaign_id", block)
        self.assertIn("mkt_campaign_creation_requests", block)

    def test_aprovacao_forca_recarregamento_e_nao_esconde_campanha(self):
        self.assertIn("state.pendingCampaigns = null;", self.source)
        self.assertIn("await refreshData({ forceCampaigns: true });", self.source)

    def test_preview_usa_video_com_controles_mesmo_quando_path_e_imagem(self):
        self.assertIn("function resolvePlayableStoragePath", self.source)
        self.assertIn('storagePath.replace(/\\.[a-zA-Z0-9]+$/, ".mp4")', self.source)
        self.assertIn("media.controls = true", self.source)
        self.assertIn("media.playsInline = true", self.source)
        self.assertIn("if (state.refreshInFlight && !forceCampaigns) return;", self.source)
        self.assertIn(
            'if (action === "APPROVE" && statusFilter.value === EDITORIAL_STATUS)',
            self.source,
        )

    def test_desktop_exporta_companion_vertical(self):
        self.assertIn("function canExportVertical", self.source)
        self.assertIn("function verticalStoragePath", self.source)
        self.assertIn("export-vertical-button", self.source)


if __name__ == "__main__":
    unittest.main()
