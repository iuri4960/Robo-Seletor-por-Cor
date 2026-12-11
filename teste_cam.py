"""
Versão de TESTE — ESP32-CAM + Processamento de Imagem (sem braço robótico).

Requer: vision.py na mesma pasta.
Não requer: gui.py, robot_client.py ou ESP32 conectado ao braço.
"""

import time
import threading
import cv2
import numpy as np
import tkinter as tk
from tkinter import colorchooser
from vision import VisionProcessor


DEFAULT_ESPCAM_URL = "1"   # ou "0" para webcam local


# ======================================================================
# Stream da 9+ESP32-CAM (mesmo esquema seguro da versão principal)
# ======================================================================
class ESP32CamStream:
    def __init__(self, stream_url):
        self.stream_url = stream_url
        self.cap = None
        self.latest_frame = None
        self.lock = threading.Lock()
        self.running = False
        self.connected = False
        self.thread = None

    def start(self):
        self.stop()
        source = int(self.stream_url) if self.stream_url.isdigit() else self.stream_url
        self.cap = cv2.VideoCapture(source)
        try:
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            self.cap.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, 2000)
        except Exception:
            pass

        if not self.cap.isOpened():
            self.connected = False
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
        self.thread = None
        self.connected = False


# ======================================================================
# GUI de teste (sem Etapa 3, sem braço)
# ======================================================================
class TestGUI:
    def __init__(self, root, default_cam_url,
                 on_connect_cb, on_calibrate_cb, on_pick_color_cb, on_reset_cb):
        self.root = root
        self.root.title("TESTE — ESP32-CAM + Visão (sem braço)")
        self.root.geometry("480x660")

        self.on_connect_cb = on_connect_cb
        self.on_calibrate_cb = on_calibrate_cb
        self.on_pick_color_cb = on_pick_color_cb
        self.on_reset_cb = on_reset_cb

        # ----- Stream -----
        frame_hw = tk.LabelFrame(root, text=" ESP32-CAM Stream ",
                                 font=("Arial", 10, "bold"), padx=10, pady=8)
        frame_hw.pack(fill="x", padx=15, pady=6)

        row_cam = tk.Frame(frame_hw)
        row_cam.pack(fill="x", pady=2)
        tk.Label(row_cam, text="URL / Índice:", width=14, anchor="w").pack(side="left")
        self.entry_cam_url = tk.Entry(row_cam)
        self.entry_cam_url.insert(0, default_cam_url)
        self.entry_cam_url.pack(side="right", fill="x", expand=True)

        tk.Label(frame_hw, text="Dica: use 0 para webcam local (sem ESP32).",
                 font=("Arial", 8, "italic"), fg="gray").pack(anchor="w")

        self.btn_connect = tk.Button(
            frame_hw, text="Conectar Stream", bg="#34495E", fg="white",
            font=("Arial", 9, "bold"), command=self._handle_connect
        )
        self.btn_connect.pack(fill="x", pady=5)

        # ----- Etapa 1 -----
        frame_step1 = tk.LabelFrame(root, text=" Etapa 1: Calibração dos 4 Cantos ",
                                    font=("Arial", 10, "bold"), padx=10, pady=8)
        frame_step1.pack(fill="x", padx=15, pady=6)

        tk.Label(frame_step1,
                 text="1. Duplo clique no vídeo sobre um marcador de canto.\n"
                      "2. Clique em 'Mapear 4 Pontos'.",
                 justify="left", font=("Arial", 9)).pack(anchor="w")

        row1 = tk.Frame(frame_step1)
        row1.pack(fill="x", pady=5)
        self.anchor_color_box = tk.Label(row1, text="Cor Âncora", bg="#00FFFF",
                                         fg="black", width=14, relief="ridge")
        self.anchor_color_box.pack(side="left", padx=5)
        self.btn_cal_anchors = tk.Button(
            row1, text="Mapear 4 Pontos", bg="#3498DB", fg="white",
            font=("Arial", 9, "bold"), command=self.on_calibrate_cb
        )
        self.btn_cal_anchors.pack(side="right", padx=5)

        # ----- Etapa 2 -----
        frame_step2 = tk.LabelFrame(root, text=" Etapa 2: Cor dos Objetos ",
                                    font=("Arial", 10, "bold"), padx=10, pady=8)
        frame_step2.pack(fill="x", padx=15, pady=6)

        tk.Label(frame_step2,
                 text="Duplo clique sobre um objeto ou use a paleta:",
                 justify="left", font=("Arial", 9)).pack(anchor="w")

        row2 = tk.Frame(frame_step2)
        row2.pack(fill="x", pady=5)
        self.obj_color_box = tk.Label(row2, text="Cor Objeto", bg="#FF0000",
                                      fg="white", width=14, relief="ridge")
        self.obj_color_box.pack(side="left", padx=5)
        self.btn_pick_obj = tk.Button(
            row2, text="Paleta", state="disabled",
            command=self._open_color_picker
        )
        self.btn_pick_obj.pack(side="right", padx=5)

        # ----- Estatísticas ao vivo -----
        frame_stats = tk.LabelFrame(root, text=" Estatísticas ao Vivo ",
                                    font=("Arial", 10, "bold"), padx=10, pady=8)
        frame_stats.pack(fill="both", expand=True, padx=15, pady=6)

        self.lbl_stats = tk.Label(frame_stats, text="Aguardando conexão...",
                                  font=("Consolas", 9), justify="left",
                                  anchor="nw", height=8)
        self.lbl_stats.pack(fill="both", expand=True)

        # ----- Status + reset -----
        self.lbl_status = tk.Label(root, text="Conecte a ESP32-CAM para iniciar.",
                                   fg="blue", wraplength=440,
                                   font=("Arial", 9, "bold"))
        self.lbl_status.pack(pady=6)

        tk.Button(root, text="Reiniciar Calibração", fg="gray",
                  command=self.on_reset_cb).pack(pady=2)

    # ------------------------------------------------------------------
    def _handle_connect(self):
        self.on_connect_cb(self.entry_cam_url.get().strip())

    def _open_color_picker(self):
        color_code = colorchooser.askcolor(title="Escolha a cor do objeto")
        if color_code[1]:
            self.obj_color_box.config(bg=color_code[1])
            self.on_pick_color_cb(color_code[1])

    def set_connecting(self):
        self.btn_connect.config(state="disabled", bg="#7F8C8D", text="Conectando...")

    def set_connected(self, ok):
        self.btn_connect.config(state="normal")
        if ok:
            self.btn_connect.config(bg="#27AE60", text="Stream Conectado ✓")
        else:
            self.btn_connect.config(bg="#C0392B", text="Falha na Conexão")

    def unlock_step_2(self):
        self.btn_pick_obj.config(state="normal")
        self.btn_cal_anchors.config(bg="#27AE60", text="4 Pontos Mapeados ✓")

    def reset_ui(self):
        self.btn_cal_anchors.config(bg="#3498DB", text="Mapear 4 Pontos")
        self.btn_pick_obj.config(state="disabled")
        self.anchor_color_box.config(bg="#00FFFF")
        self.obj_color_box.config(bg="#FF0000", fg="white")

    def update_stats(self, text):
        self.lbl_stats.config(text=text)

    def update_status(self, text, is_error=False):
        self.lbl_status.config(text=text, fg="red" if is_error else "blue")


