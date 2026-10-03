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

    def test_aprovacao_forca_recarregamento_e_nao_esconde_campanha(self):
        self.assertIn("state.pendingCampaigns = null;", self.source)
        self.assertIn("await refreshData({ forceCampaigns: true });", self.source)
        self.assertIn("if (state.refreshInFlight && !forceCampaigns) return;", self.source)
        self.assertIn(
            'if (action === "APPROVE" && statusFilter.value === EDITORIAL_STATUS)',
            self.source,
        )


if __name__ == "__main__":
    unittest.main()
