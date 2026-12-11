import tkinter as tk
from tkinter import colorchooser


class ApplicationGUI:
    def __init__(
        self,
        root,
        default_cam_url,
        default_arduino_port,
        on_connect_hw_cb,
        on_calibrate_anchors_cb,
        on_select_cal_target_cb,
        on_pick_object_color_cb,
        on_start_monitor_cb,
        on_stop_monitor_cb,
        on_reset_cb
    ):
        self.root = root
        self.root.title("Visão + Arduino (COM12) — PICK1 / PICK2")
        self.root.geometry("460x710")

        self.on_connect_hw_cb = on_connect_hw_cb
        self.on_calibrate_anchors_cb = on_calibrate_anchors_cb
        self.on_select_cal_target_cb = on_select_cal_target_cb
        self.on_pick_object_color_cb = on_pick_object_color_cb
        self.on_start_monitor_cb = on_start_monitor_cb
        self.on_stop_monitor_cb = on_stop_monitor_cb
        self.on_reset_cb = on_reset_cb

        self.cal_target_var = tk.IntVar(value=1)

        # =========================================================
        # ETAPA 0: CONEXÃO HARDWARE
        # =========================================================
        frame_hw = tk.LabelFrame(root, text=" Etapa 0: Câmera e Arduino ",
                                 font=("Arial", 10, "bold"), padx=10, pady=8)
        frame_hw.pack(fill="x", padx=15, pady=5)

        row_cam = tk.Frame(frame_hw)
        row_cam.pack(fill="x", pady=2)
        tk.Label(row_cam, text="Câmera (URL/Idx):", width=16, anchor="w").pack(side="left")
        self.entry_cam_url = tk.Entry(row_cam)
        self.entry_cam_url.insert(0, default_cam_url)
        self.entry_cam_url.pack(side="right", fill="x", expand=True)

        row_ard = tk.Frame(frame_hw)
        row_ard.pack(fill="x", pady=2)
        tk.Label(row_ard, text="Porta Arduino:", width=16, anchor="w").pack(side="left")
        self.entry_arduino_port = tk.Entry(row_ard)
        self.entry_arduino_port.insert(0, default_arduino_port)
        self.entry_arduino_port.pack(side="right", fill="x", expand=True)

        self.btn_connect = tk.Button(
            frame_hw, text="Conectar Câmera e Arduino", bg="#34495E", fg="white",
            font=("Arial", 9, "bold"), command=self._handle_connect
        )
        self.btn_connect.pack(fill="x", pady=5)

        # =========================================================
        # ETAPA 1: ÁREA DE TRABALHO (4 ÂNCORAS)
        # =========================================================
        frame_step1 = tk.LabelFrame(root, text=" Etapa 1: Mapear Área de Trabalho (4 Pontos) ",
                                    font=("Arial", 10, "bold"), padx=10, pady=8)
        frame_step1.pack(fill="x", padx=15, pady=5)

        tk.Label(
            frame_step1,
            text="1. Duplo clique no vídeo sobre 1 marcador de canto.\n"
                 "2. Clique em 'Mapear 4 Pontos' para definir a área.",
            justify="left", font=("Arial", 9)
        ).pack(anchor="w")

        row1 = tk.Frame(frame_step1)
        row1.pack(fill="x", pady=5)
        self.anchor_color_box = tk.Label(row1, text="Cor Âncora", bg="#00FFFF",
                                         fg="black", width=14, relief="ridge")
        self.anchor_color_box.pack(side="left", padx=5)
        self.btn_cal_anchors = tk.Button(
            row1, text="Mapear 4 Pontos", bg="#3498DB", fg="white",
            font=("Arial", 9, "bold"), command=self.on_calibrate_anchors_cb
        )
        self.btn_cal_anchors.pack(side="right", padx=5)

        # =========================================================
        # ETAPA 2: CALIBRAR OBJETO 1 E OBJETO 2
        # =========================================================
        frame_step2 = tk.LabelFrame(root, text=" Etapa 2: Calibrar Objeto 1 (PICK1) e Objeto 2 (PICK2) ",
                                    font=("Arial", 10, "bold"), padx=10, pady=8)
        frame_step2.pack(fill="x", padx=15, pady=5)

        tk.Label(
            frame_step2,
            text="Selecione qual objeto está calibrando e dê duplo clique\n"
                 "nele no vídeo (ou escolha na paleta):",
            justify="left", font=("Arial", 9)
        ).pack(anchor="w")

        row_radio = tk.Frame(frame_step2)
        row_radio.pack(fill="x", pady=4)
        self.rb_obj1 = tk.Radiobutton(
            row_radio, text="Calibrar Objeto 1 (PICK1)", variable=self.cal_target_var,
            value=1, state="disabled", command=self._handle_target_change
        )
        self.rb_obj1.pack(side="left", padx=4)

        self.rb_obj2 = tk.Radiobutton(
            row_radio, text="Calibrar Objeto 2 (PICK2)", variable=self.cal_target_var,
            value=2, state="disabled", command=self._handle_target_change
        )
        self.rb_obj2.pack(side="right", padx=4)

        row_obj1 = tk.Frame(frame_step2)
        row_obj1.pack(fill="x", pady=3)
        self.obj1_color_box = tk.Label(row_obj1, text="Obj 1 (OFF)", bg="#BDC3C7",
                                       fg="black", width=16, relief="ridge")
        self.obj1_color_box.pack(side="left", padx=5)
        self.btn_palette_1 = tk.Button(
            row_obj1, text="Paleta Obj 1", state="disabled",
            command=lambda: self._open_color_picker(1)
        )
        self.btn_palette_1.pack(side="right", padx=5)

        row_obj2 = tk.Frame(frame_step2)
        row_obj2.pack(fill="x", pady=3)
        self.obj2_color_box = tk.Label(row_obj2, text="Obj 2 (OFF)", bg="#BDC3C7",
                                       fg="black", width=16, relief="ridge")
        self.obj2_color_box.pack(side="left", padx=5)
        self.btn_palette_2 = tk.Button(
            row_obj2, text="Paleta Obj 2", state="disabled",
            command=lambda: self._open_color_picker(2)
        )
        self.btn_palette_2.pack(side="right", padx=5)

        # =========================================================
        # ETAPA 3: MONITORAMENTO AUTOMÁTICO
        # =========================================================
        frame_step3 = tk.LabelFrame(root, text=" Etapa 3: Monitoramento e Envio (PICK1 / PICK2) ",
                                    font=("Arial", 10, "bold"), padx=10, pady=8)
        frame_step3.pack(fill="x", padx=15, pady=5)

        self.btn_start = tk.Button(
            frame_step3, text="INICIAR MONITORAMENTO", bg="#2ECC71", fg="white",
            font=("Arial", 10, "bold"), state="disabled", command=self.on_start_monitor_cb
        )
        self.btn_start.pack(fill="x", pady=3)

        self.btn_stop = tk.Button(
            frame_step3, text="PARAR MONITORAMENTO", bg="#E74C3C", fg="white",
            font=("Arial", 9, "bold"), state="disabled", command=self.on_stop_monitor_cb
        )
        self.btn_stop.pack(fill="x", pady=3)

        # =========================================================
        # STATUS E RESET
        # =========================================================
        self.lbl_status = tk.Label(
            root, text="Conecte a câmera e o Arduino (COM12) para iniciar.",
            fg="blue", wraplength=420, font=("Arial", 9, "bold")
        )
        self.lbl_status.pack(pady=6)

        tk.Button(root, text="Reiniciar Calibração", fg="gray",
                  command=self.on_reset_cb).pack(pady=2)

    def get_active_cal_object(self):
        return int(self.cal_target_var.get())

    def set_active_cal_object(self, obj_type):
        self.cal_target_var.set(obj_type)

    def _handle_target_change(self):
        self.on_select_cal_target_cb(self.get_active_cal_object())

    def _handle_connect(self):
        cam_url = self.entry_cam_url.get().strip()
        arduino_port = self.entry_arduino_port.get().strip()
        self.on_connect_hw_cb(cam_url, arduino_port)

    def _open_color_picker(self, obj_type):
        self.set_active_cal_object(obj_type)
        color_code = colorchooser.askcolor(title=f"Escolha a cor do Objeto {obj_type}")
        if color_code[1]:
            hex_str = color_code[1]
            self.set_object_color_badge(obj_type, hex_str)
            self.on_pick_object_color_cb(obj_type, hex_str)

    def set_object_color_badge(self, obj_type, hex_str):
        if obj_type == 1:
            self.obj1_color_box.config(text="Obj 1 (PICK1)", bg=hex_str, fg="white")
        elif obj_type == 2:
            self.obj2_color_box.config(text="Obj 2 (PICK2)", bg=hex_str, fg="white")

    def set_connecting(self):
        self.btn_connect.config(state="disabled", bg="#7F8C8D", text="Conectando...")

    def set_hardware_connected(self, cam_ok, ard_ok):
        self.btn_connect.config(state="normal")
        if cam_ok and ard_ok:
            self.btn_connect.config(bg="#27AE60", text="Câmera e Arduino Conectados ✓")
        elif cam_ok:
            self.btn_connect.config(bg="#F39C12", text="Câmera OK | Arduino Offline")
        elif ard_ok:
            self.btn_connect.config(bg="#E67E22", text="Arduino OK | Câmera Offline")
        else:
            self.btn_connect.config(bg="#C0392B", text="Falha na Conexão")

    def unlock_step_2(self):
        self.btn_cal_anchors.config(bg="#27AE60", text="4 Pontos Mapeados ✓")
        self.rb_obj1.config(state="normal")
        self.rb_obj2.config(state="normal")
        self.btn_palette_1.config(state="normal")
        self.btn_palette_2.config(state="normal")

    def unlock_step_3(self):
        self.btn_start.config(state="normal")

    def set_monitoring_active(self, is_running):
        if is_running:
            self.btn_start.config(state="disabled")
            self.btn_stop.config(state="normal")
        else:
            self.btn_start.config(state="normal")
            self.btn_stop.config(state="disabled")

    def reset_ui_states(self):
        self.cal_target_var.set(1)
        self.btn_cal_anchors.config(bg="#3498DB", text="Mapear 4 Pontos")
        self.rb_obj1.config(state="disabled")
        self.rb_obj2.config(state="disabled")
        self.btn_palette_1.config(state="disabled")
        self.btn_palette_2.config(state="disabled")
        self.btn_start.config(state="disabled")
        self.btn_stop.config(state="disabled")
        self.anchor_color_box.config(bg="#00FFFF")
        self.obj1_color_box.config(text="Obj 1 (OFF)", bg="#BDC3C7", fg="black")
        self.obj2_color_box.config(text="Obj 2 (OFF)", bg="#BDC3C7", fg="black")
        self.update_status("Calibração reiniciada. Volte para a Etapa 1.")

    def update_status(self, text, is_error=False):
        self.lbl_status.config(text=text, fg="red" if is_error else "blue")