# Servidor de voz no PC (OmniVoice)

Desde 14/12/2026 o áudio dos episódios sai do OmniVoice na GPU do PC do dono (RTX 2080 SUPER), não da ElevenLabs.
O bot (`MOTOR_TTS=pc`) chama `servidor.py` pelo Tailscale, fala por fala. Um episódio de ~8 min leva ~3 min.
Com o PC desligado, a etapa de áudio falha com aviso no Telegram e o botão "Tentar de novo" refaz quando ele ligar.

Licença: os pesos do OmniVoice são CC-BY-NC (uso não comercial). O dono decidiu usar mesmo assim em 14/12/2026.

## Instalação no PC (Windows, em `D:\n3x-voz`)

1. `uv venv --python 3.12 .venv`, depois
   `uv pip install --python .venv\Scripts\python.exe torch==2.8.0 torchaudio==2.8.0 --index-url https://download.pytorch.org/whl/cu126`
   e `uv pip install --python .venv\Scripts\python.exe omnivoice soundfile`. Sem o pacote `kernels`.
2. Copiar `servidor.py` e `vozes.json` para a pasta, junto com:
   - `ref-samurai.wav` e `ref-sara.wav`: trechos de uma fala só de cada locutor, 24 kHz mono, 7 a 10 s, com a
     transcrição exata em `vozes.json`. Os atuais vêm do episódio dos deepfakes (08/12/2026), tempos 95,45–104,95 s
     e 145,66–152,70 s. Não ficam no Git.
   - `token.txt`: o mesmo valor de `VOZ_PC_TOKEN` do `pcvoz.env` da VM (600). Também fora do Git.
3. Firewall: entrada TCP 8765 só no endereço Tailscale do PC e só do Tailscale da VM 520.
4. Tarefa agendada "N3XUS voz CyberJust": no logon do usuário, `.venv\Scripts\pythonw.exe servidor.py`, pasta
   `D:\n3x-voz`. O modelo carrega no primeiro pedido e sai da placa após 10 min parado. Log em `servidor.log`.

Teste da VM: `curl -H "Authorization: Bearer $VOZ_PC_TOKEN" $VOZ_PC_URL/saude`.
