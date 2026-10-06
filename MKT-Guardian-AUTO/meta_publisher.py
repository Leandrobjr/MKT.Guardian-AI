"""
Meta Publisher — Guardian AI
Postagem no Instagram via Meta Graph API v21.0 (Reels e imagens).
"""

import os
import time

import requests

from env_loader import load_project_env

load_project_env()

GRAPH_BASE = "https://graph.facebook.com/v21.0"
RUPLOAD_BASE = "https://rupload.facebook.com/ig-api-upload/v21.0"
ALLOWED_ASSET_EXTENSIONS = {".mp4", ".jpg", ".jpeg", ".png"}
DEFAULT_MAX_UPLOAD_BYTES = 1024 * 1024 * 1024


class MetaPublisher:
    def __init__(self):
        self.token = os.getenv("META_ACCESS_TOKEN")
        self.ig_user = os.getenv("META_IG_USER_ID")
        self.imgbb_key = os.getenv("IMGBB_API_KEY")

        if not self.token or not self.ig_user:
            raise EnvironmentError(
                "META_ACCESS_TOKEN e META_IG_USER_ID precisam estar no .env"
            )

    def _inspectors(self) -> list[str]:
        app_id = os.getenv("META_APP_ID", "").strip()
        app_secret = os.getenv("META_APP_SECRET", "").strip()
        inspectors: list[str] = []
        if app_id and app_secret:
            inspectors.append(f"{app_id}|{app_secret}")
        inspectors.append(self.token)
        return inspectors

    def _debug_token_data(self) -> dict:
        """Inspeciona o user token. APP_SECRET stale nao invalida o token."""
        last_error = ""
        for inspector in self._inspectors():
            response = requests.get(
                f"{GRAPH_BASE}/debug_token",
                params={"input_token": self.token, "access_token": inspector},
                timeout=15,
            )
            body = response.json()
            data = body.get("data") or {}
            if data:
                return data
            last_error = (body.get("error") or {}).get("message") or response.text
        raise RuntimeError(last_error or "debug_token sem dados")

    def verificar_token(self) -> dict | None:
        """Retorna None se OK; senão dict com ok=False e mensagem legível."""
        try:
            data = self._debug_token_data()
            if not data.get("is_valid"):
                return {
                    "ok": False,
                    "erro": (
                        "META_ACCESS_TOKEN expirado ou inválido. "
                        "No Linux: python3 meta_token_check.py"
                    ),
                }
            exp = data.get("expires_at") or 0
            if exp and exp < time.time():
                return {
                    "ok": False,
                    "erro": (
                        "META_ACCESS_TOKEN expirado. "
                        "Renove (long-lived 60 dias) e atualize o .env no Linux."
                    ),
                }
            if exp:
                dias = (exp - time.time()) / 86400
                if dias < 30:
                    return {
                        "ok": False,
                        "erro": (
                            f"Token expira em ~{dias:.1f} dias — não é long-lived (60d). "
                            "Cole um token long-lived novo e alinhe os arquivos .env."
                        ),
                    }
            scopes = set(data.get("scopes") or [])
            needed = {"instagram_basic", "instagram_content_publish"}
            if not needed.issubset(scopes):
                falta = ", ".join(sorted(needed - scopes))
                return {
                    "ok": False,
                    "erro": f"Token sem permissões Instagram: {falta}",
                }
        except Exception as exc:
            return {
                "ok": False,
                "erro": f"Não foi possível validar o token Meta: {exc}",
            }
        return None

    def verificar_conta_profissional(self) -> dict | None:
        """Confirma conta profissional pelo endpoint IG User compatível com v21."""
        try:
            response = requests.get(
                f"{GRAPH_BASE}/{self.ig_user}",
                params={
                    "fields": "id,username",
                    "access_token": self.token,
                },
                timeout=15,
            )
            if not response.ok:
                return {
                    "ok": False,
                    "erro": f"Conta Instagram inválida ou inacessível: {self._meta_error(response)}",
                }
            data = response.json()
            if str(data.get("id") or "") != str(self.ig_user):
                return {
                    "ok": False,
                    "erro": "META_IG_USER_ID não corresponde à conta retornada pela Meta.",
                }
            if not data.get("username"):
                return {
                    "ok": False,
                    "erro": (
                        "A conta Instagram não retornou username. "
                        "Confirme que é Business ou Creator."
                    ),
                }
        except Exception as exc:
            return {
                "ok": False,
                "erro": f"Não foi possível validar a conta Instagram: {exc}",
            }
        return None

    def preflight(self) -> dict:
        """Valida token, permissões e conta antes de qualquer upload."""
        token_error = self.verificar_token()
        if token_error:
            return token_error
        account_error = self.verificar_conta_profissional()
        if account_error:
            return account_error
        return {"ok": True}

    @staticmethod
    def _validate_asset_path(asset_path: str) -> str | None:
        if not isinstance(asset_path, str) or not asset_path.strip():
            return "Asset vazio."
        normalized = os.path.abspath(asset_path)
        extension = os.path.splitext(normalized)[1].lower()
        if extension not in ALLOWED_ASSET_EXTENSIONS:
            return "Extensão de asset não permitida."
        if not os.path.isfile(normalized):
            return "Asset não encontrado."
        max_size = int(os.getenv("META_MAX_UPLOAD_BYTES", DEFAULT_MAX_UPLOAD_BYTES))
        if os.path.getsize(normalized) > max_size:
            return "Asset excede o tamanho máximo configurado."
        return None

    @staticmethod
    def _meta_error(response: requests.Response) -> str:
        try:
            body = response.json()
            err = body.get("error", {})
            msg = err.get("message", response.text)
            code = err.get("code")
            sub = err.get("error_subcode")
            user = err.get("error_user_msg")
            detail = f"{response.status_code} — {msg}"
            if code is not None:
                detail += f" (code={code}"
                if sub is not None:
                    detail += f", subcode={sub}"
                detail += ")"
            if user:
                detail += f" — {user}"
            return detail
        except Exception:
            return f"{response.status_code} — {response.text[:300]}"

    def _upload_para_imgbb(self, caminho_imagem: str) -> str | None:
        if not self.imgbb_key:
            print("❌ [ImgBB] IMGBB_API_KEY não configurada.")
            return None
        try:
            with open(caminho_imagem, "rb") as f:
                r = requests.post(
                    "https://api.imgbb.com/1/upload",
                    params={"key": self.imgbb_key},
                    files={"image": f},
                    timeout=60,
                )
            r.raise_for_status()
            url = r.json()["data"]["url"]
            print(f"✅ [ImgBB] Imagem hospedada: {url}")
            return url
        except Exception as e:
            print(f"❌ [ImgBB] Falha: {e}")
            return None

    def _upload_video_resumable(self, caminho_video: str, caption: str) -> str | None:
        """Upload local via protocolo resumável (Instagram Graph API)."""
        tamanho = os.path.getsize(caminho_video)
        print(f"📤 [Meta] Upload vídeo ({tamanho // 1024} KB)...")

        try:
            r = requests.post(
                f"{GRAPH_BASE}/{self.ig_user}/media",
                data={
                    "upload_type": "resumable",
                    "media_type": "REELS",
                    "caption": caption[:2200],
                    "share_to_feed": "true",
                    "access_token": self.token,
                },
                timeout=30,
            )
            if not r.ok:
                print(f"❌ [Meta] Falha init container: {self._meta_error(r)}")
                return None
            container_id = r.json().get("id")
            if not container_id:
                print(f"❌ [Meta] Resposta sem container id: {r.text[:300]}")
                return None
            print(f"📦 [Meta] Container criado: {container_id}")
        except Exception as e:
            print(f"❌ [Meta] Falha init upload: {e}")
            return None

        upload_url = f"{RUPLOAD_BASE}/{container_id}"
        try:
            with open(caminho_video, "rb") as f:
                up = requests.post(
                    upload_url,
                    headers={
                        "Authorization": f"OAuth {self.token}",
                        "offset": "0",
                        "file_size": str(tamanho),
                    },
                    data=f,
                    timeout=300,
                )
            if not up.ok:
                print(f"❌ [Meta] Falha transferência: {self._meta_error(up)}")
                return None
            print("✅ [Meta] Vídeo transferido para servidores Meta.")
        except Exception as e:
            print(f"❌ [Meta] Falha transferência: {e}")
            return None

        return container_id

    def _aguardar_container(self, container_id: str) -> dict | None:
        for tentativa in range(24):
            if tentativa:
                time.sleep(10)
            try:
                status_r = requests.get(
                    f"{GRAPH_BASE}/{container_id}",
                    params={
                        "fields": "status_code",
                        "access_token": self.token,
                    },
                    timeout=15,
                )
                if not status_r.ok:
                    continue
                payload = status_r.json()
                status_code = payload.get("status_code", "")
                if status_code == "FINISHED":
                    return None
                if status_code in ("ERROR", "EXPIRED"):
                    return {"ok": False, "erro": payload}
                if tentativa == 0:
                    print("⏳ [Meta] Processando mídia...")
            except Exception:
                pass
        return {"ok": False, "erro": "Timeout aguardando processamento da mídia."}

    def _publicar_container(self, container_id: str, retries: int = 3) -> dict:
        """Publica container com retry em erros transitórios (500/code=1)."""
        last_err = "Falha desconhecida."
        for tentativa in range(retries):
            if tentativa:
                espera = 8 * tentativa
                print(f"🔁 [Meta] Retry publicação ({tentativa + 1}/{retries}) em {espera}s...")
                time.sleep(espera)
            try:
                r = requests.post(
                    f"{GRAPH_BASE}/{self.ig_user}/media_publish",
                    data={"creation_id": container_id, "access_token": self.token},
                    timeout=30,
                )
                if r.ok:
                    post_id = r.json().get("id")
                    return {"ok": True, "post_id": post_id}
                last_err = self._meta_error(r)
                if r.status_code not in (500, 502, 503, 504) and not last_err.startswith("500"):
                    break
            except Exception as e:
                last_err = str(e)
        return {"ok": False, "erro": last_err}

    @staticmethod
    def _validate_qa_evidence(qa_evidence: dict | None) -> str:
        if not isinstance(qa_evidence, dict) or qa_evidence.get("multimodal_passed") is not True:
            return "QA multimodal obrigatória não aprovada para publicação."
        return ""

    def postar_reel(
        self,
        caminho_video: str,
        caption: str,
        *,
        qa_evidence: dict | None = None,
    ) -> dict:
        asset_error = self._validate_asset_path(caminho_video)
        if asset_error or not caminho_video.lower().endswith(".mp4"):
            return {"ok": False, "erro": asset_error or "Asset de vídeo inválido."}
        qa_error = self._validate_qa_evidence(qa_evidence)
        if qa_error:
            return {"ok": False, "erro": qa_error}
        preflight = self.preflight()
        if not preflight.get("ok"):
            print(f"❌ [Meta] {preflight.get('erro', 'Preflight falhou.')}")
            return preflight

        container_id = self._upload_video_resumable(caminho_video, caption)
        if not container_id:
            return {"ok": False, "erro": "Falha no upload do vídeo."}

        erro = self._aguardar_container(container_id)
        if erro:
            return erro

        resultado = self._publicar_container(container_id)
        if resultado.get("ok"):
            print(f"✅ [Meta] Reel publicado! ID: {resultado.get('post_id')}")
        return resultado

    def postar_imagem(
        self,
        caminho_imagem: str,
        caption: str,
        *,
        qa_evidence: dict | None = None,
    ) -> dict:
        asset_error = self._validate_asset_path(caminho_imagem)
        if asset_error or caminho_imagem.lower().endswith(".mp4"):
            return {"ok": False, "erro": asset_error or "Asset de imagem inválido."}
        qa_error = self._validate_qa_evidence(qa_evidence)
        if qa_error:
            return {"ok": False, "erro": qa_error}
        preflight = self.preflight()
        if not preflight.get("ok"):
            print(f"❌ [Meta] {preflight.get('erro', 'Preflight falhou.')}")
            return preflight
        image_url = self._upload_para_imgbb(caminho_imagem)
        if not image_url:
            return {"ok": False, "erro": "Falha ImgBB."}

        try:
            r = requests.post(
                f"{GRAPH_BASE}/{self.ig_user}/media",
                data={
                    "image_url": image_url,
                    "caption": caption[:2200],
                    "access_token": self.token,
                },
                timeout=30,
            )
            if not r.ok:
                return {"ok": False, "erro": self._meta_error(r)}
            container_id = r.json().get("id")
            resultado = self._publicar_container(container_id)
            if resultado.get("ok"):
                print(f"✅ [Meta] Imagem publicada! ID: {resultado.get('post_id')}")
            return resultado
        except Exception as e:
            return {"ok": False, "erro": str(e)}

    def postar_asset(
        self,
        asset_path: str,
        caption: str,
        *,
        qa_evidence: dict | None = None,
    ) -> dict:
        asset_error = self._validate_asset_path(asset_path)
        if asset_error:
            return {"ok": False, "erro": asset_error}
        if asset_path.lower().endswith(".mp4"):
            return self.postar_reel(asset_path, caption, qa_evidence=qa_evidence)
        return self.postar_imagem(asset_path, caption, qa_evidence=qa_evidence)
