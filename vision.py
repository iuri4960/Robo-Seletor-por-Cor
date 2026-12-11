import threading
import cv2
import numpy as np


class VisionProcessor:
    """
    Processador de visão com homografia pixel->mundo e detecção de 2 tipos de objeto (1 e 2).
    Todas as operações públicas são thread-safe via RLock.
    """

    def __init__(self, real_width_cm=30.0, real_height_cm=20.0, origin_offset_cm=(-15.0, 10.0)):
        self._lock = threading.RLock()

        # Perfis de cor HSV para Objeto 1 e Objeto 2
        self.obj1_lower_hsv = np.array([0, 100, 100])
        self.obj1_upper_hsv = np.array([10, 255, 255])
        self.obj1_configured = False

        self.obj2_lower_hsv = np.array([100, 100, 100])
        self.obj2_upper_hsv = np.array([125, 255, 255])
        self.obj2_configured = False

        # Cor HSV das âncoras da área de trabalho
        self.anchor_lower_hsv = np.array([85, 120, 120])
        self.anchor_upper_hsv = np.array([105, 255, 255])

        # Parâmetros de segmentação e estabilização
        self.temporal_alpha = 0.25
        self.sobel_grad_thresh = 14
        self.min_noise_area = 120
        self.min_side_px = 14
        self.min_rectangularity = 0.72
        self.dist_peak_ratio = 0.58

        # Buffers temporais separados por objeto para não misturar máscaras
        self.accum_l = None
        self.accum_mask_1 = None
        self.accum_mask_2 = None

        x0, y0 = origin_offset_cm
        self.real_corners = np.float32([
            [x0, y0 + real_height_cm],
            [x0 + real_width_cm, y0 + real_height_cm],
            [x0 + real_width_cm, y0],
            [x0, y0]
        ])

        self.H_matrix = None
        self.pixel_corners = None
        self.is_calibrated = False

    # ------------------------------------------------------------------
    # Reset
    # ------------------------------------------------------------------
    def reset_temporal_buffers(self):
        with self._lock:
            self.accum_l = None
            self.accum_mask_1 = None
            self.accum_mask_2 = None

    def reset_all(self):
        """Reset completo: buffers temporais + homografia + cores dos objetos."""
        with self._lock:
            self.accum_l = None
            self.accum_mask_1 = None
            self.accum_mask_2 = None
            self.H_matrix = None
            self.pixel_corners = None
            self.is_calibrated = False
            self.obj1_configured = False
            self.obj2_configured = False

    # ------------------------------------------------------------------
    # Calibração de cor
    # ------------------------------------------------------------------
    @staticmethod
    def _bgr_to_hsv_bounds(bgr_pixel):
        rgb_pixel = np.uint8([[[bgr_pixel[0], bgr_pixel[1], bgr_pixel[2]]]])
        hsv_pixel = cv2.cvtColor(rgb_pixel, cv2.COLOR_BGR2HSV)[0][0]
        h, s, v = int(hsv_pixel[0]), int(hsv_pixel[1]), int(hsv_pixel[2])
        lower = np.array([max(0, h - 18), max(35, s - 75), max(35, v - 75)])
        upper = np.array([min(179, h + 18), min(255, s + 75), min(255, v + 75)])
        return lower, upper

    def calibrate_object_color_from_bgr(self, obj_type, bgr_pixel):
        if obj_type not in (1, 2):
            raise ValueError("obj_type deve ser 1 ou 2.")
        with self._lock:
            lower, upper = self._bgr_to_hsv_bounds(bgr_pixel)
            if obj_type == 1:
                self.obj1_lower_hsv = lower
                self.obj1_upper_hsv = upper
                self.obj1_configured = True
                self.accum_mask_1 = None
            else:
                self.obj2_lower_hsv = lower
                self.obj2_upper_hsv = upper
                self.obj2_configured = True
                self.accum_mask_2 = None
            self.accum_l = None

    def calibrate_anchor_color_from_bgr(self, bgr_pixel):
        with self._lock:
            rgb_pixel = np.uint8([[[bgr_pixel[0], bgr_pixel[1], bgr_pixel[2]]]])
            hsv_pixel = cv2.cvtColor(rgb_pixel, cv2.COLOR_BGR2HSV)[0][0]
            h, s, v = int(hsv_pixel[0]), int(hsv_pixel[1]), int(hsv_pixel[2])

            self.anchor_lower_hsv = np.array([max(0, h - 15), max(40, s - 70), max(40, v - 70)])
            self.anchor_upper_hsv = np.array([min(179, h + 15), min(255, s + 70), min(255, v + 70)])

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _order_points(pts):
        rect = np.zeros((4, 2), dtype="float32")
        s = pts.sum(axis=1)
        rect[0] = pts[np.argmin(s)]      # TL
        rect[2] = pts[np.argmax(s)]      # BR
        diff = np.diff(pts, axis=1)
        rect[1] = pts[np.argmin(diff)]   # TR
        rect[3] = pts[np.argmax(diff)]   # BL
        return rect

    # ------------------------------------------------------------------
    # Homografia
    # ------------------------------------------------------------------
    def calibrate_workspace_anchors(self, frame):
        with self._lock:
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            mask = cv2.inRange(hsv, self.anchor_lower_hsv, self.anchor_upper_hsv)

            kernel = np.ones((5, 5), np.uint8)
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

            contours = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]

            valid_anchors = []
            for c in contours:
                area = cv2.contourArea(c)
                if 100 < area < 5000:
                    M = cv2.moments(c)
                    if M["m00"] != 0:
                        valid_anchors.append((area, [M["m10"] / M["m00"], M["m01"] / M["m00"]]))

            if len(valid_anchors) < 4:
                self.is_calibrated = False
                return False, f"Apenas {len(valid_anchors)}/4 âncoras encontradas."

            valid_anchors.sort(key=lambda x: x[0], reverse=True)
            pts = np.array([item[1] for item in valid_anchors[:4]], dtype="float32")

            self.pixel_corners = self._order_points(pts)
            self.H_matrix = cv2.getPerspectiveTransform(self.pixel_corners, self.real_corners)
            self.is_calibrated = True
            return True, "Workspace calibrado."

    def pixel_to_world(self, u_px, v_px):
        with self._lock:
            if not self.is_calibrated or self.H_matrix is None:
                return None
            world_vec = np.dot(self.H_matrix, np.array([u_px, v_px, 1.0], dtype=np.float32))
            return float(world_vec[0] / world_vec[2]), float(world_vec[1] / world_vec[2])

    def _is_inside_workspace(self, u_px, v_px):
        if self.pixel_corners is None:
            return True
        return cv2.pointPolygonTest(self.pixel_corners, (float(u_px), float(v_px)), False) >= 0

    def get_anchor_mask(self, frame):
        with self._lock:
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            return cv2.inRange(hsv, self.anchor_lower_hsv, self.anchor_upper_hsv)

    # ------------------------------------------------------------------
    # Detecção
    # ------------------------------------------------------------------
    def _evaluate_contour_geometry(self, contour):
        area = cv2.contourArea(contour)
        (_, _), (box_w, box_h), _ = cv2.minAreaRect(contour)
        min_side = min(box_w, box_h)
        box_area = box_w * box_h

        if min_side < self.min_side_px or box_area <= 0:
            return False, False

        is_cluster = (area / box_area) < self.min_rectangularity
        return True, is_cluster

    def _extract_centroids_from_cluster(self, mask, contour):
        cluster_mask = np.zeros_like(mask)
        cv2.drawContours(cluster_mask, [contour], -1, 255, thickness=cv2.FILLED)

        dist_transform = cv2.distanceTransform(cluster_mask, cv2.DIST_L2, 5)
        max_dist = float(dist_transform.max())
        if max_dist <= 0.0:
            return []

        _, peaks = cv2.threshold(dist_transform, self.dist_peak_ratio * max_dist, 255, cv2.THRESH_BINARY)
        sub_contours = cv2.findContours(np.uint8(peaks), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]

        separated = []
        for sc in sub_contours:
            M = cv2.moments(sc)
            if M["m00"] != 0:
                separated.append((int(M["m10"] / M["m00"]), int(M["m01"] / M["m00"]), sc))
        return separated

    def _build_color_mask(self, hsv, lower_hsv, upper_hsv):
        mask_hsv = cv2.inRange(hsv, lower_hsv, upper_hsv)

        h_lo, s_lo, v_lo = int(lower_hsv[0]), int(lower_hsv[1]), int(lower_hsv[2])
        h_hi, s_hi, v_hi = int(upper_hsv[0]), int(upper_hsv[1]), int(upper_hsv[2])

        # Faixa do vermelho envolve H=0/180
        if h_lo <= 15 and h_hi < 165:
            mask_hsv = cv2.bitwise_or(
                mask_hsv,
                cv2.inRange(hsv, np.array([165, s_lo, v_lo]), np.array([179, s_hi, v_hi]))
            )
        elif h_hi >= 165 and h_lo > 15:
            mask_hsv = cv2.bitwise_or(
                mask_hsv,
                cv2.inRange(hsv, np.array([0, s_lo, v_lo]), np.array([15, s_hi, v_hi]))
            )

        return cv2.morphologyEx(mask_hsv, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))

    def _stabilize_mask(self, instant_mask, edges, accum_attr_name):
        cleaned = cv2.subtract(instant_mask, cv2.bitwise_and(edges, instant_mask))
        cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))

        accum = getattr(self, accum_attr_name)
        if accum is None or accum.shape != cleaned.shape:
            accum = cleaned.astype(np.float32)
        else:
            cv2.accumulateWeighted(cleaned, accum, self.temporal_alpha)
        setattr(self, accum_attr_name, accum)

        _, stable_mask = cv2.threshold(accum.astype(np.uint8), 130, 255, cv2.THRESH_BINARY)
        return stable_mask

    def _extract_objects_from_mask(self, stable_mask, obj_type, start_id):
        contours = cv2.findContours(stable_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]
        items = []
        next_id = start_id

        for c in contours:
            area = cv2.contourArea(c)
            if area < self.min_noise_area:
                continue

            is_valid, is_cluster = self._evaluate_contour_geometry(c)
            if not is_valid:
                continue

            if is_cluster:
                sub_items = self._extract_centroids_from_cluster(stable_mask, c)
                est_area_each = area / max(1, len(sub_items))
                for (cx, cy, sub_c) in sub_items:
                    if self.is_calibrated and not self._is_inside_workspace(cx, cy):
                        continue
                    items.append({
                        'id': next_id,
                        'obj_type': obj_type,
                        'centroid_px': (cx, cy),
                        'world_cm': self.pixel_to_world(cx, cy) if self.is_calibrated else None,
                        'area': est_area_each,
                        'contour': sub_c
                    })
                    next_id += 1
            else:
                M = cv2.moments(c)
                if M["m00"] != 0:
                    cx = int(M["m10"] / M["m00"])
                    cy = int(M["m01"] / M["m00"])
                    if self.is_calibrated and not self._is_inside_workspace(cx, cy):
                        continue
                    items.append({
                        'id': next_id,
                        'obj_type': obj_type,
                        'centroid_px': (cx, cy),
                        'world_cm': self.pixel_to_world(cx, cy) if self.is_calibrated else None,
                        'area': area,
                        'contour': c
                    })
                    next_id += 1

        return items, next_id

    def detect_objects(self, frame):
        with self._lock:
            blurred_bgr = cv2.GaussianBlur(frame, (3, 3), 0)
            hsv = cv2.cvtColor(blurred_bgr, cv2.COLOR_BGR2HSV)

            l_channel, _, _ = cv2.split(cv2.cvtColor(blurred_bgr, cv2.COLOR_BGR2LAB))
            if self.accum_l is None or self.accum_l.shape != l_channel.shape:
                self.accum_l = l_channel.astype(np.float32)
            else:
                cv2.accumulateWeighted(l_channel, self.accum_l, self.temporal_alpha)

            l_clean = cv2.GaussianBlur(self.accum_l.astype(np.uint8), (5, 5), 0)
            grad_x = cv2.Sobel(l_clean, cv2.CV_64F, 1, 0, ksize=3)
            grad_y = cv2.Sobel(l_clean, cv2.CV_64F, 0, 1, ksize=3)
            sobel_norm = cv2.normalize(cv2.magnitude(grad_x, grad_y), None, 0, 255,
                                       cv2.NORM_MINMAX, dtype=cv2.CV_8U)
            _, edges = cv2.threshold(sobel_norm, self.sobel_grad_thresh, 255, cv2.THRESH_BINARY)

            detected_objects = []
            next_id = 0
            mask_1 = np.zeros(frame.shape[:2], dtype=np.uint8)
            mask_2 = np.zeros(frame.shape[:2], dtype=np.uint8)

            if self.obj1_configured:
                raw_1 = self._build_color_mask(hsv, self.obj1_lower_hsv, self.obj1_upper_hsv)
                mask_1 = self._stabilize_mask(raw_1, edges, "accum_mask_1")
                objs_1, next_id = self._extract_objects_from_mask(mask_1, 1, next_id)
                detected_objects.extend(objs_1)

            if self.obj2_configured:
                raw_2 = self._build_color_mask(hsv, self.obj2_lower_hsv, self.obj2_upper_hsv)
                mask_2 = self._stabilize_mask(raw_2, edges, "accum_mask_2")
                objs_2, next_id = self._extract_objects_from_mask(mask_2, 2, next_id)
                detected_objects.extend(objs_2)

            combined_mask = cv2.bitwise_or(mask_1, mask_2)

            if self.is_calibrated:
                detected_objects.sort(key=lambda obj: obj['world_cm'][1] if obj['world_cm'] else float('inf'))

            return detected_objects, combined_mask