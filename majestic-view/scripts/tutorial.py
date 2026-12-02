from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import math,subprocess,sys,tempfile
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from studio.extensions import compose_visual
from studio.core import ff
W,H=1280,720
cards=[('ברוכים הבאים לאולפן','Majestic View 3.0',['שני מסלולים: קליפ מוזיקלי או סרטון הסברה.','התחילו ביצירה מקומית או בחרו ספק חיצוני.','לשימוש חינמי, בחרו במנוע מקומי.']),('הפקה חדשה','CREATE',['הזינו רעיון, תסריט או ליריקס.','בחרו שיר קיים, Suno או מוזיקה מקומית.','בחרו סגנון: תלת־ממד, ציורי או הסברה.']),('איכות ועלויות','QUALITY / BUDGET',['בחרו יחס ממדים ורזולוציה לפי היעד.','אפס אחוז גנרטיבי = רינדור מקומי.','הגבילו בקשות ובדקו יתרות לפני אישור.']),('חדר הבקרה','RENDER / CREDITS',['הפעילו הפקה ועקבו אחר מצב הסצנות.','הקרדיטים מוצגים רק כשיש נתון מהספק.','בסיום הורידו MP4, שיר או הוק.']),('הפרדת ערוצים ומיקס','AUDIO LAB',['העלו שיר ובחרו מודל Demucs.','בחרו ערוצים, שנו עוצמה וחברו מחדש.','נדרשות משקולות מודל להפרדה אמיתית.']),('שינוי מוזיקה באמצעות תווים','MIDI',['המירו ערוץ שמע לתווי MIDI.','שנו גובה, קצב וכלי נגינה וסנתזו מחדש.','שלבו עם הערוצים המקוריים כדי לשמור על הקול.']),('קריינות ומוזיקה','VOICE / MIX',['בחרו ElevenLabs, Cartesia או מנוע מקומי.','בחרו API, MCP או דפדפן שהוגדר מראש.','העלו או הקליטו קול וחברו אותו למוזיקת רקע.']),('פסקול מתמונה או סרטון','VISUAL SOUNDTRACK',['העלו תמונה או וידאו ובחרו מוזיקה מתמונה.','המנוע המקומי מנתח צבע, בהירות ותנועה.','הורידו פסקול WAV וסרטון MP4 משולב.']),('אווטאר וליפסינק','AVATAR',['העלו קול או הקליטו דרך המיקרופון.','אווטאר מצויר מקומי מגיב לעוצמת הדיבור.','לפנים אמיתיות: MuseTalk עם GPU והרשאה.']),('נייד, מחשב ודפדפן','INSTALL / FREE RENDER',['במחשב הפעילו את המנוע ופתחו Chrome או Edge.','לנייד: התקנה מהדפדפן דרך HTTPS מאובטח.','Free Render פועל מקומית בדפדפן ללא קרדיטים.']),('בדיקת מוכנות','READY / MODELS',['בדקו אם המנועים מותקנים ואם המודלים זמינים.','חיבור ספק דורש הרשאה ונתוני חשבון אמיתיים.','שמרו את הקבצים ואל תשלחו מפתחות בצ׳אט.'])]
font='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'; bold='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
def f(n,b=False):return ImageFont.truetype(bold if b else font,n)
with tempfile.TemporaryDirectory() as td:
 p=Path(td); segs=[]
 for i,(title,en,lines) in enumerate(cards):
  im=Image.new('RGB',(W,H),'#0e1325');d=ImageDraw.Draw(im);d.rounded_rectangle((42,35,1238,680),28,fill='#141c32',outline='#35446b',width=2);d.text((78,70),'MAJESTIC VIEW  /  USER GUIDE',font=f(23,True),fill='#76e9ef');d.text((1200,68),f'{i+1:02} / {len(cards):02}',font=f(24),fill='#a5adcb',anchor='ra');d.text((1180,160),title,font=f(51,True),fill='#ffffff',anchor='ra',direction='rtl');d.text((1180,235),en,font=f(24,True),fill='#a78bfa',anchor='ra');
  for j,line in enumerate(lines):
   y=320+j*88;d.rounded_rectangle((82,y-12,1198,y+58),15,fill='#202b46');d.ellipse((1152,y+12,1168,y+28),fill='#70e4ef');d.text((1132,y+5),line,font=f(32),fill='#edf1ff',anchor='ra',direction='rtl')
  d.rounded_rectangle((82,632,1198,642),5,fill='#323c5a');d.rounded_rectangle((82,632,82+1116*(i+1)/len(cards),642),5,fill='#70e4ef');img=p/f'{i:02}.png';im.save(img);seg=p/f'{i:02}.mp4';ff('-loop','1','-i',img,'-t','7','-r','24','-c:v','libx264','-threads','2','-preset','fast','-pix_fmt','yuv420p',seg);segs.append(seg)
 (p/'list.txt').write_text('\n'.join(f"file '{v}'" for v in segs));compose_visual({'bpm':90,'brightness':.45,'key_offset':2},p/'music.wav',len(cards)*7);ff('-f','concat','-safe','0','-i',p/'list.txt','-i',p/'music.wav','-c:v','copy','-c:a','aac','-af','volume=0.25','-shortest','-movflags','+faststart',ROOT/'app/tutorial.mp4')
