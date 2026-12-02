"""Catalogue of video types. Each type is a recipe: default ratio/length, theme and a sequence of
code-rendered scene styles. The prompt agent picks a type and fills the recipe with the user's script."""

FORMATS = {
    'explainer':   {'name': 'סרטון הסבר', 'icon': '💡', 'desc': 'נושא מורכב בשפה פשוטה, עם כותרות, תרשימים וקריינות', 'ratio': '16:9', 'seconds': 60, 'theme': 'ocean',
                    'intro': 'title', 'body': ['aurora', 'kinetic', 'listicle', 'infographic', 'aurora'], 'outro': 'aurora',
                    'keywords': ['הסבר', 'מסביר', 'איך', 'מה זה', 'explainer', 'explain']},
    'reel':        {'name': 'ריל / שורט', 'icon': '📱', 'desc': 'אנכי, קצבי, טיפוגרפיה קינטית ל-TikTok, Reels ו-Shorts', 'ratio': '9:16', 'seconds': 30, 'theme': 'candy',
                    'intro': 'kinetic', 'body': ['kinetic', 'aurora', 'kinetic', 'listicle'], 'outro': 'title',
                    'keywords': ['ריל', 'רילס', 'שורט', 'טיקטוק', 'tiktok', 'reel', 'shorts', 'סטורי', 'אינסטגרם']},
    'promo':       {'name': 'פרסומת / קידום מוצר', 'icon': '🚀', 'desc': 'הצגת מוצר או שירות עם יתרונות, מספרים וקריאה לפעולה', 'ratio': '16:9', 'seconds': 30, 'theme': 'sunset',
                    'intro': 'title', 'body': ['kinetic', 'listicle', 'infographic', 'compare'], 'outro': 'title',
                    'keywords': ['פרסומת', 'מוצר', 'קידום', 'מבצע', 'שיווק', 'עסק', 'promo', 'ad', 'מותג']},
    'music':       {'name': 'קליפ מוזיקלי', 'icon': '🎵', 'desc': 'ויזואליזציה מגיבה לשיר (מקומי, העלאה או Suno) — מסלול מאסטרקליפ', 'ratio': '9:16', 'seconds': 60, 'theme': 'candy',
                    'intro': 'lyrics', 'body': ['lyrics'], 'outro': 'lyrics', 'music_mode': True,
                    'keywords': ['קליפ מוזיקלי', 'קליפ לשיר', 'קליפ', 'מאסטרקליפ', 'שיר', 'music video', 'song', 'suno']},
    'lyric':       {'name': 'וידאו ליריקה', 'icon': '🎤', 'desc': 'מילות השיר על המסך, שורה אחר שורה, עם פעימה לפי השמע', 'ratio': '16:9', 'seconds': 60, 'theme': 'candy',
                    'intro': 'title', 'body': ['lyrics'], 'outro': 'lyrics',
                    'keywords': ['ליריקה', 'מילים לשיר', 'lyric', 'lyrics']},
    'documentary': {'name': 'דוקומנטרי', 'icon': '🎬', 'desc': 'סרט ארוך בפרקים: ציר זמן, תמונות בתנועה, ציטוטים וקריינות', 'ratio': '16:9', 'seconds': 600, 'theme': 'gold',
                    'intro': 'title', 'body': ['kenburns', 'aurora', 'timeline', 'quote', 'aurora', 'kinetic'], 'outro': 'title',
                    'keywords': ['דוקו', 'דוקומנטרי', 'תיעודי', 'היסטוריה', 'documentary', 'סרט ארוך']},
    'kinetic':     {'name': 'טיפוגרפיה קינטית', 'icon': '✍️', 'desc': 'המילים הן הוויזואל: כל מילה נכנסת בזמן הדיבור', 'ratio': '16:9', 'seconds': 30, 'theme': 'midnight',
                    'intro': 'kinetic', 'body': ['kinetic'], 'outro': 'kinetic',
                    'keywords': ['קינטית', 'טיפוגרפיה', 'kinetic', 'typography', 'טקסט מונפש']},
    'listicle':    {'name': 'רשימת טופ', 'icon': '🔢', 'desc': 'טופ 5 / 10 — מספר גדול לכל פריט עם תנועה ברורה', 'ratio': '9:16', 'seconds': 45, 'theme': 'mint',
                    'intro': 'title', 'body': ['listicle'], 'outro': 'title', 'numbered': True,
                    'keywords': ['טופ', 'רשימה', 'דברים', 'סיבות', 'top', 'list', 'הכי']},
    'data':        {'name': 'אינפוגרפיקה ונתונים', 'icon': '📊', 'desc': 'גרפים, מונים ודונאט מונפשים — רק מנתונים שסופקו', 'ratio': '16:9', 'seconds': 45, 'theme': 'mint',
                    'intro': 'title', 'body': ['infographic', 'aurora', 'infographic', 'compare'], 'outro': 'aurora',
                    'keywords': ['נתונים', 'סטטיסטיקה', 'גרף', 'אינפוגרפיקה', 'דוח', 'data', 'infographic', 'אחוז']},
    'news':        {'name': 'מבזק חדשות', 'icon': '📰', 'desc': 'כותרת תחתונה, טיקר רץ וקצב חדשותי', 'ratio': '16:9', 'seconds': 45, 'theme': 'ocean',
                    'intro': 'title', 'body': ['news'], 'outro': 'news',
                    'keywords': ['חדשות', 'מבזק', 'עדכון', 'news', 'דיווח']},
    'tutorial':    {'name': 'מדריך צעד אחר צעד', 'icon': '🧭', 'desc': 'שלבים ממוספרים, כל שלב בסצנה משלו', 'ratio': '16:9', 'seconds': 90, 'theme': 'ocean',
                    'intro': 'title', 'body': ['listicle'], 'outro': 'aurora', 'numbered': True,
                    'keywords': ['מדריך', 'שלבים', 'צעד', 'הדרכה', 'tutorial', 'how to', 'לימוד']},
    'course':      {'name': 'שיעור / קורס ארוך', 'icon': '🎓', 'desc': 'שיעור ארוך בפרקים: כותרות פרק, הסבר, סיכום', 'ratio': '16:9', 'seconds': 1200, 'theme': 'midnight',
                    'intro': 'title', 'body': ['aurora', 'kinetic', 'listicle', 'infographic', 'quote'], 'outro': 'title',
                    'keywords': ['שיעור', 'קורס', 'הרצאה', 'course', 'lesson', 'lecture']},
    'story':       {'name': 'סיפור / ילדים', 'icon': '🧸', 'desc': 'סיפור מאויר בתיאטרון קרטון או ציור, עם קריינות', 'ratio': '16:9', 'seconds': 120, 'theme': 'sunset',
                    'intro': 'title', 'body': ['cardboard', 'painted', 'cardboard', 'quote'], 'outro': 'title',
                    'keywords': ['סיפור', 'ילדים', 'אגדה', 'מעשייה', 'story', 'kids', 'בובות']},
    'trailer':     {'name': 'טריילר', 'icon': '🎞️', 'desc': 'קצב מהיר, ספירה לאחור, כותרות דרמטיות', 'ratio': '16:9', 'seconds': 30, 'theme': 'mono',
                    'intro': 'countdown', 'body': ['kinetic', 'title', 'kinetic', 'cinema3d'], 'outro': 'title',
                    'keywords': ['טריילר', 'טיזר', 'trailer', 'teaser', 'פרומו']},
    'quote':       {'name': 'ציטוט והשראה', 'icon': '❝', 'desc': 'ציטוטים במכונת כתיבה על רקע זורם', 'ratio': '1:1', 'seconds': 20, 'theme': 'gold',
                    'intro': 'quote', 'body': ['quote'], 'outro': 'quote',
                    'keywords': ['ציטוט', 'השראה', 'מוטיבציה', 'quote', 'inspiration', 'משפט']},
    'slideshow':   {'name': 'מצגת תמונות', 'icon': '🖼️', 'desc': 'התמונות שלכם בתנועת קן ברנס עם כותרות זכוכית', 'ratio': '16:9', 'seconds': 60, 'theme': 'midnight',
                    'intro': 'title', 'body': ['kenburns'], 'outro': 'title',
                    'keywords': ['מצגת', 'תמונות', 'אלבום', 'slideshow', 'photos', 'זיכרונות']},
    'podcast':     {'name': 'אודיוגרם לפודקאסט', 'icon': '🎙️', 'desc': 'קטע מפודקאסט עם גל קול מגיב וכתוביות', 'ratio': '1:1', 'seconds': 60, 'theme': 'midnight',
                    'intro': 'lyrics', 'body': ['lyrics'], 'outro': 'title',
                    'keywords': ['פודקאסט', 'podcast', 'אודיוגרם', 'ראיון']},
    'event':       {'name': 'הזמנה לאירוע', 'icon': '🎉', 'desc': 'הזמנה מונפשת: כותרת, תאריך, מקום וספירה לאחור', 'ratio': '9:16', 'seconds': 20, 'theme': 'gold',
                    'intro': 'title', 'body': ['aurora', 'countdown'], 'outro': 'title',
                    'keywords': ['הזמנה', 'אירוע', 'חתונה', 'יום הולדת', 'בר מצווה', 'כנס', 'event', 'invitation']},
    'cinema3d':    {'name': 'תלת-ממד קולנועי', 'icon': '🧊', 'desc': 'רינדור תלת-ממדי פרוצדורלי עם מצלמה, אור וחלקיקים', 'ratio': '16:9', 'seconds': 30, 'theme': 'midnight',
                    'intro': 'title', 'body': ['cinema3d', 'cinema3d', 'kinetic'], 'outro': 'title',
                    'keywords': ['תלת', 'תלת-ממד', '3d', 'קולנועי', 'cinematic']},
    'realistic':   {'name': 'גנרטיבי ריאליסטי', 'icon': '🌍', 'desc': 'שוטים ריאליסטיים מספק AI (Veo, Kling, Runway, Meta…) — דורש חיבור והרשאה', 'ratio': '16:9', 'seconds': 30, 'theme': 'midnight',
                    'intro': 'title', 'body': ['aurora'], 'outro': 'title', 'default_mode': 'generative',
                    'keywords': ['ריאליסטי', 'מציאותי', 'realistic', 'photoreal']},
}

