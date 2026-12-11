import time
import urllib.request

serial = None
list_ports = None
SERIAL_IMPORT_ERROR = None

try:
    import serial as _serial
    if not hasattr(_serial, "Serial"):
        SERIAL_IMPORT_ERROR = (
            "O módulo 'serial' importado não é o pyserial "
            f"(arquivo: {getattr(_serial, '__file__', '?')}). "
            "Rode: pip uninstall serial pyserial -y  e depois  pip install pyserial. "
            "Se houver um serial.py na pasta do projeto, renomeie-o."
        )
    else:
        serial = _serial
        try:
            from serial.tools import list_ports
        except Exception:
            list_ports = None
except ImportError:
    SERIAL_IMPORT_ERROR = "pyserial não instalado. Rode: pip install pyserial"


class RobotController:
    """
    Comunicação com o Arduino na porta serial (padrão COM12).
    Envia comandos como 'PICK1\\n' ou 'PICK2\\n' e aguarda 'DONE'.
    """

    def __init__(self, mode="serial", port="COM12", baudrate=115200,
                 base_url="http://192.168.4.2", timeout=10.0, read_poll_timeout=0.2,
                 debug=True):
        self.mode = mode
        self.port = port
        self.baudrate = baudrate
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.read_poll_timeout = read_poll_timeout
        self.debug = debug
        self.ser = None
        self.is_connected = False

    def _log(self, msg):
        if self.debug:
            print(f"[ROBOT] {msg}", flush=True)

    @staticmethod
    def list_available_ports():
        if list_ports is None:
            return []
        return [f"{p.device} ({p.description})" for p in list_ports.comports()]

    def _read_lines(self, duration):
        lines = []
        buf = b""
        deadline = time.time() + duration
        while time.time() < deadline:
            chunk = self.ser.read(self.ser.in_waiting or 1)
            if chunk:
                buf += chunk
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    line = raw.decode("utf-8", errors="ignore").strip()
                    if line:
                        self._log(f"RX: {line}")
                        lines.append(line)
        return lines

    def _handshake(self, tentativas=3):
        """Envia PING e espera PONG (ou ERR). Se não houver PING/PONG no sketch, não bloqueia."""
        for i in range(1, tentativas + 1):
            self._log(f"Handshake {i}/{tentativas}: TX: PING")
            self.ser.write(b"PING\n")
            for line in self._read_lines(0.8):
                if line == "PONG" or line.startswith("ERR") or line == "DONE":
                    return True
        return False

    def connect(self):
        if self.mode == "serial":
            if SERIAL_IMPORT_ERROR:
                self._log(SERIAL_IMPORT_ERROR)
                self.is_connected = False
                return False, SERIAL_IMPORT_ERROR

            portas = self.list_available_ports()
            self._log(f"Portas disponíveis: {portas if portas else 'nenhuma'}")

            try:
                self.ser = serial.Serial(self.port, self.baudrate, timeout=self.read_poll_timeout)
            except Exception as e:
                self.is_connected = False
                self.ser = None
                dica = f" Portas disponíveis: {', '.join(portas)}." if portas else " Nenhuma porta COM encontrada."
                return False, f"Falha Serial ({self.port}): {e}.{dica}"

            self._log(f"Porta {self.port} aberta. Aguardando reset do Arduino...")
            time.sleep(2.0)
            self.ser.reset_input_buffer()

            if self._handshake():
                self.is_connected = True
                return True, f"Arduino conectado e respondendo em {self.port}."

            # Mantém conectado mesmo se o sketch do Arduino só escuta PICK1/PICK2 sem responder PING
            self.is_connected = True
            return True, f"Porta {self.port} aberta (sem resposta ao PING; pronto para PICK1/PICK2)."
        else:
            try:
                with urllib.request.urlopen(f"{self.base_url}/status", timeout=3.0) as resp:
                    self.is_connected = (resp.status == 200)
                return self.is_connected, "Controlador HTTP online."
            except Exception as e:
                self.is_connected = False
                return False, f"Falha HTTP: {e}"

    def send_pick_type(self, obj_type, wait_for_done=True):
        """Envia 'PICK1\\n' ou 'PICK2\\n' para o Arduino."""
        if obj_type not in (1, 2):
            return False, f"Tipo de objeto inválido: {obj_type}"
        if not self.is_connected:
            return False, "Arduino não conectado."

        command_str = f"PICK{obj_type}"

        if self.mode == "serial":
            try:
                cmd = f"{command_str}\n"
                self.ser.reset_input_buffer()
                self._log(f"TX: {cmd.strip()}")
                self.ser.write(cmd.encode("utf-8"))

                if not wait_for_done:
                    return True, f"Comando {command_str} enviado."

                deadline = time.time() + self.timeout
                buf = b""
                while time.time() < deadline:
                    chunk = self.ser.read(self.ser.in_waiting or 1)
                    if chunk:
                        buf += chunk
                        while b"\n" in buf:
                            line, buf = buf.split(b"\n", 1)
                            line = line.decode("utf-8", errors="ignore").strip()
                            if line:
                                self._log(f"RX: {line}")
                            if line == "DONE":
                                return True, f"{command_str} concluído (DONE)."
                            if line.startswith("ERR"):
                                return False, f"Erro no Arduino ({command_str}): {line}"

                return False, f"Timeout aguardando 'DONE' após {command_str}."
            except Exception as e:
                return False, f"Erro de escrita Serial ({command_str}): {e}"
        else:
            try:
                url = f"{self.base_url}/pick?type={obj_type}"
                self._log(f"GET {url}")
                with urllib.request.urlopen(url, timeout=self.timeout) as resp:
                    body = resp.read().decode("utf-8", errors="ignore").strip()
                    self._log(f"HTTP {resp.status}: {body}")
                    if resp.status == 200 and ("DONE" in body or not wait_for_done):
                        return True, f"{command_str} concluído via HTTP."
                    return False, f"Resposta inesperada: {body}"
            except Exception as e:
                return False, f"Erro HTTP ({command_str}): {e}"

    def send_pick_command(self, x_cm, y_cm):
        """Mantém compatibilidade caso algum código chame PICK,X,Y."""
        if not self.is_connected or self.mode != "serial":
            return False, "Arduino serial não conectado."
        try:
            cmd = f"PICK,{x_cm:.2f},{y_cm:.2f}\n"
            self.ser.reset_input_buffer()
            self._log(f"TX: {cmd.strip()}")
            self.ser.write(cmd.encode("utf-8"))
            return True, "Comando PICK enviado."
        except Exception as e:
            return False, f"Erro de escrita Serial: {e}"

    def close(self):
        if self.ser and self.ser.is_open:
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None
        self.is_connected = False