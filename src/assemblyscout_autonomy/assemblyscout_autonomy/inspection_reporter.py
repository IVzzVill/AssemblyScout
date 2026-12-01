"""Captura las dos inspecciones y genera un reporte local con Ollama."""

import base64
import html
import json
import os
import shutil
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import rclpy
from cv_bridge import CvBridge
from rclpy.node import Node
from sensor_msgs.msg import Image
from std_msgs.msg import String


STATION_DESCRIPTIONS = {
    1: {
        'correcta': ('Disco perforado con ambos calipers y jefatura de montaje '
                     'tipo Torx.'),
        'error_1': ('Disco perforado con ambos calipers, sin jefatura de '
                    'montaje tipo Torx.'),
        'error_2': ('Disco perforado sin un caliper y sin jefatura de montaje '
                    'tipo Torx.'),
    },
    2: {
        'correcta': ('Disco completo con eje dentado en la jefatura de montaje '
                     'y ambos brazos de anclaje.'),
        'error_1': ('Disco completo sin un brazo de anclaje, con eje dentado '
                    'en la jefatura de montaje.'),
        'error_2': 'Disco completo sin un brazo de anclaje y sin eje dentado.',
    },
}


def classify_simulated_piece(frame):
    """Clasifica la pieza de simulación por color en la zona central.

    Esta regla es deliberadamente determinista: la VLM complementa el reporte,
    pero nunca sustituye la lógica que controla el resultado en la simulación.
    """
    height, width = frame.shape[:2]
    crop = frame[int(height * 0.18):int(height * 0.82),
                 int(width * 0.18):int(width * 0.82)]
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    green = cv2.inRange(hsv, np.array((35, 65, 45)), np.array((90, 255, 255)))
    orange = cv2.inRange(hsv, np.array((8, 65, 55)), np.array((30, 255, 255)))
    dark_red_1 = cv2.inRange(hsv, np.array((0, 65, 15)), np.array((5, 255, 180)))
    dark_red_2 = cv2.inRange(hsv, np.array((165, 65, 15)), np.array((179, 255, 180)))
    dark_red = cv2.bitwise_or(dark_red_1, dark_red_2)
    scores = {
        'correcta': int(cv2.countNonZero(green)),
        'error_1': int(cv2.countNonZero(orange)),
        'error_2': int(cv2.countNonZero(dark_red)),
    }
    result = max(scores, key=scores.get)
    criticality = {
        'correcta': 'no crítica',
        'error_1': 'leve',
        'error_2': 'crítica',
    }[result]
    return {
        'resultado': result,
        'criticidad': criticality,
        'pixeles_color': scores,
    }


def describe_station_result(station, result):
    """Devuelve la descripción de ensamble que verá el operador."""
    return STATION_DESCRIPTIONS[station][result]


