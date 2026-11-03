"""Generate a clearly synthetic original and verify its embedded font coverage."""
from pathlib import Path
from fontTools.ttLib import TTFont as InspectFont
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
font_path=Path('public/fonts/noto-sans.woff2')
font=InspectFont(font_path)
chars='ӘәҒғҚқҢңӨөҰұҮүҺһІі'
missing=[x for x in chars if ord(x) not in font.getBestCmap()]
assert not missing, missing
assert all(ord(x) in font.getBestCmap() for x in 'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя')
print('Noto Sans Russian cmap: PASS (66/66 glyphs)')
print('Noto Sans Kazakh cmap: PASS (18/18 glyphs)')
static=instantiateVariableFont(font,{'wght':400,'wdth':100})
static.flavor=None
static.save('/private/tmp/qurylys-noto-static.ttf')
pdfmetrics.registerFont(TTFont('Noto','/private/tmp/qurylys-noto-static.ttf'))
c=canvas.Canvas('public/demo-contract.pdf',pagesize=(595,842),invariant=1)
c.setTitle('Qurylys AI - synthetic demonstration contract')
def text(y,s,size=11,color='#273C3A'):
 c.setFillColor(color);c.setFont('Noto',size);c.drawString(48,842-y,s)
c.setFillColorRGB(.94,.96,.95);c.rect(0,738,595,104,fill=1,stroke=0)
text(40,'Qurylys AI',19)
text(68,'СИНТЕТИЧЕСКИЙ ПРИМЕР • НЕ РЕАЛЬНЫЙ ДОГОВОР',10)
text(121,'ДОГОВОР ПОДРЯДА',15)
text(158,'Номер договора: DEMO-001',12)
text(194,'Все организации, суммы и условия вымышлены.',10)
text(226,'Заказчик: Демо-заказчик')
text(252,'Подрядчик: Демо-подрядчик')
text(303,'Сумма договора: 1 000 000.00 KZT',12)
text(349,'Предмет: демонстрационные строительные работы.')
text(379,'Срок завершения: не указан.')
c.setStrokeColorRGB(.8,.85,.84);c.line(48,414,547,414)
text(456,'Этот файл предназначен только для проверки интерфейса.',10)
text(480,'Выделение источника использует координаты PDF в пунктах.',10)
text(530,'Проверка символов: Әә Ғғ Ққ Ңң Өө Ұұ Үү Һһ Іі',11)
text(788,'Демо-данные · Qurylys AI',9)
c.showPage();c.save()
print('Generated public/demo-contract.pdf (595 x 842 pt, 1 page)')
import pypdfium2 as pdfium
pdf=pdfium.PdfDocument('public/demo-contract.pdf')
pdf[0].render(scale=1.2).to_pil().save('/private/tmp/qurylys-demo.png')
print('Rendered /private/tmp/qurylys-demo.png')
