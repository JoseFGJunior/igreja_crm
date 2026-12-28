"""Extend the project's XLSX writer with native date/time cells and styles.

Names and locations remain inline strings, including values starting with '='.
They are never stored as formulas or interpreted as external links.
"""
from datetime import date
from io import BytesIO
import re
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from apps.core.views import build_xlsx

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
ET.register_namespace('', NS)


def texto_xml(value):
    # XML 1.0 cannot represent these characters, even in an inline string.
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', '', value)

STYLES = f'''<styleSheet xmlns="{NS}">
<numFmts count="2"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/><numFmt numFmtId="165" formatCode="hh:mm"/></numFmts>
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF173B52"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'''


def exportar_xlsx(registros):
    rows = [['Data', 'Hora', 'Voluntário', 'Local']]
    for registro in registros:
        # Excel's 1900 epoch (for modern dates), and fractions of a day.
        serial = (registro.data - date(1899, 12, 30)).days
        hora = registro.hora
        rows.append([serial, (hora.hour * 3600 + hora.minute * 60 + hora.second) / 86400,
                     texto_xml(registro.voluntario), texto_xml(registro.local)])
    original = build_xlsx(rows, sheet_name='Voluntários')
    output = BytesIO()
    with ZipFile(original) as source, ZipFile(output, 'w', ZIP_DEFLATED) as target:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename == 'xl/worksheets/sheet1.xml':
                sheet = ET.fromstring(content)
                cols = ET.Element(f'{{{NS}}}cols')
                for index, width in enumerate((14, 10, 38, 48), 1):
                    ET.SubElement(cols, f'{{{NS}}}col', min=str(index), max=str(index), width=str(width), customWidth='1')
                sheet.insert(0, cols)
                for row_index, row in enumerate(sheet.find(f'{{{NS}}}sheetData')):
                    for column, cell in enumerate(row):
                        if row_index == 0:
                            cell.set('s', '1')
                        elif column < 2:
                            cell.clear()
                            cell.set('r', f'{"AB"[column]}{row_index + 1}')
                            cell.set('s', str(column + 2))
                            ET.SubElement(cell, f'{{{NS}}}v').text = str(rows[row_index][column])
                content = ET.tostring(sheet, encoding='utf-8', xml_declaration=True)
            elif item.filename == '[Content_Types].xml':
                content = content.replace(b'</Types>', b'<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
            elif item.filename == 'xl/_rels/workbook.xml.rels':
                content = content.replace(b'</Relationships>', b'<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
            target.writestr(item.filename, content)
        target.writestr('xl/styles.xml', STYLES)
    return output.getvalue()
