#!/usr/bin/env python3
"""
make_guide.py - source of assets/COMO_IMPORTAR.pdf, the editor guide (Spanish) on opening the
Editable/ files in DaVinci Resolve (and Premiere). The PDF is written once and kept in the repo;
clip_cutter.py export copies it into each project's Editable/ folder. Edit the text here and
re-run only when the guide changes. No dependencies (tiny PDF writer, built-in Helvetica).
"""
import json, re, sys, textwrap
from pathlib import Path

W, H, M = 595, 842, 56          # A4 in points, margin

class PDF:
    def __init__(self):
        self.pages, self.cur, self.y = [], [], H - M

    def _page(self):
        if self.cur: self.pages.append(self.cur)
        self.cur, self.y = [], H - M

    def text(self, s, size=10.5, bold=False, indent=0, gap=4, color=(0.1, 0.1, 0.12), width=None):
        chars = int((width or (W - 2 * M - indent)) / (size * 0.5))
        lines = textwrap.wrap(s, chars) or [""]
        for ln in lines:
            if self.y < M + size: self._page()
            self.cur.append((ln, size, bold, M + indent, self.y, color))
            self.y -= size * 1.35
        self.y -= gap

    def space(self, h): self.y -= h

    def save(self, path):
        if self.cur: self.pages.append(self.cur)
        objs = ["<< /Type /Catalog /Pages 2 0 R >>", None,
                "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
        kids = []
        for pg in self.pages:
            ops = []
            for ln, size, bold, x, y, c in pg:
                esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                ops.append(f"BT {c[0]} {c[1]} {c[2]} rg /{'F2' if bold else 'F1'} {size} Tf {x:.1f} {y:.1f} Td ({esc}) Tj ET")
            stream = "\n".join(ops).encode("cp1252", "replace")
            objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
            objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] "
                        f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {len(objs)} 0 R >>")
            kids.append(len(objs))
        objs[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
        out, offs = bytearray(b"%PDF-1.4\n"), []
        for i, o in enumerate(objs, 1):
            offs.append(len(out))
            body = o if isinstance(o, bytes) else o.encode("cp1252", "replace")
            out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
        out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
        out += f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        Path(path).write_bytes(bytes(out))

def build(out_pdf: Path):
    p = PDF()
    blue, grey = (0.05, 0.35, 0.75), (0.4, 0.4, 0.45)
    p.text("Cómo abrir los archivos editables en DaVinci Resolve", 18, True, gap=2)
    p.text("Guía para editores · carpeta Editable de cada proyecto", 11, color=grey, gap=14)

    p.text("Qué hay en la carpeta Editable", 13, True, color=blue)
    for f, d in [("<nombre>.fcpxml", "Línea de tiempo para DaVinci Resolve: cortes reales sobre el video original, todos recortables, con marcadores."),
                 ("<nombre>.captions.mov", "Subtítulos animados con transparencia (van en la pista V2)."),
                 ("<nombre>.srt", "Subtítulos de texto simples, por si prefieres los de Resolve."),
                 ("<nombre>.premiere.xml", "La misma línea de tiempo para Adobe Premiere."),
                 ("<nombre>.preview.mp4", "Vista previa para ver el corte sin abrir nada.")]:
        p.text(f"• {f}", bold=True, indent=8, gap=1)
        p.text(d, indent=20, gap=3)
    p.text("Si hay varias versiones (_v2, _v3...), usa la de número más alto salvo que te indiquen otra.", size=9.5, color=grey, gap=12)

    p.text("1. Importar la línea de tiempo", 13, True, color=blue)
    for s in ["Abre DaVinci Resolve y crea un proyecto nuevo (o abre el tuyo).",
              "Menú File > Import > Timeline... y elige el archivo .fcpxml de esta carpeta.",
              "En la ventana que aparece deja marcado \"Automatically import source clips into media pool\" "
              "y acepta. Si Resolve pregunta por la configuración de la línea de tiempo, usa la del archivo "
              "(vertical, mismo tamaño y fps).",
              "Si los clips salen en rojo (Media Offline): en el Media Pool selecciona los clips, clic derecho > "
              "Relink Selected Clips... y elige la carpeta Clips del proyecto para el video, y esta carpeta "
              "Editable para el archivo .captions.mov."]:
        p.text(f"–  {s}", indent=8, gap=3)
    p.space(8)

    p.text("2. Si los subtítulos tapan el video con fondo negro", 13, True, color=blue)
    p.text("El clip .captions.mov trae transparencia y normalmente se ve bien sin hacer nada. Si ves un fondo "
           "negro encima del video, se arregla una sola vez:", gap=4)
    for s in ["En el Media Pool, clic derecho sobre el clip .captions.mov > Clip Attributes...",
              "Pestaña Video > Alpha Mode: elige \"Straight\" (si no cambia nada, prueba \"Premultiplied\").",
              "OK. El fondo negro desaparece y se ve el video debajo."]:
        p.text(f"–  {s}", indent=8, gap=3)
    p.space(8)

    p.text("3. Qué puedes editar", 13, True, color=blue)
    for s in ["V1 / A1: el video cortado. Cada corte es un clip normal: arrastra sus bordes para recuperar o quitar "
              "material (las pausas quitadas siguen en el archivo original).",
              "V2: los subtítulos animados son un solo clip. Puedes moverlo, recortarlo o desactivar la pista "
              "(clic en el ojo/candado de V2) si prefieres otros subtítulos.",
              "Subtítulos de texto: arrastra el .srt del Media Pool a la línea de tiempo para crear una pista de "
              "subtítulos que se puede editar y estilizar en el Inspector.",
              "Marcadores: indican las partes del video (gancho, cuerpo, conclusión) o notas como dónde va B-roll.",
              "Coloca tus gráficos, B-roll, música y efectos en pistas nuevas (V3, A2...) para no tocar el corte base."]:
        p.text(f"–  {s}", indent=8, gap=3)
    p.space(8)

    p.text("4. Adobe Premiere (opcional)", 13, True, color=blue)
    p.text("File > Import y elige el .premiere.xml. Si los subtítulos tapan el video: clic derecho en el clip "
           ".captions.mov > Modify > Interpret Footage > Alpha Channel: marca \"Interpret As Straight\".", indent=8, gap=8)

    p.text("5. Al terminar", 13, True, color=blue)
    p.text("Exporta desde la página Deliver en vertical (por ejemplo 1080x1920, H.264) y guarda el video final en "
           "la carpeta raíz del proyecto como <Proyecto>_v1.mp4, _v2.mp4... No muevas ni renombres los archivos "
           "de Clips ni de esta carpeta: la línea de tiempo los busca por su ruta.", indent=8, gap=8)

    p.save(out_pdf)
    return out_pdf

if __name__ == "__main__":
    # regenerate the bundled guide after editing the text above:
    #   python3 assets/make_guide.py assets/COMO_IMPORTAR.pdf
    print(build(Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("COMO_IMPORTAR.pdf"))))
