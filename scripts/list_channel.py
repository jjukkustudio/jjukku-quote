#!/usr/bin/env python3
"""채널 영상 목록을 ytInitialData + continuation으로 끝까지 긁는다.

사용: python3 list_channel.py <handle> <latest|popular> <max_items> <out.tsv>
출력: videoId \t 길이(mm:ss) \t 공개시점(3일 전) \t 조회수 \t 제목
"""
import json, re, sys, time, urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
BASE = "https://www.youtube.com/youtubei/v1/browse"
CTX = {"client": {"clientName": "WEB", "clientVersion": "2.20241210.00.00",
                  "hl": "ko", "gl": "KR"}}


def get(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.6"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode("utf-8", "replace")


def post(token):
    body = json.dumps({"context": CTX, "continuation": token}).encode()
    req = urllib.request.Request(BASE + "?prettyPrint=false", data=body, headers={
        "User-Agent": UA, "Content-Type": "application/json",
        "Accept-Language": "ko-KR,ko;q=0.9", "X-Youtube-Client-Name": "1",
        "X-Youtube-Client-Version": "2.20241210.00.00"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def txt(node):
    if not node:
        return ""
    if "simpleText" in node:
        return node["simpleText"]
    return "".join(r.get("text", "") for r in node.get("runs", []))


def parse_lockup(v):
    md = (v.get("metadata") or {}).get("lockupMetadataViewModel") or {}
    title = ((md.get("title") or {}).get("content")) or ""
    dur, views, pub = "", "", ""
    rows = (((md.get("metadata") or {}).get("contentMetadataViewModel") or {})
            .get("metadataRows") or [])
    parts = []
    for row in rows:
        for p in row.get("metadataParts") or []:
            parts.append((p.get("accessibilityLabel") or (p.get("text") or {}).get("content") or ""))
    for p in parts:
        if "조회수" in p:
            views = p.replace("조회수", "").replace("회", "").strip()
        elif re.search(r"(전|어제|오늘|방금)", p) and not dur:
            pub = p
    # 길이: 썸네일 배지
    try:
        ov = v["contentImage"]["thumbnailViewModel"]["overlays"]
        for o in ov:
            b = (((o.get("thumbnailBottomOverlayViewModel") or {}).get("badges")) or [])
            for x in b:
                t = ((x.get("thumbnailBadgeViewModel") or {}).get("text") or "")
                if re.match(r"^\d+(:\d\d)+$", t):
                    dur = t
    except (KeyError, TypeError):
        pass
    return {"id": v.get("contentId", ""), "title": title, "dur": dur,
            "pub": pub, "views": views}


def walk_items(obj, out):
    if isinstance(obj, dict):
        for key, renderer in (("videoRenderer", "video"), ("gridVideoRenderer", "grid")):
            if key in obj:
                v = obj[key]
                out.append({"id": v.get("videoId", ""), "title": txt(v.get("title")),
                            "dur": txt(v.get("lengthText")), "pub": txt(v.get("publishedTimeText")),
                            "views": txt(v.get("viewCountText"))})
        if "lockupViewModel" in obj:
            lv = obj["lockupViewModel"]
            if lv.get("contentType", "LOCKUP_CONTENT_TYPE_VIDEO").endswith("VIDEO"):
                out.append(parse_lockup(lv))
        for v in obj.values():
            walk_items(v, out)
    elif isinstance(obj, list):
        for v in obj:
            walk_items(v, out)


def find_continuation(obj):
    if isinstance(obj, dict):
        if "continuationCommand" in obj:
            return obj["continuationCommand"].get("token")
        for v in obj.values():
            t = find_continuation(v)
            if t:
                return t
    elif isinstance(obj, list):
        for v in obj:
            t = find_continuation(v)
            if t:
                return t
    return None


def main():
    handle, sort, maxn, out_path = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
    h = handle if handle.startswith("@") else "@" + handle
    url = f"https://www.youtube.com/{h}/videos?hl=ko&gl=KR&view=0&flow=grid"
    if sort == "popular":
        url += "&sort=p"
    html = get(url)
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", html)
    if not m:
        sys.exit("ytInitialData not found")
    data = json.loads(m.group(1))
    items, token = [], find_continuation(data.get("contents", {}))
    walk_items(data, items)
    while token and len(items) < maxn:
        time.sleep(1.2)
        resp = post(token)
        before = len(items)
        walk_items(resp, items)
        token = find_continuation(resp)
        if len(items) == before:
            break
    seen, rows = set(), []
    for it in items:
        if it["id"] and it["id"] not in seen:
            seen.add(it["id"])
            rows.append(it)
    with open(out_path, "w", encoding="utf-8") as f:
        for it in rows[:maxn]:
            f.write("\t".join([it["id"], it["dur"], it["pub"], it["views"], it["title"]]) + "\n")
    print(f"{out_path}: {len(rows[:maxn])} videos")


if __name__ == "__main__":
    main()
