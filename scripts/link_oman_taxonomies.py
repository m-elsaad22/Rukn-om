#!/usr/bin/env python3
"""Create missing Oman taxonomies and link every published post.

Example: «شركة تنظيف شقق في مسقط» gets
  cities             → مسقط
  service_categories → تنظيف شقق + خدمات التنظيف + خدمات التنظيف في مسقط
  categories         → the same three terms in the default WP taxonomy
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from oman_taxonomy_map import (  # noqa: E402
    CITIES,
    CITY_COVERAGE,
    PARENTS,
    combo_desc,
    combo_name,
    combo_slug,
    load_catalog,
    split_slug,
)
from wp_client import DEFAULT_BASE, WP  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PROGRESS = Path("/tmp/oman-taxonomy-link-progress.json")
INDEX_LOCK = threading.Lock()
OMAN_FORM_SNIPPET = r"""
add_filter('the_content', function ($content) {
    if (!is_string($content) || $content === '') {
        return $content;
    }
    $content = str_replace('placeholder="05xxxxxxxx"', 'placeholder="9xxxxxxx"', $content);
    $content = str_replace('data-currency="AED"', 'data-currency="OMR"', $content);
    return $content;
}, 99);

add_action('wp_head', function () {
    if (function_exists('is_category') && is_category()) {
        echo '<meta name="robots" content="noindex,follow" />' . "\n";
    }
}, 1);
""".strip()


def load_progress() -> dict:
    if not PROGRESS.is_file():
        return {"posts": {}}
    try:
        return json.loads(PROGRESS.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"posts": {}}


def save_progress(data: dict) -> None:
    PROGRESS.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def index_terms(wp: WP, route: str) -> dict[str, dict]:
    items = wp.list_all(route, per_page=100, hide_empty="false")
    return {item.get("slug"): item for item in items if item.get("slug")}


def upsert_term(
    wp: WP,
    route: str,
    slug: str,
    name: str,
    description: str,
    parent: int = 0,
    existing: dict[str, dict] | None = None,
) -> int:
    with INDEX_LOCK:
        found = (existing or {}).get(slug)
    payload = {"name": name, "slug": slug, "description": description, "parent": int(parent or 0)}
    if found:
        tid = int(found["id"])
        need_parent = int(found.get("parent") or 0) != int(parent or 0)
        need_desc = not (found.get("description") or "").strip()
        if need_parent or need_desc:
            code, out, _ = wp.post(f"{route}/{tid}", payload)
            if code not in (200, 201):
                raise RuntimeError(f"update {route} {slug} failed {code}: {out}")
        return tid
    code, out, _ = wp.post(route, payload)
    if code in (200, 201) and isinstance(out, dict) and out.get("id"):
        if existing is not None:
            with INDEX_LOCK:
                existing[slug] = out
        return int(out["id"])
    # slug may already exist from a racing create
    code, data, _ = wp.get(route, slug=slug, per_page=20, hide_empty="false")
    if code == 200 and isinstance(data, list):
        for item in data:
            if item.get("slug") == slug:
                if existing is not None:
                    with INDEX_LOCK:
                        existing[slug] = item
                return int(item["id"])
    raise RuntimeError(f"create {route} {slug} failed {code}: {out}")


def ensure_terms(wp: WP) -> dict:
    catalog = load_catalog()
    result = {
        "cities": {},
        "svc_parents": {},
        "svc_leaves": {},
        "svc_combos": {},
        "cat_parents": {},
        "cat_leaves": {},
        "cat_combos": {},
    }

    print("== cities ==", flush=True)
    city_items = wp.list_all("/wp/v2/cities", per_page=100, hide_empty="false")
    by_slug = {t.get("slug"): t for t in city_items}
    for slug, ar in CITIES.items():
        if slug not in by_slug:
            raise RuntimeError(f"missing city {slug}")
        result["cities"][slug] = int(by_slug[slug]["id"])
        print(f"  city {slug} -> {result['cities'][slug]}", flush=True)

    print("== indexing existing terms ==", flush=True)
    svc_index = index_terms(wp, "/wp/v2/service_categories")
    cat_index = index_terms(wp, "/wp/v2/categories")
    print(f"  service_categories={len(svc_index)} categories={len(cat_index)}", flush=True)

    print("== parents ==", flush=True)
    for slug, name, desc in PARENTS:
        result["svc_parents"][slug] = upsert_term(wp, "/wp/v2/service_categories", slug, name, desc, 0, svc_index)
        result["cat_parents"][slug] = upsert_term(wp, "/wp/v2/categories", slug, name, desc, 0, cat_index)
        print(f"  {slug} svc={result['svc_parents'][slug]} cat={result['cat_parents'][slug]}", flush=True)

    jobs = []
    for row in catalog:
        jobs.append(("leaf", row["leaf_slug"], row["leaf"], row["leaf_desc"], row["family"]))
    for fam_slug, fam_name, _desc in PARENTS:
        for city_slug, city_ar in CITIES.items():
            jobs.append(
                (
                    "combo",
                    combo_slug(fam_slug, city_slug),
                    combo_name(fam_name, city_ar),
                    combo_desc(fam_name, city_ar, city_slug),
                    fam_slug,
                )
            )

    print(f"== upsert {len(jobs)} leaf+combo terms ==", flush=True)

    def upsert_pair(job):
        kind, slug, name, desc, fam = job
        sid = upsert_term(wp, "/wp/v2/service_categories", slug, name, desc, result["svc_parents"][fam], svc_index)
        cid = upsert_term(wp, "/wp/v2/categories", slug, name, desc, result["cat_parents"][fam], cat_index)
        return kind, slug, sid, cid

    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(upsert_pair, job) for job in jobs]
        for i, fut in enumerate(as_completed(futs), 1):
            kind, slug, sid, cid = fut.result()
            if kind == "leaf":
                result["svc_leaves"][slug] = sid
                result["cat_leaves"][slug] = cid
            else:
                result["svc_combos"][slug] = sid
                result["cat_combos"][slug] = cid
            if i % 40 == 0 or i == len(jobs):
                print(f"  terms {i}/{len(jobs)} last={slug}", flush=True)

    result["catalog"] = {row["svc"]: row for row in catalog}
    return result


def terms_for_post(slug: str, ids: dict) -> dict | None:
    service, city = split_slug(slug)
    if not city or city not in ids["cities"]:
        return None
    row = ids["catalog"].get(service)
    if not row:
        return None
    fam = row["family"]
    leaf_slug = row["leaf_slug"]
    cslug = combo_slug(fam, city)
    return {
        "service": service,
        "city": city,
        "family": fam,
        "cities": [ids["cities"][city]],
        "service_categories": [
            ids["svc_parents"][fam],
            ids["svc_leaves"][leaf_slug],
            ids["svc_combos"][cslug],
        ],
        "categories": [
            ids["cat_parents"][fam],
            ids["cat_leaves"][leaf_slug],
            ids["cat_combos"][cslug],
        ],
    }


def excerpt_needs_fix(raw: str) -> bool:
    text = (raw or "").rstrip()
    return text.endswith("تغطية حسب الاتفاق:")


def patched_excerpt(raw: str, city: str) -> str:
    cover = CITY_COVERAGE.get(city, CITIES.get(city, ""))
    return f"{(raw or '').rstrip()} {cover}."


def assign_one(wp: WP, post: dict, ids: dict) -> tuple[int, str, str]:
    pid = int(post["id"])
    slug = post.get("slug") or ""
    mapped = terms_for_post(slug, ids)
    if not mapped:
        return pid, slug, "skip-unmapped"
    payload = {
        "cities": mapped["cities"],
        "service_categories": mapped["service_categories"],
        "categories": mapped["categories"],
    }
    excerpt_raw = ""
    ex = post.get("excerpt") or {}
    if isinstance(ex, dict):
        excerpt_raw = ex.get("raw") or ""
    if excerpt_needs_fix(excerpt_raw):
        payload["excerpt"] = patched_excerpt(excerpt_raw, mapped["city"])

    have_city = sorted(post.get("cities") or []) == sorted(payload["cities"])
    have_svc = sorted(post.get("service_categories") or []) == sorted(payload["service_categories"])
    have_cat = sorted(post.get("categories") or []) == sorted(payload["categories"])
    if have_city and have_svc and have_cat and "excerpt" not in payload:
        return pid, slug, "ok-already"

    code, out, _ = wp.post(f"/wp/v2/posts/{pid}", payload)
    if code not in (200, 201):
        payload.pop("categories", None)
        code, out, _ = wp.post(f"/wp/v2/posts/{pid}", payload)
    if code not in (200, 201):
        return pid, slug, f"fail-{code}"
    return pid, slug, "ok"


def upsert_form_snippet(wp: WP) -> None:
    code, data, _ = wp.get("/code-snippets/v1/snippets", per_page=50)
    found = None
    if code == 200 and isinstance(data, list):
        for item in data:
            if item.get("name") == "Rukn Oman localize Kayan forms":
                found = item
                break
    payload = {
        "name": "Rukn Oman localize Kayan forms",
        "desc": "Replace UAE 05 phone placeholder and AED currency on Kayan post forms; noindex default category archives.",
        "code": OMAN_FORM_SNIPPET,
        "scope": "global",
        "active": True,
        "priority": 12,
    }
    if found:
        code, out, _ = wp.request("PUT", f"/code-snippets/v1/snippets/{found['id']}", data=payload)
        print("form snippet update", code, out.get("active") if isinstance(out, dict) else out, flush=True)
    else:
        code, out, _ = wp.post("/code-snippets/v1/snippets", payload)
        print("form snippet create", code, out.get("id") if isinstance(out, dict) else out, flush=True)


def write_report(path: Path, ids: dict, results: list[tuple[int, str, str]]) -> None:
    counts = Counter(status for _pid, _slug, status in results)
    unmapped = [slug for _pid, slug, status in results if status == "skip-unmapped"]
    failed = [(pid, slug, status) for pid, slug, status in results if status.startswith("fail")]
    lines = [
        "# ربط تصنيفات ومدن مقالات عُمان",
        "",
        "المرحلة 1: إنشاء التصنيفات الناقصة مع وصف عربي.",
        "المرحلة 2: ربط كل مقال بمدينته + تصنيف الخدمة + تصنيف العائلة + تصنيف العائلة في المدينة.",
        "المرحلة 3: تصحيح نموذج الهاتف الإماراتي وعملة AED في قوالب كيان.",
        "",
        "## الأعداد",
        "",
        f"- مدن: {len(ids['cities'])}",
        f"- عائلات خدمات: {len(ids['svc_parents'])}",
        f"- تصنيفات خدمة فرعية: {len(ids['svc_leaves'])}",
        f"- تصنيفات عائلة×مدينة: {len(ids['svc_combos'])}",
        f"- نتائج المقالات: {dict(counts)}",
        "",
        "مثال: مقال `apartment-cleaning-muscat` يرتبط بمدينة مسقط، وتصنيف «تنظيف شقق»، وتصنيف «خدمات التنظيف»، وتصنيف «خدمات التنظيف في مسقط».",
        "",
    ]
    if unmapped:
        lines += ["## مقالات بلا مطابقة", ""] + [f"- `{slug}`" for slug in unmapped[:80]] + [""]
    if failed:
        lines += ["## فشل الربط", ""] + [f"- {pid} `{slug}` {status}" for pid, slug, status in failed[:80]] + [""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("WP_BASE", DEFAULT_BASE))
    parser.add_argument("--terms-only", action="store_true")
    parser.add_argument("--skip-snippet", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--report", default=str(ROOT / "docs" / "oman-taxonomy-link-report.md"))
    args = parser.parse_args()

    user = os.environ.get("WP_USER")
    app = os.environ.get("WP_APP_PASSWORD")
    if not user or not app:
        raise SystemExit("Set WP_USER and WP_APP_PASSWORD")
    wp = WP(args.base, user, app)
    code, me, _ = wp.get("/wp/v2/users/me")
    if code != 200:
        raise SystemExit(f"auth failed {code}: {me}")
    print("auth", me.get("slug"), flush=True)

    ids = ensure_terms(wp)
    serializable = {k: v for k, v in ids.items() if k != "catalog"}
    serializable["services"] = {svc: row["family"] for svc, row in ids["catalog"].items()}
    (ROOT / "docs" / "oman-taxonomy-ids.json").write_text(
        json.dumps(serializable, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if not args.skip_snippet:
        upsert_form_snippet(wp)
    if args.terms_only:
        return

    posts = wp.list_all(
        "/wp/v2/posts",
        status="publish",
        per_page=100,
        context="edit",
        _fields="id,slug,cities,service_categories,categories,excerpt",
    )
    print("posts", len(posts), flush=True)
    if args.limit:
        posts = posts[: args.limit]

    progress = load_progress()
    done = progress.setdefault("posts", {})
    pending = [p for p in posts if not str(done.get(str(p.get("id")), "")).startswith("ok")]
    print("pending", len(pending), "already", len(posts) - len(pending), flush=True)

    results = [(int(pid), "", status) for pid, status in done.items()]

    ok = skip = fail = 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(assign_one, wp, p, ids): p for p in pending}
        for i, fut in enumerate(as_completed(futs), 1):
            pid, slug, status = fut.result()
            done[str(pid)] = status
            results.append((pid, slug, status))
            if status.startswith("ok"):
                ok += 1
            elif status.startswith("fail"):
                fail += 1
            else:
                skip += 1
            if i % 25 == 0 or status.startswith("fail"):
                save_progress(progress)
                print(f"  {i}/{len(pending)} last={slug} {status} ok={ok} skip={skip} fail={fail}", flush=True)
    save_progress(progress)
    write_report(Path(args.report), ids, results)
    print("done", Counter(s for _a, _b, s in results), flush=True)


if __name__ == "__main__":
    main()
