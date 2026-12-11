import time
import threading
import cv2
import numpy as np
import tkinter as tk
from vision import VisionProcessor
from gui import ApplicationGUI
from robot_client import RobotController


DEFAULT_CAM_SOURCE = 1  # ou "0" / "1" para webcam USB
DEFAULT_ARDUINO_PORT = "COM3"


class CameraStream:
    """Thread de leitura de stream MJPEG ou webcam USB com finalização segura."""

    def __init__(self, source_str):
        self.source_str = source_str
        self.cap = None
        self.latest_frame = None
        self.lock = threading.Lock()
        self.running = False
        self.connected = False
        self.thread = None

    def start(self):
        self.stop()
        source = int(self.source_str) if self.source_str.isdigit() else self.source_str

        if isinstance(source, int):
            self.cap = cv2.VideoCapture(source, cv2.CAP_DSHOW)
            try:
                self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                self.cap.set(cv2.CAP_PROP_FPS, 30)
            except Exception:
                pass
        else:
            params = [
                cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000
            ]
            try:
                self.cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG, params)
            except Exception:
                self.cap = cv2.VideoCapture(source)

        try:
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass

        if not self.cap or not self.cap.isOpened():
            self.connected = False
            if self.cap:
                try:
                    self.cap.release()
                except Exception:
                    pass
                self.cap = None
            return False

        self.running = True
        self.connected = True
        self.thread = threading.Thread(target=self._reader_loop, daemon=True)
        self.thread.start()
        return True

    def _reader_loop(self):
        while self.running:
            cap = self.cap
            if cap is None or not cap.isOpened():
                self.connected = False
                time.sleep(0.5)
                continue
            try:
                ret, frame = cap.read()
            except Exception:
                ret, frame = False, None

            if ret and frame is not None:
                if frame.shape[:2] != (480, 640):
                    frame = cv2.resize(frame, (640, 480))
                with self.lock:
                    self.latest_frame = frame
                    self.connected = True
            else:
                self.connected = False
                time.sleep(0.05)

    def read(self):
        with self.lock:
            if self.latest_frame is None:
                return False, None
            return True, self.latest_frame.copy()

    def stop(self):
        self.running = False
        thread = self.thread
        if thread and thread.is_alive():
            thread.join(timeout=2.5)
        if thread is None or not thread.is_alive():
            if self.cap is not None:
                try:
                    self.cap.release()
                except Exception:
                    pass
                self.cap = None
        else:
            print("[Stream] Aviso: thread de leitura não terminou; cap mantido aberto.")
        self.thread = None
        self.connected = False


