"""Tiny .docx writer (Word / LibreOffice / Google Docs): headings, paragraphs, bullets,
tables and pictures. No extra packages, so the app stays light."""

import os
import zipfile
from xml.sax.saxutils import escape

import cv2

EMU = 914400  # per inch


class Docx:
    def __init__(self, font="Calibri"):
        self.body, self.media, self.font = [], [], font

    # -- content --
    def heading(self, text, level=1):
        self.body.append(f'<w:p><w:pPr><w:pStyle w:val="Heading{level}"/></w:pPr>{self._run(text)}</w:p>')

    def para(self, text, bold=False, italic=False, size=None, color=None):
        self.body.append(f"<w:p>{self._run(text, bold, italic, size, color)}</w:p>")

    def bullets(self, items):
        for it in items:
            self.body.append(f'<w:p><w:pPr><w:pStyle w:val="ListBullet"/></w:pPr>{self._run(it)}</w:p>')

    def table(self, header, rows, widths=None):
        n = len(header)
        widths = widths or [int(9000 / n)] * n
        grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)

        def row(cells, head=False):
            tc = []
            for c, w in zip(cells, widths):
                shade = '<w:shd w:val="clear" w:color="auto" w:fill="DCE6F2"/>' if head else ""
                tc.append(f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{shade}</w:tcPr>'
                          f'<w:p>{self._run(str(c), bold=head, size=19)}</w:p></w:tc>')
            return f"<w:tr>{''.join(tc)}</w:tr>"
        b = ('<w:tblBorders>' + "".join(f'<w:{s} w:val="single" w:sz="4" w:color="A6A6A6"/>'
             for s in ("top", "left", "bottom", "right", "insideH", "insideV")) + '</w:tblBorders>')
        self.body.append(f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/>{b}</w:tblPr>'
                         f'<w:tblGrid>{grid}</w:tblGrid>{row(header, True)}'
                         f'{"".join(row(r) for r in rows)}</w:tbl><w:p/>')

    def image(self, path, width_in=6.3, caption=None):
        if not path or not os.path.exists(path):
            return
        img = cv2.imread(path)
        if img is None:
            return
        h, w = img.shape[:2]
        if width_in * h / w > 7.0:                 # tall (portrait) pictures: limit the height
            width_in = 7.0 * w / h
        cx, cy = int(width_in * EMU), int(width_in * EMU * h / w)
        n = len(self.media) + 1
        ext = os.path.splitext(path)[1].lower().lstrip(".") or "png"
        ext = "jpeg" if ext == "jpg" else ext
        self.media.append((f"image{n}.{ext}", path))
        self.body.append(
            f'<w:p><w:r><w:drawing><wp:inline><wp:extent cx="{cx}" cy="{cy}"/>'
            f'<wp:docPr id="{n}" name="Picture {n}"/><a:graphic><a:graphicData '
            f'uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
            f'<pic:nvPicPr><pic:cNvPr id="{n}" name="image{n}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="rId{100 + n}"/><a:stretch><a:fillRect/></a:stretch>'
            f'</pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/>'
            f'</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
            f'</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')
        if caption:
            self.para(caption, italic=True, size=18, color="595959")

    def page_break(self):
        self.body.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')

    # -- output --
    def _run(self, text, bold=False, italic=False, size=None, color=None):
        pr = ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "") + \
             (f'<w:sz w:val="{size}"/>' if size else "") + (f'<w:color w:val="{color}"/>' if color else "")
        return f'<w:r><w:rPr>{pr}</w:rPr><w:t xml:space="preserve">{escape(str(text))}</w:t></w:r>'

    def save(self, path):
        ns = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
              'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
              'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
              'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
              'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
        doc = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {ns}><w:body>'
               f'{"".join(self.body)}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
               f'<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" '
               f'w:footer="567" w:gutter="0"/></w:sectPr></w:body></w:document>')
        f = self.font
        styles = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {ns}>'
                  f'<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="{f}" w:hAnsi="{f}" w:cs="{f}"/>'
                  f'<w:sz w:val="22"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="120" '
                  f'w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
                  f'<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
                  + "".join(f'<w:style w:type="paragraph" w:styleId="Heading{i}"><w:name w:val="heading {i}"/>'
                            f'<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/>'
                            f'<w:spacing w:before="{280 - 60 * i}" w:after="100"/><w:outlineLvl w:val="{i - 1}"/>'
                            f'</w:pPr><w:rPr><w:b/><w:color w:val="1F3864"/><w:sz w:val="{36 - 6 * i}"/></w:rPr></w:style>'
                            for i in (1, 2, 3)) +
                  '<w:style w:type="paragraph" w:styleId="ListBullet"><w:name w:val="List Bullet"/>'
                  '<w:basedOn w:val="Normal"/><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
                  '<w:spacing w:after="60"/></w:pPr></w:style></w:styles>')
        numbering = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:numbering {ns}>'
                     '<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
                     '<w:numFmt w:val="bullet"/><w:lvlText w:val="\u2022"/><w:lvlJc w:val="left"/>'
                     '<w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr></w:lvl></w:abstractNum>'
                     '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')
        rels = ''.join(f'<Relationship Id="rId{101 + i}" Type="http://schemas.openxmlformats.org/'
                       f'officeDocument/2006/relationships/image" Target="media/{n}"/>'
                       for i, (n, _) in enumerate(self.media))
        doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships '
                    'xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                    'relationships/styles" Target="styles.xml"/><Relationship Id="rId2" Type="http://'
                    'schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" '
                    f'Target="numbering.xml"/>{rels}</Relationships>')
        ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.'
              'openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType='
              '"application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" '
              'ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
              '<Default Extension="jpeg" ContentType="image/jpeg"/><Override PartName="/word/document.xml" '
              'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
              '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-'
              'officedocument.wordprocessingml.styles+xml"/><Override PartName="/word/numbering.xml" '
              'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
              '</Types>')
        root = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://'
                'schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="'
                'http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                'Target="word/document.xml"/></Relationships>')
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", ct)
            z.writestr("_rels/.rels", root)
            z.writestr("word/document.xml", doc)
            z.writestr("word/styles.xml", styles)
            z.writestr("word/numbering.xml", numbering)
            z.writestr("word/_rels/document.xml.rels", doc_rels)
            for name, src in self.media:
                z.write(src, f"word/media/{name}")
        return path