# ======================================================================
# Aplicação principal de teste
# ======================================================================
class TestApp:
    STATE_CALIBRATE_ANCHORS = 1
    STATE_SELECT_OBJECT = 2
    STATE_LIVE = 3

    def __init__(self):
        self.vision = VisionProcessor(
            real_width_cm=30.0,
            real_height_cm=20.0,
            origin_offset_cm=(-15.0, 12.0)
        )

        self.cam_stream = None
        self.frame_lock = threading.Lock()
        self.current_frame = None

        self.cv_result_lock = threading.Lock()
        self.cv_display_mask = None
        self.latest_objects = []
        self.objects_lock = threading.Lock()

        self.state = self.STATE_CALIBRATE_ANCHORS

        self.cv_running = threading.Event()
        self.cv_thread = None

        self.fps = 0.0
        self._fps_t0 = time.time()
        self._fps_count = 0

        self.root = tk.Tk()
        self.gui = TestGUI(
            self.root,
            default_cam_url=DEFAULT_ESPCAM_URL,
            on_connect_cb=self.connect_stream,
            on_calibrate_cb=self.calibrate_workspace,
            on_pick_color_cb=self.set_object_color_hex,
            on_reset_cb=self.reset_workflow
        )

        cv2.namedWindow("ESP32-CAM - Teste de Visão")
        cv2.setMouseCallback("ESP32-CAM - Teste de Visão", self.on_mouse_double_click)
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    # ------------------------------------------------------------------
    def connect_stream(self, cam_url):
        self.gui.set_connecting()

        def worker():
            if self.cam_stream:
                self.cam_stream.stop()
                self.cam_stream = None

            stream = ESP32CamStream(cam_url)
            ok = stream.start()
            self.cam_stream = stream
            self.root.after(0, lambda: self._on_connect_done(ok))

        threading.Thread(target=worker, daemon=True).start()

    def _on_connect_done(self, ok):
        self.gui.set_connected(ok)
        if ok:
            self.gui.update_status("Stream conectado! Etapa 1: calibrar os 4 cantos.")
            self._start_cv_thread()
        else:
            self.gui.update_status("Falha ao abrir stream. Verifique a URL.", is_error=True)

    # ------------------------------------------------------------------
    def _start_cv_thread(self):
        if self.cv_thread and self.cv_thread.is_alive():
            return
        self.cv_running.set()
        self.cv_thread = threading.Thread(target=self._cv_worker, daemon=True)
        self.cv_thread.start()

    def _cv_worker(self):
        while self.cv_running.is_set():
            with self.frame_lock:
                frame = self.current_frame.copy() if self.current_frame is not None else None

            if frame is None:
                time.sleep(0.02)
                continue

            state = self.state
            try:
                if state in (self.STATE_SELECT_OBJECT, self.STATE_LIVE):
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
                print(f"[CV Worker] {e}")

            time.sleep(0.02)

    # ------------------------------------------------------------------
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
            self.gui.update_status("Cor da âncora capturada. Clique em 'Mapear 4 Pontos'.")

        elif self.state in (self.STATE_SELECT_OBJECT, self.STATE_LIVE):
            self.vision.calibrate_target_color_from_bgr(bgr_pixel)
            self.gui.obj_color_box.config(bg=hex_color)
            self.state = self.STATE_LIVE
            self.gui.update_status("Cor definida! Detecção ao vivo ativa.")

    # ------------------------------------------------------------------
    def calibrate_workspace(self):
        with self.frame_lock:
            frame = self.current_frame.copy() if self.current_frame is not None else None
        if frame is None:
            self.gui.update_status("Aguardando imagem da câmera.", is_error=True)
            return

        success, msg = self.vision.calibrate_workspace_anchors(frame)
        if success:
            self.state = self.STATE_SELECT_OBJECT
            self.gui.unlock_step_2()
            self.gui.update_status("Etapa 1 OK! Duplo clique sobre um objeto.")
        else:
            self.gui.update_status(msg, is_error=True)

    def set_object_color_hex(self, hex_str):
        if self.state == self.STATE_CALIBRATE_ANCHORS:
            return
        hex_clean = hex_str.lstrip('#')
        r, g, b = int(hex_clean[0:2], 16), int(hex_clean[2:4], 16), int(hex_clean[4:6], 16)
        self.vision.calibrate_target_color_from_bgr((b, g, r))
        self.state = self.STATE_LIVE
        self.gui.update_status("Cor definida! Detecção ao vivo ativa.")

    def reset_workflow(self):
        self.state = self.STATE_CALIBRATE_ANCHORS
        self.vision.reset_all()
        self.gui.reset_ui()
        self.gui.update_status("Calibração reiniciada. Volte para a Etapa 1.")

    # ------------------------------------------------------------------
    def _format_stats(self, objects, fps):
        if self.state == self.STATE_CALIBRATE_ANCHORS:
            return (f"FPS: {fps:.1f}\n"
                    f"Estado: calibrando âncoras\n"
                    f"Duplo clique em 1 canto + 'Mapear 4 Pontos'.")

        lines = [f"FPS: {fps:.1f}   |   Objetos detectados: {len(objects)}"]
        if not objects:
            lines.append("  (nenhum objeto na faixa de cor)")
        for idx, obj in enumerate(objects[:6]):
            cx, cy = obj['centroid_px']
            if obj.get('world_cm'):
                wx, wy = obj['world_cm']
                lines.append(f"  #{idx+1}: px=({cx:3d},{cy:3d})  cm=({wx:6.1f},{wy:6.1f})")
            else:
                lines.append(f"  #{idx+1}: px=({cx:3d},{cy:3d})  (sem calibração)")
        if len(objects) > 6:
            lines.append(f"  ... +{len(objects) - 6} objeto(s)")

        if self.vision.is_calibrated:
            lines.append(f"Homografia: ATIVA")
        else:
            lines.append(f"Homografia: inativa")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    def run(self):
        def update_video():
            if self.cam_stream is not None:
                ret, frame = self.cam_stream.read()
                if ret and frame is not None:
                    with self.frame_lock:
                        self.current_frame = frame

                    # FPS
                    self._fps_count += 1
                    now = time.time()
                    if now - self._fps_t0 >= 1.0:
                        self.fps = self._fps_count / (now - self._fps_t0)
                        self._fps_count = 0
                        self._fps_t0 = now

                    display = frame.copy()

                    # Polígono calibrado
                    if self.vision.is_calibrated and self.vision.pixel_corners is not None:
                        pts = self.vision.pixel_corners.astype(np.int32).reshape((-1, 1, 2))
                        cv2.polylines(display, [pts], isClosed=True,
                                      color=(255, 255, 0), thickness=2)
                        for idx, pt in enumerate(self.vision.pixel_corners):
                            cv2.circle(display, (int(pt[0]), int(pt[1])),
                                       6, (255, 0, 255), -1)
                            cv2.putText(display, ["TL", "TR", "BR", "BL"][idx],
                                        (int(pt[0]) + 8, int(pt[1])),
                                        cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                                        (255, 0, 255), 2)

                    with self.cv_result_lock:
                        mask = self.cv_display_mask
                    with self.objects_lock:
                        objects = list(self.latest_objects)

                    if self.state in (self.STATE_SELECT_OBJECT, self.STATE_LIVE):
                        for idx, obj in enumerate(objects):
                            cx, cy = obj['centroid_px']
                            color = (0, 255, 0) if idx == 0 else (0, 165, 255)
                            cv2.drawContours(display, [obj['contour']], -1, color, 2)
                            cv2.circle(display, (cx, cy), 5, color, -1)
                            if obj.get('world_cm'):
                                wx, wy = obj['world_cm']
                                cv2.putText(display,
                                            f"#{idx+1} ({wx:.1f},{wy:.1f})cm",
                                            (cx - 45, cy - 12),
                                            cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                                            (255, 255, 255), 2)

                    # HUD
                    cv2.putText(display, f"FPS: {self.fps:.1f}", (10, 25),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                    cv2.putText(display, f"Objetos: {len(objects)}", (10, 55),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

                    if mask is not None:
                        cv2.imshow("Mascara Processada", mask)
                    cv2.imshow("ESP32-CAM - Teste de Visão", display)

                    self.gui.update_stats(self._format_stats(objects, self.fps))
                else:
                    self.gui.update_stats("Aguardando frames da câmera...")

            if cv2.waitKey(1) & 0xFF == ord('q'):
                self.on_closing()
                return

            self.root.after(30, update_video)

        self.root.after(100, update_video)
        self.root.mainloop()
        self.on_closing()

    # ------------------------------------------------------------------
    def on_closing(self):
        try:
            self.cv_running.clear()
        except Exception:
            pass
        if self.cv_thread and self.cv_thread.is_alive():
            self.cv_thread.join(timeout=1.5)
        if self.cam_stream:
            self.cam_stream.stop()
            self.cam_stream = None
        try:
            cv2.destroyAllWindows()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    TestApp().run()