MODES = {
    'code':       {'name': 'קוד בלבד', 'desc': 'הכל מרונדר מקומית בקוד — חינם, מהיר, ניתן לעריכה מלאה'},
    'hybrid':     {'name': 'משולב', 'desc': 'קוד לכותרות, טקסט ונתונים + שוטים גנרטיביים מספק חיצוני לחלק מהסצנות'},
    'generative': {'name': 'גנרטיבי בלבד', 'desc': 'כל הסצנות מספק AI חיצוני; הקוד רק מחבר, מוסיף קול, מוזיקה וכתוביות'},
}

THEMES_HE = {'midnight': 'חצות סגול', 'ocean': 'אוקיינוס', 'sunset': 'שקיעה', 'mint': 'מנטה', 'candy': 'סוכריה', 'gold': 'זהב', 'mono': 'מונוכרום'}

VIDEO_PROVIDERS = {'meta': 'Meta AI', 'veo': 'Google Veo', 'kling': 'Kling', 'runway': 'Runway', 'minimax': 'MiniMax Hailuo', 'grok': 'Grok', 'sora': 'Sora', 'midjourney': 'Midjourney'}


def public_catalog():
    return {'formats': [{'id': k, **{x: v[x] for x in ('name', 'icon', 'desc', 'ratio', 'seconds')}} for k, v in FORMATS.items()],
            'modes': [{'id': k, **v} for k, v in MODES.items()],
            'themes': [{'id': k, 'name': v} for k, v in THEMES_HE.items()],
            'video_providers': [{'id': k, 'name': v} for k, v in VIDEO_PROVIDERS.items()]}
