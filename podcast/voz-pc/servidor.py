"""Servidor de voz do CyberJust no PC (OmniVoice na GPU), chamado pelo bot da VM 520 pelo Tailscale.

  GET  /saude              -> {"ok": true, "gpu": "...", "carregado": bool}
  POST /fala {texto, quem} -> audio/wav (24 kHz, mono, 16 bits)

Autenticação: cabeçalho "Authorization: Bearer <token>" (token em token.txt, ao lado deste arquivo).
O modelo só carrega no primeiro pedido e sai da placa depois de OCIOSO_S sem uso, para liberar a GPU.
Variáveis: VOZ_ENDERECO (padrão 100.85.231.76), VOZ_PORTA (8765), VOZ_OCIOSO_S (600). Precisa de USE_HUB_KERNELS=0.
"""
import gc
import hmac
import io
import json
import logging
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("USE_HUB_KERNELS", "0")  # os kernels do Hub exigem Triton, que não existe no Windows
os.environ.setdefault("HF_HOME", str(Path(__file__).parent / "hf"))  # modelo já baixado em D:\n3x-voz\hf

import numpy as np
import soundfile as sf
import torch
from omnivoice.models.omnivoice import OmniVoice

AQUI = Path(__file__).parent
TOKEN = (AQUI / "token.txt").read_text(encoding="utf-8").strip()
OCIOSO_S = int(os.environ.get("VOZ_OCIOSO_S", "600"))
LIMITE_TEXTO = 1500
VOZES = json.loads((AQUI / "vozes.json").read_text(encoding="utf-8"))  # quem -> {"ref": arquivo, "texto": transcrição}

logging.basicConfig(filename=AQUI / "servidor.log", level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("voz")

trava = threading.Lock()
estado = {"modelo": None, "ultimo": 0.0}


def limpo(texto):
    # Tags de emoção da ElevenLabs ([serious], [curious]...) seriam lidas em voz alta.
    return re.sub(r"\s{2,}", " ", re.sub(r"\[[^\]]*\]", "", texto)).replace("!!", "!").strip()


def modelo():
    if estado["modelo"] is None:
        t = time.time()
        estado["modelo"] = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cuda:0", dtype=torch.float16,
                                                     use_kernels=False)
        log.info("modelo carregado em %.0f s", time.time() - t)
    return estado["modelo"]


def vigia_ocioso():
    while True:
        time.sleep(30)
        with trava:
            if estado["modelo"] is not None and time.time() - estado["ultimo"] > OCIOSO_S:
                estado["modelo"] = None
                gc.collect()
                torch.cuda.empty_cache()
                log.info("modelo descarregado (ocioso)")


def gerar(texto, quem):
    voz = VOZES[quem]
    with trava:
        m = modelo()
        t = time.time()
        audio = m.generate(text=texto, language="Portuguese", ref_audio=str(AQUI / voz["ref"]), ref_text=voz["texto"])[0]
        estado["ultimo"] = time.time()
        audio = np.asarray(audio, dtype=np.float32).squeeze()
        log.info("%s %d car -> %.1f s em %.1f s", quem, len(texto), len(audio) / m.sampling_rate, time.time() - t)
        buf = io.BytesIO()
        sf.write(buf, audio, m.sampling_rate, format="WAV", subtype="PCM_16")
        return buf.getvalue()


class Pedido(BaseHTTPRequestHandler):
    def _autorizado(self):
        dado = self.headers.get("Authorization", "")
        return hmac.compare_digest(dado.encode(), f"Bearer {TOKEN}".encode())

    def _json(self, codigo, corpo):
        dados = json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        if not self._autorizado():
            return self._json(401, {"erro": "token"})
        if self.path != "/saude":
            return self._json(404, {"erro": "rota"})
        self._json(200, {"ok": True, "gpu": torch.cuda.get_device_name(0), "carregado": estado["modelo"] is not None,
                         "vozes": sorted(VOZES)})

    def do_POST(self):
        if not self._autorizado():
            return self._json(401, {"erro": "token"})
        if self.path != "/fala":
            return self._json(404, {"erro": "rota"})
        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
            if tamanho > 64 * 1024:
                return self._json(413, {"erro": "pedido grande demais"})
            corpo = json.loads(self.rfile.read(tamanho))
            texto, quem = limpo(str(corpo["texto"])), str(corpo["quem"])
        except (ValueError, KeyError):
            return self._json(400, {"erro": "esperado JSON com texto e quem"})
        if quem not in VOZES:
            return self._json(400, {"erro": f"voz desconhecida: {quem}"})
        if not texto or len(texto) > LIMITE_TEXTO:
            return self._json(400, {"erro": f"texto vazio ou com mais de {LIMITE_TEXTO} caracteres"})
        try:
            wav = gerar(texto, quem)
        except Exception as e:  # noqa: BLE001 — o bot precisa da causa para avisar no Telegram
            log.exception("falha ao gerar")
            return self._json(500, {"erro": f"{type(e).__name__}: {e}"[:300]})
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(wav)))
        self.end_headers()
        self.wfile.write(wav)

    def log_message(self, formato, *args):
        log.info("%s %s", self.address_string(), formato % args)


def main():
    endereco = os.environ.get("VOZ_ENDERECO", "100.85.231.76")
    porta = int(os.environ.get("VOZ_PORTA", "8765"))
    threading.Thread(target=vigia_ocioso, daemon=True).start()
    # O Tailscale pode subir depois do logon: tenta o bind até o endereço existir.
    while True:
        try:
            servidor = ThreadingHTTPServer((endereco, porta), Pedido)
            break
        except OSError as e:
            log.info("aguardando %s:%d (%s)", endereco, porta, e)
            time.sleep(15)
    log.info("ouvindo em %s:%d", endereco, porta)
    servidor.serve_forever()


if __name__ == "__main__":
    main()