def ask_local_vlm(image_paths, findings, endpoint='http://127.0.0.1:11434/api/chat'):
    """Obtiene una descripción local; falla de forma segura si Ollama no está."""
    images = []
    stations = []
    for station, image_path in sorted(image_paths.items()):
        encoded = base64.b64encode(Path(image_path).read_bytes()).decode('ascii')
        images.append(encoded)
        stations.append(str(station))
    known = json.dumps(findings, ensure_ascii=False)
    prompt = (
        'Eres un inspector de ensambles. La imagen corresponde a la celda '
        f'{", ".join(stations)}. El resultado confirmado de la inspección es: '
        f'{known}. Redacta una conclusión profesional y breve, de una o dos '
        'oraciones, consistente con esa descripción. No menciones colores, '
        'líneas, cámara, entorno de simulación ni clasificación por imagen. '
        'No contradigas el resultado confirmado.')
    body = json.dumps({
        'model': 'qwen3-vl:2b-instruct',
        'stream': False,
        'messages': [{'role': 'user', 'content': prompt, 'images': images}],
        'options': {'temperature': 0, 'num_predict': 180, 'num_ctx': 2048},
    }).encode('utf-8')
    request = urllib.request.Request(
        endpoint, data=body, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            result = json.loads(response.read().decode('utf-8'))
        content = result.get('message', {}).get('content', '').strip()
        if result.get('done') and content:
            return content
        detail = result.get('error') or 'Qwen no pudo completar el análisis.'
        return f'Conclusión de Qwen no disponible: {detail}'
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        return f'Análisis local no disponible: {error}'


def write_report(report_root, captures, findings, ai_analysis, created_at=None):
    """Guarda fotos, JSON y HTML, y actualiza el acceso estable ``ultimo``."""
    timestamp = created_at or datetime.now()
    run_name = timestamp.strftime('%Y-%m-%d_%H-%M-%S')
    run_dir = Path(report_root) / run_name
    run_dir.mkdir(parents=True, exist_ok=False)
    copied = {}
    for station, source in captures.items():
        destination = run_dir / f'celda_{station}.png'
        shutil.copy2(source, destination)
        copied[station] = destination
    payload = {
        'generado_en': timestamp.isoformat(timespec='seconds'),
        'celdas': {str(station): findings[station] for station in sorted(findings)},
        'analisis_vlm_local': ai_analysis,
    }
    (run_dir / 'resultado.json').write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    (run_dir / 'reporte.html').write_text(
        render_report_html(payload, findings, ai_analysis), encoding='utf-8')
    latest = Path(report_root) / 'ultimo'
    if latest.is_symlink() or latest.exists():
        if latest.is_dir() and not latest.is_symlink():
            shutil.rmtree(latest)
        else:
            latest.unlink()
    latest.symlink_to(run_dir.name)
    return run_dir


def render_report_html(payload, findings, ai_analysis):
    """Renderiza un reporte con el formato vigente para archivo y consulta."""
    rows = ''.join(
        '<section><h2>Celda {station}</h2><img src="celda_{station}.png" '
        'alt="Captura de celda {station}"><p><strong>{description}</strong><br>'
        'Criticidad: {critical}</p></section>'.format(
            station=station,
            description=html.escape(findings[station]['descripcion']),
            critical=html.escape(findings[station]['criticidad']),
        ) for station in sorted(findings))
    return ('<!doctype html><html lang="es"><meta charset="utf-8">'
            '<title>Reporte AssemblyScout</title><style>'
            'body{font-family:sans-serif;max-width:1000px;margin:32px auto;color:#18212b}'
            'section{display:inline-block;vertical-align:top;width:46%;margin:1%;padding:14px;border:1px solid #ccd6df;border-radius:8px}'
            'img{width:100%;height:auto;background:#20252b}'
            'pre{white-space:pre-wrap;background:#f3f6f8;padding:14px;border-radius:8px}'
            '</style><h1>Reporte de inspección AssemblyScout</h1><p>Generado: ' +
            html.escape(payload['generado_en']) + '</p>' + rows +
            '<h2>Conclusión de Qwen</h2><pre>' + html.escape(ai_analysis) +
            '</pre></html>')


def normalize_saved_reports(report_root):
    """Migra reportes archivados a las reglas actuales de simulación."""
    root = Path(report_root)
    updated = []
    if not root.exists():
        return updated
    for run_dir in sorted(path for path in root.iterdir()
                          if path.is_dir() and not path.is_symlink() and
                          path.name != '.capturas_temporales'):
        result_path = run_dir / 'resultado.json'
        captures = {station: run_dir / f'celda_{station}.png' for station in (1, 2)}
        if not result_path.is_file() or not all(image.is_file() for image in captures.values()):
            continue
        try:
            payload = json.loads(result_path.read_text(encoding='utf-8'))
        except json.JSONDecodeError:
            continue
        findings = {}
        for station, image_path in captures.items():
            frame = cv2.imread(str(image_path))
            if frame is None:
                break
            finding = classify_simulated_piece(frame)
            finding['descripcion'] = describe_station_result(station, finding['resultado'])
            findings[station] = finding
        if len(findings) != 2:
            continue
        payload['celdas'] = {str(station): findings[station] for station in sorted(findings)}
        payload['normalizado_con_reglas'] = '2026-11-30'
        analysis = payload.get('analisis_vlm_local', '')
        result_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        (run_dir / 'reporte.html').write_text(
            render_report_html(payload, findings, analysis), encoding='utf-8')
        updated.append(run_dir)
    return updated


class InspectionReporter(Node):
    """Espera la postura de cada estación, captura Yuji y reporta al final."""

    def __init__(self):
        super().__init__('inspection_reporter')
        self.declare_parameter('report_root', str(Path.home() / 'assemblyscout_ws' / 'reports'))
        self.declare_parameter('capture_settle_sec', 3.0)
        self.bridge = CvBridge()
        self.latest_frame = None
        self.pending_station = None
        self.pending_since = None
        self.captures = {}
        self.findings = {}
        self.analyses = {}
        self.analysis_jobs = {}
        self.analysis_executor = ThreadPoolExecutor(max_workers=1)
        self.report_started = False
        self.current_station = None
        self.create_subscription(Image, '/assemblyscout/arm/camera/image', self.image_callback, 10)
        self.create_subscription(String, '/assemblyscout/mission/status', self.status_callback, 10)
        self.create_timer(0.2, self.capture_if_ready)

    def image_callback(self, message):
        try:
            self.latest_frame = self.bridge.imgmsg_to_cv2(message, desired_encoding='bgr8')
        except Exception as error:
            self.get_logger().warning(f'No se pudo leer la cámara de inspección: {error}')

    def status_callback(self, message):
        try:
            status = json.loads(message.data)
            station = status.get('inspection_station')
            phase = status.get('phase')
            if phase == 'inspeccion_estacion' and station in (1, 2):
                if station != self.current_station and station not in self.captures:
                    self.pending_station = station
                    self.pending_since = time.monotonic()
                self.current_station = station
            elif phase != 'inspeccion_estacion':
                self.current_station = None
        except (TypeError, ValueError, json.JSONDecodeError):
            return

    def capture_if_ready(self):
        root = Path(self.get_parameter('report_root').value)
        self.finish_report_when_ready(root)
        if (self.pending_station is None or self.latest_frame is None or
                time.monotonic() - self.pending_since <
                self.get_parameter('capture_settle_sec').value):
            return
        station = self.pending_station
        staging = root / '.capturas_temporales'
        staging.mkdir(parents=True, exist_ok=True)
        image_path = staging / f'celda_{station}.png'
        cv2.imwrite(str(image_path), self.latest_frame)
        self.captures[station] = image_path
        self.findings[station] = classify_simulated_piece(self.latest_frame)
        self.findings[station]['descripcion'] = describe_station_result(
            station, self.findings[station]['resultado'])
        # Mantiene bajo el uso de RAM: primero la celda 1 y luego la 2.
        self.analysis_jobs[station] = self.analysis_executor.submit(
            ask_local_vlm, {station: image_path}, {station: self.findings[station]})
        self.pending_station = None
        self.pending_since = None
        self.get_logger().info(
            f'Captura de celda {station}: {self.findings[station]["descripcion"]}.')
        self.finish_report_when_ready(root)

    def finish_report_when_ready(self, root):
        if self.report_started or set(self.captures) != {1, 2}:
            return
        for station, job in self.analysis_jobs.items():
            if not job.done():
                return
            try:
                self.analyses[station] = job.result()
            except Exception as error:
                self.analyses[station] = f'Análisis local no disponible: {error}'
        self.report_started = True
        combined_analysis = '\n\n'.join(
            f'Celda {station}:\n{self.analyses[station]}' for station in sorted(self.analyses))
        report_dir = write_report(root, self.captures, self.findings, combined_analysis)
        self.get_logger().info(f'Reporte terminado: {report_dir / "reporte.html"}')
        self.captures = {}
        self.findings = {}
        self.analyses = {}
        self.analysis_jobs = {}
        self.report_started = False


def main(args=None):
    rclpy.init(args=args)
    node = InspectionReporter()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.analysis_executor.shutdown(wait=False, cancel_futures=True)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
