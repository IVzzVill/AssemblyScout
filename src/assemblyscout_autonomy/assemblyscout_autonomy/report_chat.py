"""Chat local para consultar todos los reportes de inspección archivados."""

import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path
import tkinter as tk
from tkinter import scrolledtext

import rclpy
from rclpy.node import Node

from .inspection_reporter import normalize_saved_reports


SYSTEM_PROMPT = '''Eres el asistente de calidad de AssemblyScout. Responde sólo usando
el historial de reportes proporcionado. Puedes comparar fechas, contar hallazgos,
identificar patrones y explicar criticidad. Si la información no alcanza, dilo
claramente. La clasificación determinista registrada en cada reporte es la fuente
de verdad. Escribe en español, de forma clara y breve. No uses Markdown, asteriscos,
negritas ni listas con símbolos. No inventes inspecciones.'''


def load_history(report_root):
    """Carga el historial normalizado; los IDs internos no se muestran al operador."""
    root = Path(report_root)
    reports = []
    if not root.exists():
        return reports
    for folder in sorted((entry for entry in root.iterdir()
                          if entry.is_dir() and not entry.is_symlink()), reverse=True):
        result_path = folder / 'resultado.json'
        if not result_path.is_file():
            continue
        try:
            report = json.loads(result_path.read_text(encoding='utf-8'))
        except json.JSONDecodeError:
            continue
        report['_archivo'] = folder.name
        reports.append(report)
    return reports


def history_context(reports):
    records = []
    for report in reports:
        cells = report.get('celdas', {})
        record = {'fecha': report.get('generado_en', 'sin fecha'), 'celdas': {}}
        for station in ('1', '2'):
            cell = cells.get(station, {})
            record['celdas'][station] = {
                'resultado': cell.get('resultado'),
                'criticidad': cell.get('criticidad'),
                'descripcion': cell.get('descripcion'),
            }
        records.append(record)
    return json.dumps(records, ensure_ascii=False, indent=2)


def ask_report_agent(question, reports, endpoint='http://127.0.0.1:11434/api/chat'):
    """Consulta Qwen con los datos persistidos de todos los reportes."""
    if not reports:
        return 'Aún no hay reportes de inspección guardados para consultar.'
    prompt = f'{SYSTEM_PROMPT}\n\nHISTORIAL DE REPORTES:\n{history_context(reports)}\n\nPregunta: {question}'
    body = json.dumps({
        'model': 'qwen3-vl:2b-instruct', 'stream': False,
        'messages': [{'role': 'user', 'content': prompt}],
        'options': {'temperature': 0, 'num_predict': 250, 'num_ctx': 4096},
    }).encode('utf-8')
    request = urllib.request.Request(endpoint, data=body, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            result = json.loads(response.read().decode('utf-8'))
        answer = result.get('message', {}).get('content', '').strip()
        # Qwen puede insistir en Markdown aunque se le pida texto plano.
        answer = re.sub(r'[*_`]+', '', answer)
        return answer or 'Qwen no devolvió una respuesta para esta consulta.'
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        return f'El agente local no está disponible: {error}'


class ReportChat(Node):
    def __init__(self):
        super().__init__('report_chat')
        self.declare_parameter('report_root', str(Path.home() / 'assemblyscout_ws' / 'reports'))
        self.root_path = Path(self.get_parameter('report_root').value)
        self.reports = []
        self.window = tk.Tk()
        self.window.title('AssemblyScout · Consulta de reportes')
        self.window.geometry('680x520')
        self.window.minsize(560, 420)
        self.window.configure(bg='#1b222b')
        self._build_window()
        self.refresh_history()

    def _build_window(self):
        title = tk.Label(self.window, text='Consulta de reportes', bg='#1b222b', fg='white',
                         font=('Sans', 17, 'bold'))
        title.pack(anchor='w', padx=16, pady=(14, 2))
        self.subtitle = tk.Label(self.window, bg='#1b222b', fg='#b9c4d0', anchor='w')
        self.subtitle.pack(fill='x', padx=16, pady=(0, 10))
        self.conversation = scrolledtext.ScrolledText(self.window, wrap=tk.WORD,
            height=14, bg='#10151b', fg='#edf2f7', insertbackground='white',
            font=('Sans', 11), relief='flat', padx=12, pady=12)
        self.conversation.insert('end', 'Hola. Puedo consultar todo el historial de inspecciones.\n\n')
        self.conversation.configure(state='disabled')
        self.conversation.pack(fill='both', expand=True, padx=16, pady=4)
        bottom = tk.Frame(self.window, bg='#1b222b')
        bottom.pack(fill='x', padx=16, pady=(8, 16))
        tk.Label(bottom, text='Escribe tu pregunta:', bg='#1b222b', fg='#b9c4d0',
                 font=('Sans', 10)).pack(anchor='w', pady=(0, 4))
        input_row = tk.Frame(bottom, bg='#1b222b')
        input_row.pack(fill='x')
        self.entry = tk.Entry(input_row, bg='#f4f7fa', fg='#18212b', font=('Sans', 11))
        self.entry.pack(side='left', fill='x', expand=True, ipady=8)
        self.entry.bind('<Return>', lambda _event: self.submit_question())
        self.send = tk.Button(input_row, text='Preguntar', command=self.submit_question,
                              bg='#12a7e0', fg='white', relief='flat', padx=14, pady=7)
        self.send.pack(side='left', padx=(8, 0))
        tk.Button(input_row, text='Actualizar', command=self.refresh_history,
                  bg='#344554', fg='white', relief='flat', padx=12, pady=7).pack(side='left', padx=(8, 0))

    def append(self, label, content):
        self.conversation.configure(state='normal')
        self.conversation.insert('end', f'{label}\n{content}\n\n')
        self.conversation.see('end')
        self.conversation.configure(state='disabled')

    def refresh_history(self):
        normalize_saved_reports(self.root_path)
        self.reports = load_history(self.root_path)
        self.subtitle.configure(text=f'{len(self.reports)} reporte(s) cargado(s) automáticamente')

    def submit_question(self):
        question = self.entry.get().strip()
        if not question:
            return
        self.entry.delete(0, 'end')
        self.append('Tú', question)
        self.send.configure(state='disabled', text='Consultando…')
        threading.Thread(target=self._answer, args=(question,), daemon=True).start()

    def _answer(self, question):
        self.refresh_history()
        answer = ask_report_agent(question, self.reports)
        self.window.after(0, lambda: self._show_answer(answer))

    def _show_answer(self, answer):
        self.append('Agente AssemblyScout', answer)
        self.send.configure(state='normal', text='Preguntar')


def main(args=None):
    rclpy.init(args=args)
    node = ReportChat()
    try:
        node.window.mainloop()
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
