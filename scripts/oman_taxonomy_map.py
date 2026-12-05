#!/usr/bin/env python3
"""Map every Oman service slug to a parent family, leaf name, and descriptions."""

from __future__ import annotations

import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "oman_services.json"

CITIES = {
    "muscat": "مسقط",
    "salalah": "صلالة",
    "nizwa": "نزوى",
    "sohar": "صحار",
    "sur": "صور",
    "al-buraimi": "البريمي",
    "ibri": "عبري",
    "rustaq": "الرستاق",
}

PARENTS: list[tuple[str, str, str]] = [
    ("leak-detection", "كشف التسربات", "كشف تسربات المياه والغاز والتكييف بدون تكسير في مدن سلطنة عُمان، مع تقرير مصوّر بعد المعاينة."),
    ("insulation", "العزل", "عزل أسطح وخزانات وحمامات عزل مائي وحراري يناسب مناخ السلطنة، والتسعير بالريال العُماني بعد المعاينة."),
    ("plumbing", "السباكة والتسليك", "سباكة، تسليك مجاري، سخانات ومضخات مياه داخل مدن سلطنة عُمان بأسعار بالريال العُماني بعد المعاينة."),
    ("ac-electrical", "التكييف والكهرباء", "تركيب وصيانة التكييف، فريون، أعطال كهرباء ولوحات وإنارة في مسقط وباقي مدن التغطية."),
    ("cleaning-services", "خدمات التنظيف", "تنظيف منازل وشقق وفلل ومكاتب وخزانات وواجهات في مسقط وصلالة وباقي مدن سلطنة عُمان."),
    ("pest-control", "مكافحة الحشرات", "مكافحة صراصير ونمل وقوارض وبق الفراش بأمان، مع متابعة بعد التنفيذ داخل السلطنة."),
    ("gardens-pools", "الحدائق والمسابح", "تنسيق حدائق، عشب، ري، مسابح ونوافير وبرجولات في مدن سلطنة عُمان."),
    ("painting-decor", "الصبغ والديكورات", "صبغ داخلي وخارجي، جبس بورد، ورق جدران وأرضيات وتشطيب يناسب مباني السلطنة."),
    ("general-maintenance", "الصيانة العامة", "صيانة منازل ومبانٍ وأجهزة وترميم بفريق واحد داخل سلطنة عُمان بعد معاينة مكتوبة."),
    ("other-services", "خدمات أخرى", "خدمات مساندة خارج الخدمات المنزلية الأساسية الظاهرة في الصفحة الرئيسية، وتُذكر بوضوح في تصنيفها."),
]

FAMILY_RULES: list[tuple[tuple[str, ...], str]] = [
    (("electric-spray-painting",), "painting-decor"),
    (("pool-cleaning",), "gardens-pools"),
    (("water-leak", "gas-leak", "ac-leak", "leak-detection", "pipe-leak"), "leak-detection"),
    (("insulat", "waterproof", "humidity", "soundproof", "tank-lining", "tank-insulation", "bathroom-insulation", "kitchen-insulation"), "insulation"),
    (("plumb", "drain", "septic", "sewer", "water-heater", "water-pump", "water-pumps", "sanitary", "unclog", "water-filters", "ro-plants", "tank-water", "solar-water-heaters"), "plumbing"),
    (("split-ac", "central-ac", "window-ac", "solar-ac", "ac-", "freon", "cooling", "refrigeration", "duct", "air-purification", "electric", "electrician", "wiring", "panel", "lighting", "24h-emergency"), "ac-electrical"),
    (("clean", "steriliz", "marble-polish", "moquette", "sofa", "curtain", "mattress", "ozone", "steam", "chlorine", "disinfection"), "cleaning-services"),
    (("pest", "cockroach", "termite", "bed-bug", "rodent", "ant-control", "mosquito", "fly-control", "crawling-pest", "flying-pest", "flea", "lizard", "scorpion", "snake", "pigeon", "bird-control", "bird-sound"), "pest-control"),
    (("garden", "grass", "landscap", "pool", "irrigation", "pergola", "arbor", "fountain", "waterfall", "shades", "palm", "interlock", "kerbstone", "stone-pathway", "majlis-building", "outdoor-majlis", "outdoor-kitchens", "outdoor-bathrooms", "annex-building"), "gardens-pools"),
    (("paint", "gypsum", "decor", "wallpaper", "plaster", "false-ceiling", "suspended-ceiling", "wall-foam", "parquet", "vinyl", "floor-carpet", "ceramic", "marble-granite", "stone", "epoxy", "finishing"), "painting-decor"),
    (("freight", "shipping", "moving", "packaging", "storage", "piano-moving", "satellite", "sat-dish", "cctv", "elevator", "solar-systems", "home-audio"), "other-services"),
]

