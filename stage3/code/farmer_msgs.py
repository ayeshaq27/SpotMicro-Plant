# -*- coding: utf-8 -*-
"""
Farmer messages for Milo, in Urdu (for Uplift AI's voice) plus a short English line.

Used by make_voice_notes.py (on the Mac, to make one voice note per class)
and alert.py (on Milo, to send the WhatsApp message).

The advice is fixed text written ahead of time. It never names a pesticide or a dose,
only "see your agriculture expert". Please proofread the Urdu before the demo.
"""

CROPS_UR = {
    "Apple": "سیب",
    "Blueberry": "بلو بیری",
    "Cherry_(including_sour)": "چیری",
    "Corn_(maize)": "مکئی",
    "Grape": "انگور",
    "Orange": "مالٹے",
    "Peach": "آڑو",
    "Pepper,_bell": "شملہ مرچ",
    "Potato": "آلو",
    "Raspberry": "رس بھری",
    "Soybean": "سویابین",
    "Squash": "کدو",
    "Strawberry": "اسٹرابیری",
    "Tomato": "ٹماٹر",
}

# disease names: the English name written in Urdu script, the way it is usually said
DISEASES_UR = {
    "Apple_scab": "ایپل اسکیب",
    "Black_rot": "بلیک راٹ",
    "Cedar_apple_rust": "سیڈر ایپل رسٹ",
    "Powdery_mildew": "پاؤڈری ملڈیو",
    "Cercospora_leaf_spot Gray_leaf_spot": "گرے لیف اسپاٹ",
    "Common_rust_": "کامن رسٹ",
    "Northern_Leaf_Blight": "ناردرن لیف بلائٹ",
    "Esca_(Black_Measles)": "ایسکا، یعنی بلیک میزلز",
    "Leaf_blight_(Isariopsis_Leaf_Spot)": "لیف بلائٹ",
    "Haunglongbing_(Citrus_greening)": "سٹرس گریننگ",
    "Bacterial_spot": "بیکٹیریل اسپاٹ",
    "Early_blight": "ارلی بلائٹ",
    "Late_blight": "لیٹ بلائٹ",
    "Leaf_Mold": "لیف مولڈ",
    "Septoria_leaf_spot": "سیپٹوریا لیف اسپاٹ",
    "Spider_mites Two-spotted_spider_mite": "اسپائیڈر مائٹس",
    "Target_Spot": "ٹارگٹ اسپاٹ",
    "Tomato_Yellow_Leaf_Curl_Virus": "ییلو لیف کرل وائرس",
    "Tomato_mosaic_virus": "موزیک وائرس",
    "Leaf_scorch": "لیف اسکارچ",
}


def split(class_name):
    crop, disease = class_name.split("___")
    return crop, disease


def slug(class_name):
    """File-safe name, e.g. Potato___Early_blight -> potato_early_blight"""
    s = "".join(ch.lower() if ch.isalnum() else "_" for ch in class_name)
    while "__" in s:
        s = s.replace("__", "_")
    return s.strip("_")


def english(class_name):
    crop, disease = split(class_name)
    crop = crop.replace("_", " ").replace(",", "").replace("(maize)", "").replace("(including sour)", "").strip()
    disease = disease.replace("_", " ").strip()
    return crop, disease


def urdu(class_name):
    """The Urdu sentence Uplift reads out."""
    crop, disease = split(class_name)
    crop_ur = CROPS_UR.get(crop, english(class_name)[0])
    if disease == "healthy":
        return (f"السلام علیکم۔ یہ مائیلو ہے۔ آپ کے {crop_ur} کے پودے کو چیک کیا گیا ہے۔ "
                f"پودا صحت مند نظر آ رہا ہے، کسی بیماری کی علامات نہیں ملیں۔ شکریہ۔")
    disease_ur = DISEASES_UR.get(disease, english(class_name)[1])
    return (f"السلام علیکم۔ یہ مائیلو ہے۔ آپ کے {crop_ur} کے پودے میں {disease_ur} کی علامات نظر آئی ہیں۔ "
            f"براہِ کرم جلد از جلد اپنے زرعی ماہر سے مشورہ کریں۔ شکریہ۔")


def text_message(class_name, confidence):
    """The WhatsApp text: Urdu first, then English."""
    crop, disease = english(class_name)
    pct = f"{confidence:.0%}"
    if disease == "healthy":
        en = f"Milo checked your {crop} plant: it looks healthy ({pct})."
    else:
        en = f"Milo found signs of {disease} on your {crop} plant ({pct}). Please check with your agriculture expert."
    return f"🌱 {urdu(class_name)}\n\n{en}"
