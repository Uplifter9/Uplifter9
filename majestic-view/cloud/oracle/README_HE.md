# שרת חינמי ב-Oracle Cloud: דפדפן Chromium (Playwright) + מנוע Majestic View

שרת שפועל כל הזמן, בחינם (Always Free). את החשבון פותחים בעצמכם: Oracle דורשת זהות ואימות כרטיס אשראי, ואף אחד לא יכול לעשות את זה בשבילכם. מרגע שיש חשבון, הכול מותקן לבד.

## הדרך הקלה: מתוך האפליקציה
"עוד" ← **☁️ שרת חינמי משלכם — Oracle Cloud**, ומשם חמישה צעדים:
1. **פתח הרשמה:** יוצרים חשבון Free Tier.
2. **Compute ← Instances ← Create instance:**
   - Image: **Ubuntu 24.04** (או 22.04).
   - Shape: **Ampere ‏VM.Standard.A1.Flex**, ‏2 OCPU ו-12GB (בתוך המכסה החינמית: עד 4 OCPU ו-24GB).
   - Networking: מסמנים "Assign a public IPv4 address". מפתח SSH אפשר לשמור, אבל לא חייבים.
3. **Show advanced options ← Management ← Paste cloud-init script:** בוחרים "📋 העתק סקריפט התקנה" באפליקציה ומדביקים. הסקריפט כולל אסימון פרטי שנוצר בטלפון ונשמר ב-Keystore.
4. **פתיחת פורטים:** Networking ← Virtual cloud networks ← ה-VCN של המכונה ← Security Lists ← Default ← **Add Ingress Rules**:
   - Source CIDR: `0.0.0.0/0`
   - IP Protocol: TCP
   - Destination port range: `80,443`
5. **אחרי כ-10 דקות:** מזינים את ה-Public IP של המכונה ובוחרים "חבר את השרת". האפליקציה מתחברת אל ‎`https://<ip-עם-מקפים>.sslip.io`‎, ובלשונית "🌐 דפדפן" אפשר להתחיל.

## ידנית (בלי האפליקציה)
```bash
# על המכונה (ssh ubuntu@IP):
curl -fsSL https://raw.githubusercontent.com/uplifter9/uplifter9/ccr-ddef892e-3nr2um/majestic-view/cloud/oracle/install.sh | sudo bash
# בסוף מודפסים כתובת ואסימון (האסימון נשמר גם ב-/etc/majestic-view.env)
```
בדפדפן במחשב פותחים את הכתובת ומזינים את האסימון.

## מה מותקן
- Python venv עם המנוע, Playwright ו-**Chromium**, שרץ עם מסך וירטואלי (Xvfb). דפים כמו Google סומכים על דפדפן עם חלון יותר מאשר על דפדפן headless.
- FFmpeg, גופני Noto (כולל עברית ואימוג'י), espeak-ng.
- **Caddy:** תעודת HTTPS אוטומטית (Let's Encrypt) ל-‎`<ip>.sslip.io`‎. המנוע עצמו מאזין רק ל-127.0.0.1.
- שירות systemd בשם `majestic-view`, תחת משתמש מוגבל `mv`, עם הפעלה מחדש אוטומטית.
- swap של 4GB במכונות קטנות.
- הנתונים נשמרים ב-`/var/lib/majestic-view`: ההתחברויות בדפדפן, התוצרים וההורדות.

## תחזוקה
```bash
sudo bash /opt/majestic-view/cloud/oracle/install.sh   # עדכון לגרסה האחרונה; הנתונים וההתחברויות נשמרים
sudo systemctl status majestic-view caddy
sudo journalctl -u majestic-view -n 100
```

## בעיות נפוצות
- **"Out of capacity"** ביצירת מכונת Ampere: נסו שוב מאוחר יותר, או ב-Availability Domain אחר.
- **"חבר את השרת" נכשל:**
  - עברו פחות מ-10 דקות? ההתקנה עוד רצה.
  - אחרת בדקו את שלב 4 (פורטים 80 ו-443).
- **Google אומר "הדפדפן לא מאובטח":** Google מחמיר עם כתובות של מרכזי נתונים, והמערכת לא עוקפת את זה. היכנסו לשירות עם אימייל וסיסמה, או השתמשו במחשב הביתי כמנוע.
- **אבטחה:**
  - בלי האסימון אין גישה לשום דבר.
  - האסימון לא נשלח ב-URL.
  - הדפדפן חסום לכתובות פנימיות ולשירות ה-metadata של הענן.