NAME_FIX = {
    "palace-cleaning": "شركة تنظيف قصور",
    "domestic-shipping": "شركة شحن داخلي داخل السلطنة",
}

# Leaf slug cannot equal the parent family slug.
LEAF_SLUG_FIX = {
    "general-maintenance": "general-maintenance-work",
}

CITY_COVERAGE = {
    "muscat": "روي ومطرح والقرم والخوير وبوشر والسيب والعامرات",
    "salalah": "الحافة وعوقد والدهاريز وطاقة ومرباط",
    "nizwa": "نزوى وبهلاء وإزكي ومنح وسمائل",
    "sohar": "صحار ومجيس ولوى وشناص",
    "sur": "صور والعيجة ورأس الحد وطيوي",
    "al-buraimi": "البريمي ومحضة والسنينة",
    "ibri": "عبري وينقل وضنك",
    "rustaq": "الرستاق ونخل والعوابي",
}


def family_of(service: str) -> str:
    s = (service or "").lower()
    for keys, fam in FAMILY_RULES:
        if any(k in s for k in keys):
            return fam
    return "general-maintenance"


def leaf_name(name_ar: str) -> str:
    name = re.sub(r"^شركة\s+", "", name_ar)
    name = re.sub(r"^فني\s+", "", name)
    name = re.sub(r"^عامل\s+", "", name)
    return name.strip() or name_ar


def load_catalog() -> list[dict]:
    rows = json.loads(DATA.read_text(encoding="utf-8"))
    out = []
    for row in rows:
        svc = row["svc"]
        name_ar = NAME_FIX.get(svc, row["name_ar"])
        fam = family_of(svc)
        leaf = leaf_name(name_ar)
        out.append(
            {
                "svc": svc,
                "leaf_slug": LEAF_SLUG_FIX.get(svc, svc),
                "name_ar": name_ar,
                "leaf": leaf,
                "family": fam,
                "leaf_desc": (
                    f"{leaf} في سلطنة عُمان: معاينة ميدانية ثم عرض سعر بالريال العُماني "
                    "في مسقط وصلالة وباقي مدن التغطية."
                ),
            }
        )
    return out


def split_slug(slug: str) -> tuple[str, str]:
    slug = (slug or "").strip("/")
    for city in sorted(CITIES, key=len, reverse=True):
        suffix = "-" + city
        if slug.endswith(suffix):
            return slug[: -len(suffix)], city
    return slug, ""


def combo_slug(family: str, city: str) -> str:
    return f"{family}-{city}"


def combo_name(family_ar: str, city_ar: str) -> str:
    return f"{family_ar} في {city_ar}"


def combo_desc(family_ar: str, city_ar: str, city_slug: str) -> str:
    cover = CITY_COVERAGE.get(city_slug, city_ar)
    return (
        f"{family_ar} في {city_ar}: مقالات وخدمات {family_ar} داخل محافظة {city_ar} "
        f"({cover}) بعد معاينة والتسعير بالريال العُماني."
    )
