#!/usr/bin/env python3
"""색인된 영상들의 실제 조회수를 시청 페이지에서 읽어 data/raw/views.json에 모은다.

사용: python3 scripts/fetch_views.py [--sleep 0.8]
- 한 번에 한 편씩, 간격을 두고 요청한다(이미 모은 영상은 건너뛴다).
- 결과: {"patch": "2026-12-14", "videos": {videoId: {views, title, published}}}
"""
import json, os, re, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CH = os.path.join(ROOT, "data", "channels", "chimchakman.json")
OUT = os.path.join(ROOT, "data", "raw", "views.json")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
RE_V = [
    re.compile(r'"originalViewCount":"(\d+)"'),
    re.compile(r'"viewCountNumber":"(\d+)"'),
    re.compile(r'조회수 ([0-9][0-9,]*)\s*회'),
]


def get(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.6"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode("utf-8", "replace")


def grab(vid):
    html = get("https://www.youtube.com/watch?v=%s&hl=ko&gl=KR" % vid)
    views = None
    for rx in RE_V:
        m = rx.search(html)
        if m:
            views = int(m.group(1).replace(",", ""))
            break
    m = re.search(r'"accessibilityText":"(\d{4})\. (\d{1,2})\. (\d{1,2})\.\s*"', html)
    pub = ("%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3)))) if m else None
    return {"views": views, "published": pub}


def apply_views(vids, store, patch):
    """모은 조회수를 meta.json·channels/chimchakman.json에 넣는다."""
    meta_path = os.path.join(ROOT, "data", "raw", "meta.json")
    if os.path.exists(meta_path):
        meta = json.load(open(meta_path, encoding="utf-8"))
        for v in meta.get("videos", []):
            e = store.get(v.get("id"))
            if e:
                v["views"] = e["views"]
        meta["viewsAsOf"] = patch
        json.dump(meta, open(meta_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ch = json.load(open(CH, encoding="utf-8"))
    n = 0
    for v in ch.get("videos", []):
        e = store.get(v.get("id"))
        if e:
            v["views"] = e["views"]
            if e.get("published"):
                v["date"] = e["published"]
            n += 1
    ch["viewsAsOf"] = patch
    ch.setdefault("stats", {})["viewsAsOf"] = patch
    json.dump(ch, open(CH, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("반영: %s · %d편 · 기준일 %s" % (os.path.relpath(CH, ROOT), n, patch))


def main():
    sleep = 0.8
    if "--sleep" in sys.argv:
        sleep = float(sys.argv[sys.argv.index("--sleep") + 1])
    ch = json.load(open(CH, encoding="utf-8"))
    vids = ch["videos"]

    data = {"patch": "", "videos": {}}
    if os.path.exists(OUT):
        data = json.load(open(OUT, encoding="utf-8"))
    store = data.get("videos") or {}
    if "--apply" in sys.argv and len(sys.argv) <= 2:
        apply_views(vids, store, data.get("patch") or time.strftime("%Y-%m-%d"))
        sys.exit(0)

    for i, v in enumerate(vids, 1):
        vid = v["id"]
        if store.get(vid, {}).get("views"):
            continue
        try:
            info = grab(vid)
        except Exception as e:  # 네트워크 오류는 남기고 다음 편으로
            print("%2d/%d %s 실패: %s" % (i, len(vids), vid, e), flush=True)
            time.sleep(sleep * 2)
            continue
        if not info["views"]:
            print("%2d/%d %s 조회수 없음" % (i, len(vids), vid), flush=True)
            continue
        store[vid] = {"views": info["views"],
                      "title": v.get("title", ""),
                      "published": info["published"] or v.get("date", "")}
        print("%2d/%d %s %10d %s" % (i, len(vids), vid, info["views"], v.get("title", "")), flush=True)
        data["videos"] = store
        json.dump(data, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        time.sleep(sleep)

    data["videos"] = store
    data["patch"] = data.get("patch") or time.strftime("%Y-%m-%d")
    json.dump(data, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("저장: %s (%d편)" % (OUT, len(store)))
    if "--apply" in sys.argv:
        apply_views(vids, store, data["patch"])


if __name__ == "__main__":
    main()
