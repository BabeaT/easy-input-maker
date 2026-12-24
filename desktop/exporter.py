"""Write one day of dictations as Markdown or Word. No third-party packages."""
import zipfile
from xml.sax.saxutils import escape

SKIP = {"cancel", "recording"}


def entries_for_export(entries):
    """Oldest first, without cancelled or empty ones."""
    keep = [e for e in entries if e["status"] not in SKIP and (e["text"] or e["raw"]).strip()]
    return sorted(keep, key=lambda e: e["ts"])


def heading(e):
    return e["time"] + (f" · {e['app']}" if e["app"] else "")


def markdown(day, entries):
    out = [f"# {day}", ""]
    for e in entries:
        body = (e["text"] or e["raw"]).strip()
        # Two trailing spaces keep the line breaks of a script.
        out += [f"## {heading(e)}", "", "  \n".join(body.splitlines()), ""]
    return "\n".join(out)


_TYPES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
          'wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.'
          'wordprocessingml.styles+xml"/></Types>')
_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
         '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
         'officeDocument" Target="word/document.xml"/></Relationships>')
_DOC_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
             'styles" Target="styles.xml"/></Relationships>')
_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_FONT = '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/>'


def _style(sid, name, size, extra=""):
    return (f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/>'
            f'<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:keepNext/>'
            f'<w:spacing w:before="280" w:after="80"/>{extra}</w:pPr>'
            f'<w:rPr><w:b/><w:sz w:val="{size}"/></w:rPr></w:style>')


_STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           f'<w:styles {_W}><w:docDefaults><w:rPrDefault><w:rPr>{_FONT}<w:sz w:val="24"/></w:rPr></w:rPrDefault>'
           '</w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>'
           '<w:pPr><w:spacing w:after="80" w:line="340" w:lineRule="auto"/></w:pPr></w:style>'
           + _style("Heading1", "heading 1", 36, '<w:outlineLvl w:val="0"/>')
           + _style("Heading2", "heading 2", 26, '<w:outlineLvl w:val="1"/>') + '</w:styles>')


def _xml_text(text):
    """Drop characters XML cannot carry."""
    return escape("".join(c for c in text if c == "\t" or c >= " "))


def _p(text, style=None):
    props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f'<w:p>{props}<w:r><w:t xml:space="preserve">{_xml_text(text)}</w:t></w:r></w:p>'


def docx(path, day, entries):
    body = [_p(day, "Heading1")]
    for e in entries:
        body.append(_p(heading(e), "Heading2"))
        body += [_p(line) for line in (e["text"] or e["raw"]).strip().splitlines()]
    page = ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
            '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" '
            'w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>')
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           f'<w:document {_W}><w:body>{"".join(body)}{page}</w:body></w:document>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in (("[Content_Types].xml", _TYPES), ("_rels/.rels", _RELS), ("word/document.xml", doc),
                           ("word/_rels/document.xml.rels", _DOC_RELS), ("word/styles.xml", _STYLES)):
            z.writestr(name, data)


def export(folder, day, entries, kind):
    entries = entries_for_export(entries)
    if not entries:
        raise ValueError("这天没有可以导出的内容")
    folder.mkdir(parents=True, exist_ok=True)
    n, path = 1, folder / f"{day}.{kind}"
    while path.exists():  # never overwrite an earlier export the user may have edited
        n += 1
        path = folder / f"{day}-{n}.{kind}"
    if kind == "docx":
        docx(path, day, entries)
    elif kind == "md":
        path.write_text(markdown(day, entries), encoding="utf-8")
    else:
        raise ValueError("未知导出格式")
    return path