class MainApp:
    STATE_CALIBRATE_ANCHORS = 1
    STATE_CALIBRATE_OBJECTS = 2
    STATE_MONITORING = 3

    def __init__(self):
        self.vision = VisionProcessor(
            real_width_cm=30.0,
            real_height_cm=20.0,
            origin_offset_cm=(-15.0, 12.0)
        )

        self.cam_stream = None
        self.robot = None

        self.frame_lock = threading.Lock()
        self.current_frame = None

        self.cv_result_lock = threading.Lock()
        self.cv_display_mask = None
        self.latest_objects = []
        self.objects_lock = threading.Lock()

        self.state = self.STATE_CALIBRATE_ANCHORS
        self.stop_event = threading.Event()
        self._worker_generation = 0
        self._worker_thread = None

        self.cv_running = threading.Event()
        self.cv_thread = None

        self.root = tk.Tk()
        self.gui = ApplicationGUI(
            self.root,
            default_cam_url=DEFAULT_CAM_SOURCE,
            default_arduino_port=DEFAULT_ARDUINO_PORT,
            on_connect_hw_cb=self.connect_hardware,
            on_calibrate_anchors_cb=self.calibrate_workspace,
            on_select_cal_target_cb=self.on_select_cal_target,
            on_pick_object_color_cb=self.set_object_color_hex,
            on_start_monitor_cb=self.start_monitoring,
            on_stop_monitor_cb=self.stop_monitoring,
            on_reset_cb=self.reset_workflow
        )

        cv2.namedWindow("Area de Trabalho")
        cv2.setMouseCallback("Area de Trabalho", self.on_mouse_double_click)
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    # ==================================================================
    # Conexão
    # ==================================================================
    def connect_hardware(self, cam_url, arduino_port):
        self.gui.set_connecting()

        def worker():
            cam_ok, ard_ok, ard_msg = False, False, "erro desconhecido"
            try:
                if self.cam_stream:
                    self.cam_stream.stop()
                    self.cam_stream = None
                if self.robot:
                    self.robot.close()
                    self.robot = None

                # 1) Arduino na COM12 (ou porta informada)
                mode = "http" if arduino_port.startswith("http") else "serial"
                robot = RobotController(
                    mode=mode,
                    port=arduino_port,
                    baudrate=115200,
                    base_url=arduino_port,
                    timeout=10.0
                )
                ard_ok, ard_msg = robot.connect()
                self.robot = robot

                # 2) Câmera
                cam_stream = CameraStream(cam_url)
                cam_ok = cam_stream.start()
                self.cam_stream = cam_stream
            except Exception as e:
                ard_msg = str(e)
                print(f"[Conexão] Erro: {e}")
            finally:
                self.root.after(0, lambda: self._on_connect_done(cam_ok, ard_ok, ard_msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_connect_done(self, cam_ok, ard_ok, ard_msg):
        self.gui.set_hardware_connected(cam_ok, ard_ok)
        if not cam_ok and not ard_ok:
            self.gui.update_status(f"Falha na câmera e no Arduino ({ard_msg}).", is_error=True)
        elif not cam_ok:
            self.gui.update_status("Arduino conectado, mas falhou ao abrir a câmera.", is_error=True)
        elif not ard_ok:
            self.gui.update_status(f"Câmera OK, mas Arduino falhou: {ard_msg}", is_error=True)
        else:
            self.gui.update_status("Câmera e Arduino conectados! Etapa 1: mapeie os 4 cantos.")

        if cam_ok:
            self._start_cv_thread()

    # ==================================================================
    # Thread de visão
    # ==================================================================
    def _start_cv_thread(self):
        if self.cv_thread and self.cv_thread.is_alive():
            return
        self.cv_running.set()
        self.cv_thread = threading.Thread(target=self._cv_worker_loop, daemon=True)
        self.cv_thread.start()

    def _cv_worker_loop(self):
        while self.cv_running.is_set():
            with self.frame_lock:
                frame = self.current_frame.copy() if self.current_frame is not None else None

            if frame is None:
                time.sleep(0.03)
                continue

            state = self.state
            try:
                if state in (self.STATE_CALIBRATE_OBJECTS, self.STATE_MONITORING):
                    objects, mask = self.vision.detect_objects(frame)
                    with self.objects_lock:
                        self.latest_objects = objects
                    with self.cv_result_lock:
                        self.cv_display_mask = mask
                else:
                    mask = self.vision.get_anchor_mask(frame)
                    with self.objects_lock:
                        self.latest_objects = []
                    with self.cv_result_lock:
                        self.cv_display_mask = mask
            except Exception as e:
                print(f"[CV Worker] Erro: {e}")

            time.sleep(0.02)

    # ==================================================================
    # Calibração de âncoras e objetos 1 / 2
    # ==================================================================
    def on_select_cal_target(self, obj_type):
        self.gui.update_status(
            f"Alvo de calibração: Objeto {obj_type} (envia PICK{obj_type}). "
            "Dê duplo clique no vídeo ou use a paleta."
        )

    def on_mouse_double_click(self, event, x, y, flags, param):
        if event != cv2.EVENT_LBUTTONDBLCLK:
            return

        with self.frame_lock:
            if self.current_frame is None:
                return
            h, w = self.current_frame.shape[:2]
            if not (0 <= x < w and 0 <= y < h):
                return
            bgr_pixel = self.current_frame[y, x].copy()

        hex_color = f"#{bgr_pixel[2]:02x}{bgr_pixel[1]:02x}{bgr_pixel[0]:02x}"

        if self.state == self.STATE_CALIBRATE_ANCHORS:
            self.vision.calibrate_anchor_color_from_bgr(bgr_pixel)
            self.gui.anchor_color_box.config(bg=hex_color)
            self.gui.update_status("Cor da âncora capturada! Clique em 'Mapear 4 Pontos'.")

        elif self.state in (self.STATE_CALIBRATE_OBJECTS, self.STATE_MONITORING):
            obj_type = self.gui.get_active_cal_object()
            self.vision.calibrate_object_color_from_bgr(obj_type, bgr_pixel)
            self.gui.set_object_color_badge(obj_type, hex_color)
            self._check_ready_for_monitoring()
            self.gui.update_status(f"Cor do Objeto {obj_type} calibrada (PICK{obj_type}).")

    def calibrate_workspace(self):
        with self.frame_lock:
            frame = self.current_frame.copy() if self.current_frame is not None else None
        if frame is None:
            self.gui.update_status("Aguardando imagem da câmera.", is_error=True)
            return

        success, msg = self.vision.calibrate_workspace_anchors(frame)
        if success:
            self.state = self.STATE_CALIBRATE_OBJECTS
            self.gui.unlock_step_2()
            self.gui.update_status(
                "Área mapeada! Calibre o Objeto 1 (PICK1) e/ou o Objeto 2 (PICK2)."
            )
        else:
            self.gui.update_status(msg, is_error=True)

    def set_object_color_hex(self, obj_type, hex_str):
        if self.state == self.STATE_CALIBRATE_ANCHORS:
            return
        hex_clean = hex_str.lstrip('#')
        r, g, b = int(hex_clean[0:2], 16), int(hex_clean[2:4], 16), int(hex_clean[4:6], 16)
        self.vision.calibrate_object_color_from_bgr(obj_type, (b, g, r))
        self._check_ready_for_monitoring()
        self.gui.update_status(f"Cor do Objeto {obj_type} calibrada (PICK{obj_type}).")

    def _check_ready_for_monitoring(self):
        if self.vision.is_calibrated and (self.vision.obj1_configured or self.vision.obj2_configured):
            self.gui.unlock_step_3()

    def reset_workflow(self):
        self._worker_generation += 1
        self.stop_event.set()
        self.state = self.STATE_CALIBRATE_ANCHORS
        self.vision.reset_all()
        self.gui.reset_ui_states()

    # ==================================================================
    # Monitoramento e envio de PICK1 / PICK2
    # ==================================================================
    def start_monitoring(self):
        if not self.vision.is_calibrated:
            self.gui.update_status("Mapeie a área de trabalho na Etapa 1 primeiro.", is_error=True)
            return
        if not (self.vision.obj1_configured or self.vision.obj2_configured):
            self.gui.update_status("Calibre pelo menos o Objeto 1 ou o Objeto 2.", is_error=True)
            return

        self.stop_event.clear()
        self.state = self.STATE_MONITORING
        self.gui.set_monitoring_active(True)
        self.gui.update_status("Monitorando área de trabalho... coloque o Objeto 1 ou 2.")

        self._worker_generation += 1
        gen = self._worker_generation
        self._worker_thread = threading.Thread(
            target=self._monitor_loop, args=(gen,), daemon=True
        )
        self._worker_thread.start()

    def stop_monitoring(self):
        self._worker_generation += 1
        self.stop_event.set()
        if self.vision.is_calibrated:
            self.state = self.STATE_CALIBRATE_OBJECTS
        self.gui.set_monitoring_active(False)
        self.gui.update_status("Monitoramento parado.")

    def _monitor_loop(self, generation):
        cooldown_sec = 2.0
        last_sent_time = 0.0
        last_sent_type = None
        last_sent_pos = None

        while not self.stop_event.is_set() and generation == self._worker_generation:
            with self.objects_lock:
                objects = list(self.latest_objects)

            if not objects:
                # Objeto removido da área: libera próximo disparo imediato
                last_sent_type = None
                last_sent_pos = None
                time.sleep(0.05)
                continue

            target = objects[0]
            obj_type = target['obj_type']
            cx, cy = target['centroid_px']
            now = time.time()

            # Evita disparar repetidamente para o mesmo objeto parado no mesmo lugar
            moved_significantly = True
            if last_sent_pos is not None:
                dx = cx - last_sent_pos[0]
                dy = cy - last_sent_pos[1]
                moved_significantly = (dx * dx + dy * dy) > (25.0 ** 2)

            should_send = (
                (now - last_sent_time) >= cooldown_sec and
                (obj_type != last_sent_type or moved_significantly)
            )

            if should_send:
                cmd_name = f"PICK{obj_type}"
                self.root.after(0, lambda c=cmd_name, t=obj_type, g=generation: (
                    self.gui.update_status(f"Objeto {t} detectado! Enviando {c}...")
                    if g == self._worker_generation else None
                ))

                if self.robot and self.robot.is_connected:
                    ok, msg = self.robot.send_pick_type(obj_type, wait_for_done=True)
                    last_sent_time = time.time()
                    last_sent_type = obj_type
                    last_sent_pos = (cx, cy)

                    if not ok:
                        self.root.after(0, lambda m=msg, g=generation: (
                            self.gui.update_status(m, is_error=True)
                            if g == self._worker_generation else None
                        ))
                    else:
                        self.root.after(0, lambda c=cmd_name, g=generation: (
                            self.gui.update_status(f"{c} concluído. Aguardando próximo objeto...")
                            if g == self._worker_generation else None
                        ))

                    self.vision.reset_temporal_buffers()
                else:
                    print(f"[SIMULAÇÃO SERIAL] {cmd_name}")
                    last_sent_time = time.time()
                    last_sent_type = obj_type
                    last_sent_pos = (cx, cy)
                    self.root.after(0, lambda c=cmd_name, g=generation: (
                        self.gui.update_status(f"[Simulação] Enviado {c}")
                        if g == self._worker_generation else None
                    ))

            time.sleep(0.05)

    # ==================================================================
    # Loop principal de vídeo
    # ==================================================================
    def run(self):
        def update_video():
            if self.cam_stream is not None:
                ret, frame = self.cam_stream.read()
                if ret and frame is not None:
                    with self.frame_lock:
                        self.current_frame = frame

                    display = frame.copy()

                    # Desenha polígono da área calibrada
                    if self.vision.is_calibrated and self.vision.pixel_corners is not None:
                        pts = self.vision.pixel_corners.astype(np.int32).reshape((-1, 1, 2))
                        cv2.polylines(display, [pts], isClosed=True, color=(255, 255, 0), thickness=2)
                        labels = ["TL", "TR", "BR", "BL"]
                        for idx, pt in enumerate(self.vision.pixel_corners):
                            cv2.circle(display, (int(pt[0]), int(pt[1])), 6, (255, 0, 255), -1)
                            cv2.putText(display, labels[idx], (int(pt[0]) + 8, int(pt[1])),
                                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 255), 2)

                    with self.cv_result_lock:
                        mask = self.cv_display_mask
                    with self.objects_lock:
                        objects = list(self.latest_objects)

                    if self.state in (self.STATE_CALIBRATE_OBJECTS, self.STATE_MONITORING):
                        for obj in objects:
                            cx, cy = obj['centroid_px']
                            obj_type = obj['obj_type']
                            color = (0, 255, 0) if obj_type == 1 else (255, 165, 0)
                            cv2.drawContours(display, [obj['contour']], -1, color, 2)
                            cv2.circle(display, (cx, cy), 5, color, -1)
                            cv2.putText(
                                display,
                                f"OBJ {obj_type} -> PICK{obj_type}",
                                (cx - 45, cy - 12),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                0.5,
                                color,
                                2
                            )

                    if mask is not None:
                        cv2.imshow("Mascara Processada", mask)
                    cv2.imshow("Area de Trabalho", display)

            if cv2.waitKey(1) & 0xFF == ord('q'):
                self.on_closing()
                return

            self.root.after(30, update_video)

        self.root.after(100, update_video)
        self.root.mainloop()
        self.on_closing()

    def on_closing(self):
        try:
            self.cv_running.clear()
        except Exception:
            pass
        self._worker_generation += 1
        self.stop_event.set()
        if self.cv_thread and self.cv_thread.is_alive():
            self.cv_thread.join(timeout=1.5)
        if self.cam_stream:
            self.cam_stream.stop()
            self.cam_stream = None
        if self.robot:
            self.robot.close()
            self.robot = None
        try:
            cv2.destroyAllWindows()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    app = MainApp()
    app.run()