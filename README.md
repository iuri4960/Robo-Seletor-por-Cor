# 🤖 Robô Seletor por Cor — Visão Computacional + Arduino

Sistema de **separação automática de objetos por cor**: uma câmera observa uma área de trabalho, o software identifica a cor de cada objeto colocado nela e envia um comando serial para o Arduino, que aciona o braço robótico para fazer o *pick* correspondente (`PICK1` ou `PICK2`).

Projeto desenvolvido para a disciplina de **Processamento Digital de Imagens (PDI)**.

---

## ✨ Funcionalidades

- **Mapeamento da área de trabalho por homografia**: 4 marcadores coloridos nos cantos convertem coordenadas de pixel em coordenadas reais (cm).
- **Detecção de 2 classes de objeto por cor** (Objeto 1 → `PICK1`, Objeto 2 → `PICK2`), com calibração por duplo clique no vídeo ou pela paleta de cores.
- **Segmentação robusta** em HSV com tratamento do vermelho (que cruza H=0/180), suavização temporal da máscara e remoção de bordas via filtro Sobel.
- **Separação de objetos encostados** usando transformada de distância (*distance transform*) sobre clusters.
- **Filtro espacial**: só considera objetos dentro do polígono calibrado.
- **Interface gráfica (Tkinter)** guiada em etapas: conexão → calibração da área → calibração dos objetos → monitoramento.
- **Comunicação serial ou HTTP** com o controlador, aguardando a resposta `DONE` antes de liberar o próximo comando.
- **Leitura de câmera em thread separada** (webcam USB ou stream MJPEG, como ESP32-CAM), sempre com o frame mais recente.
- **Modo simulação**: sem Arduino conectado, os comandos são apenas impressos no console.

---

## 🧭 Como funciona

```
┌──────────┐   frames   ┌────────────────┐  objeto + tipo   ┌───────────────┐  PICK1/PICK2  ┌──────────┐
│  Câmera  │ ─────────► │ VisionProcessor│ ───────────────► │ Loop de       │ ────────────► │ Arduino  │
│ (USB/IP) │            │ HSV + Homografia│                 │ monitoramento │ ◄──────────── │ + Braço  │
└──────────┘            └────────────────┘                  └───────────────┘     DONE      └──────────┘
```

1. A câmera captura a área de trabalho (640×480).
2. O `VisionProcessor` segmenta cada cor, encontra os contornos e calcula o centroide de cada objeto (em pixels e em cm).
3. O loop de monitoramento pega o primeiro objeto da lista (ordenada pela coordenada Y no mundo real) e envia `PICK<tipo>` ao Arduino.
4. Um *cooldown* de 2 s e um limite de deslocamento (25 px) evitam disparos repetidos para o mesmo objeto parado.
5. Ao receber `DONE`, os buffers temporais são limpos e o sistema espera o próximo objeto.

---

## 📁 Estrutura do projeto

| Arquivo | Descrição |
|---|---|
| `main.py` | Ponto de entrada. Orquestra câmera, visão, GUI, robô e o loop de monitoramento. |
| `vision.py` | `VisionProcessor`: calibração de cor, homografia pixel→cm e detecção de objetos. |
| `gui.py` | `ApplicationGUI`: interface Tkinter com as etapas de calibração e monitoramento. |
| `robot_client.py` | `RobotController`: comunicação com o Arduino (serial ou HTTP). |
| `teste_cam.py` | Versão de teste só com câmera + visão (sem braço). |

---

## ⚙️ Requisitos

- **Python 3.9+** (testado com CPython 3.9)
- **Windows** (a captura de webcam usa `cv2.CAP_DSHOW`)
- Câmera USB ou câmera IP com stream MJPEG (ex.: ESP32-CAM)
- Arduino (ou ESP32) com o braço robótico e firmware que entenda o protocolo descrito abaixo

### Dependências Python

```bash
pip install opencv-python numpy pyserial
```

> ⚠️ Instale **`pyserial`**, não o pacote `serial`. Se houver conflito:
> ```bash
> pip uninstall serial pyserial -y
> pip install pyserial
> ```
> Também não crie um arquivo chamado `serial.py` na pasta do projeto.

O Tkinter já vem com o Python no Windows.

---

## 🚀 Como usar

```bash
git clone https://github.com/<seu-usuario>/<seu-repositorio>.git
cd <seu-repositorio>
pip install opencv-python numpy pyserial
python main.py
```

### Fluxo na interface

**Etapa 0 — Conexão**
Informe o índice/URL da câmera (ex.: `0`, `1` ou `http://192.168.x.x:81/stream`) e a porta do Arduino (ex.: `COM12`). Clique em **Conectar Câmera e Arduino**.

