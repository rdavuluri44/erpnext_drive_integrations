"""An attachment as pictures, page by page (P414): the file itself never leaves the server, and the reader's mail address lies faint over
every page. A picture on a screen can still be photographed; the address then says whose screen it was.
"""
import io
import os
import threading

from erpnext_drive_integrations.outside_access import rules

_ONE = threading.Lock()       # PDFium does one thing at a time in a process


def read(path, folders):
    """The bytes of a stored file that lies in one of these folders and nowhere else."""
    real = os.path.realpath(path)
    if not any(os.path.commonpath([real, os.path.realpath(folder)]) == os.path.realpath(folder) for folder in folders if _same_drive(real, folder)):
        raise rules.Refused('file_not_here')
    try:
        if os.path.getsize(real) > rules.FILE_BYTES:
            raise rules.Refused('file_not_shown')
        with open(real, 'rb') as file:
            return file.read()
    except OSError:
        raise rules.Refused('file_not_here') from None


def _same_drive(path, folder):
    return os.path.splitdrive(path)[0].lower() == os.path.splitdrive(os.path.realpath(folder))[0].lower()


def page(data, number, person):
    """(the page as JPEG, how many pages). What cannot be made into a picture is refused, never handed over as it is."""
    try:
        picture, count = _pdf(data, number) if data[:1024].lstrip()[:5] == b'%PDF-' else _picture(data, number)
        picture.thumbnail((rules.SIDE, rules.SIDE))
        out = io.BytesIO()
        _over(picture.convert('RGB'), person).save(out, 'JPEG', quality=80)
        return out.getvalue(), count
    except rules.Refused:
        raise
    except Exception:  # noqa: BLE001 - a damaged or strange file
        raise rules.Refused('file_not_shown') from None


def _number(number, count):
    if not 0 <= number < count:
        raise rules.Refused('file_not_shown')


def _pdf(data, number):
    import pypdfium2
    with _ONE:
        paper = pypdfium2.PdfDocument(data)
        try:
            count = len(paper)
            _number(number, count)
            sheet = paper[number]
            return sheet.render(scale=min(4, rules.SIDE / max(1, *sheet.get_size()))).to_pil().copy(), count
        finally:
            paper.close()


def _picture(data, number):
    from PIL import Image, ImageOps
    picture = Image.open(io.BytesIO(data), formats=('JPEG', 'PNG', 'WEBP', 'BMP', 'TIFF'))
    count = getattr(picture, 'n_frames', 1)
    _number(number, count)
    picture.seek(number)
    if picture.width * picture.height > rules.PIXELS:
        raise rules.Refused('file_not_shown')
    return ImageOps.exif_transpose(picture).convert('RGB'), count


def _over(picture, person):
    from PIL import Image, ImageDraw, ImageFont
    size = max(14, picture.width // 45)
    font = ImageFont.load_default(size)
    side = int((picture.width ** 2 + picture.height ** 2) ** 0.5) + 1
    layer = Image.new('L', (side, side), 0)
    draw = ImageDraw.Draw(layer)
    wide = int(draw.textlength(person, font=font)) + size * 4
    for i, y in enumerate(range(0, side, size * 6)):
        for x in range(-(i % 2) * wide // 2, side, wide):
            draw.text((x, y), person, fill=60, font=font)
    layer = layer.rotate(30)
    left, top = (side - picture.width) // 2, (side - picture.height) // 2
    picture.paste((90, 90, 90), (0, 0), layer.crop((left, top, left + picture.width, top + picture.height)))
    return picture