**Etapa 1 — Mapear a área de trabalho**
1. Dê um **duplo clique** no vídeo sobre um dos marcadores de canto para capturar a cor das âncoras.
2. Clique em **Mapear 4 Pontos**. Os 4 marcadores precisam estar visíveis; o polígono da área aparece desenhado no vídeo.

**Etapa 2 — Calibrar os objetos**
1. Selecione **Objeto 1 (PICK1)** ou **Objeto 2 (PICK2)**.
2. Dê um **duplo clique** sobre o objeto no vídeo (ou use **Paleta** para escolher a cor manualmente).
3. Repita para o outro objeto. Basta calibrar pelo menos um.

**Etapa 3 — Monitoramento**
Clique em **INICIAR MONITORAMENTO**. Ao colocar um objeto na área, o sistema envia `PICK1` ou `PICK2` conforme a cor detectada. Use **PARAR MONITORAMENTO** para pausar e **Reiniciar Calibração** para recomeçar.

Pressione **`q`** nas janelas do OpenCV para encerrar.

---

## 🔌 Protocolo de comunicação

### Serial (padrão)

- **Baudrate:** `115200`
- **Terminador:** `\n`

| Direção | Mensagem | Significado |
|---|---|---|
| PC → Arduino | `PING` | Handshake opcional na conexão |
| Arduino → PC | `PONG` | Resposta ao handshake |
| PC → Arduino | `PICK1` | Pegar/separar objeto da cor 1 |
| PC → Arduino | `PICK2` | Pegar/separar objeto da cor 2 |
| Arduino → PC | `DONE` | Movimento concluído |
| Arduino → PC | `ERR...` | Erro durante o movimento |

Se o firmware não responder ao `PING`, a conexão é mantida mesmo assim. O PC espera até **10 s** por um `DONE` antes de acusar *timeout*.

### HTTP (alternativa)

Se o campo da porta começar com `http`, o controlador é acessado por HTTP:

- `GET /status` — verifica se está online
- `GET /pick?type=1` ou `GET /pick?type=2` — dispara o pick (resposta deve conter `DONE`)

---

## 🔧 Parâmetros úteis

| Onde | Parâmetro | Padrão | Função |
|---|---|---|---|
| `main.py` | `DEFAULT_CAM_SOURCE` | `1` | Câmera inicial |
| `main.py` | `DEFAULT_ARDUINO_PORT` | `"COM3"` | Porta serial inicial |
| `main.py` | `real_width_cm` / `real_height_cm` | `30.0` / `20.0` | Dimensões reais da área entre os marcadores |
| `main.py` | `origin_offset_cm` | `(-15.0, 12.0)` | Posição da origem do sistema de coordenadas em cm |
| `main.py` | `cooldown_sec` | `2.0` | Intervalo mínimo entre comandos |
| `vision.py` | `temporal_alpha` | `0.25` | Peso da suavização temporal das máscaras |
| `vision.py` | `min_noise_area` | `120` | Área mínima (px²) para considerar um objeto |
| `vision.py` | `min_rectangularity` | `0.72` | Abaixo disso o contorno é tratado como cluster de objetos |
| `vision.py` | `dist_peak_ratio` | `0.58` | Sensibilidade da separação por transformada de distância |

---

## 💡 Dicas de calibração

- Use **iluminação uniforme** e evite reflexos fortes sobre os objetos e marcadores.
- Escolha **cores bem distintas** entre Objeto 1, Objeto 2 e as âncoras.
- Os marcadores de canto devem ter área entre ~100 e ~5000 px² na imagem; o sistema usa os 4 maiores encontrados.
- Se a máscara estiver ruidosa ou vazando para outras cores, recalibre clicando no centro do objeto (evite bordas e sombras).
- A janela **"Mascara Processada"** mostra em tempo real o que está sendo segmentado — use-a para validar a calibração.

---

## 🛠️ Solução de problemas

| Problema | Possível causa / solução |
|---|---|
| `Falha Serial (COMx)` | Porta errada ou ocupada (feche o Serial Monitor da IDE do Arduino). O erro lista as portas disponíveis. |
| `pyserial não instalado` / módulo `serial` incorreto | Veja a seção de dependências acima. |
| `Apenas N/4 âncoras encontradas` | Ajuste a iluminação, refaça o duplo clique no marcador ou verifique se os 4 estão visíveis. |
| `Timeout aguardando 'DONE'` | O firmware não está respondendo `DONE` ao final do movimento. |
| Câmera não abre | Teste outro índice (`0`, `1`, `2`) ou confira a URL do stream. |

---

## 🗺️ Possíveis melhorias

- Suporte a mais de 2 classes de objeto
- Envio das coordenadas reais (`PICK,X,Y`) para pick posicional (já existe `send_pick_command` em `robot_client.py`)
- Salvar/carregar calibrações em arquivo
- Detecção por formato além da cor

---
