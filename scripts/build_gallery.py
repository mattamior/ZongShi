#!/usr/bin/env python3
"""Build a static gallery page for the @suikakoori analysis.

Reads data/target/suikakoori/posts-analysis.jsonl, writes thumbnails next to the
page and a self-contained index.html (data embedded as JSON, no external deps).

Usage:
    python3 scripts/build_gallery.py --out docs/suikakoori-20261204
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import statistics as stats
from pathlib import Path

from PIL import Image

CAPTURE = Path("data/target/suikakoori")
MEDIA = CAPTURE / "media"
THUMB_W = 420


def pick_image(post: dict) -> Path | None:
    sid = post["id"]
    candidates = []
    for folder in (MEDIA, MEDIA / "deleted"):
        candidates += sorted(folder.glob(f"{sid}_*_poster.jpg"))
        candidates += sorted(folder.glob(f"{sid}_1.jpg"))
    return candidates[0] if candidates else None


def make_thumb(source: Path, dest: Path) -> None:
    if dest.exists() and dest.stat().st_mtime >= source.stat().st_mtime:
        return
    with Image.open(source) as image:
        image = image.convert("RGB")
        ratio = THUMB_W / image.width
        resized = image.resize((THUMB_W, max(1, int(image.height * ratio))), Image.LANCZOS)
        if resized.height > 720:
            top = max(0, (resized.height - 720) // 3)
            resized = resized.crop((0, top, THUMB_W, min(resized.height, top + 720)))
        resized.save(dest, "JPEG", quality=82, optimize=True)


def main() -> None:
    global MEDIA
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--capture", type=Path, default=CAPTURE)
    parser.add_argument("--media", type=Path, default=MEDIA)
    parser.add_argument("--asof", default="2026-12-04", help="capture date shown in the header")
    args = parser.parse_args()
    MEDIA = args.media
    args.out.mkdir(parents=True, exist_ok=True)
    thumbs = args.out / "thumbs"
    thumbs.mkdir(exist_ok=True)

    posts = [json.loads(line) for line in (args.capture / "posts-analysis.jsonl").open(encoding="utf-8")]
    for post in posts:
        source = pick_image(post)
        post["thumb"] = None
        if source:
            dest = thumbs / f"{post['id']}.jpg"
            make_thumb(source, dest)
            post["thumb"] = f"thumbs/{dest.name}"
        if post["state"] == "live":
            cst = dt.datetime.fromtimestamp(post["created_timestamp"], dt.timezone(dt.timedelta(hours=8)))
            post["local"] = cst.strftime("%Y-%m-%d %H:%M")
        else:
            post["local"] = (post["created_at"] or "")[:16].replace("T", " ")

    live = [p for p in posts if p["state"] == "live" and p["views"]]
    total_views = sum(p["views"] for p in live)
    total_likes = sum(p["likes"] for p in live)
    kpi = {
        "posts": len(live),
        "deleted": sum(1 for p in posts if p["state"] == "deleted"),
        "views": total_views,
        "likes": total_likes,
        "median": int(stats.median(p["views"] for p in live)),
        "peak": max(live, key=lambda p: p["views"]),
        "rate": round(stats.median(p["likes"] / p["views"] for p in live) * 100, 2),
    }
    counts = collections.Counter(p.get("wardrobe") or "unknown" for p in live)
    kpi["wardrobe"] = counts.most_common(1)[0][0] if counts else "-"

    payload = json.dumps({"posts": posts, "kpi": kpi}, ensure_ascii=False, separators=(",", ":"))
    html = (PAGE.replace("__DATA__", payload)
                .replace("__POSTS__", str(len(posts)))
                .replace("__ASOF__", args.asof))
    (args.out / "index.html").write_text(html, encoding="utf-8")
    print(f"gallery: {args.out / 'index.html'} ({len(posts)} posts, {len(list(thumbs.glob('*.jpg')))} thumbs)")


PAGE = """<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>@suikakoori 全量帖子索引</title>
<style>
:root{--bg:#fff;--surface:#f8fafc;--ink:#0f172a;--muted:#475569;--line:#e2e8f0;--accent:#2563eb}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 Inter,system-ui,"PingFang SC","Microsoft YaHei",sans-serif}
header{padding:28px 24px 12px;max-width:1280px;margin:0 auto}
h1{margin:0 0 6px;font-size:24px}
.sub{color:var(--muted);font-size:14px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:20px 0 8px}
.kpi{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.kpi b{display:block;font-size:22px;line-height:1.2}
.kpi span{color:var(--muted);font-size:12px}
.chart{width:100%;max-width:1280px;margin:8px auto 0;padding:0 24px}
.chart img{width:100%;border:1px solid var(--line);border-radius:12px}
.toolbar{position:sticky;top:0;z-index:2;background:rgba(255,255,255,.94);backdrop-filter:blur(6px);border-bottom:1px solid var(--line);padding:10px 24px;display:flex;gap:8px;flex-wrap:wrap;align-items:center;max-width:1280px;margin:16px auto 0}
select,button{font:inherit;font-size:13px;padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink)}
button.on{background:var(--accent);border-color:var(--accent);color:#fff}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px;padding:20px 24px 60px;max-width:1280px;margin:0 auto}
.card{border:1px solid var(--line);border-radius:12px;overflow:hidden;background:#fff;display:flex;flex-direction:column}
.card img{width:100%;display:block;background:#f1f5f9}
.card .body{padding:10px 12px 12px;font-size:13px;color:var(--muted);display:flex;flex-direction:column;gap:6px}
.card .row{display:flex;justify-content:space-between;gap:8px;color:var(--ink)}
.card .desc{color:var(--ink);font-size:13px;line-height:1.45;display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}
.tags{display:flex;gap:4px;flex-wrap:wrap}
.tag{background:var(--surface);border:1px solid var(--line);border-radius:999px;padding:1px 7px;font-size:11px;color:var(--muted)}
.tag.ai{background:#fef2f2;border-color:#fecaca;color:#b91c1c}
.tag.del{background:#fff7ed;border-color:#fed7aa;color:#c2410c}
.muted{color:var(--muted)}
@media(max-width:640px){.grid{grid-template-columns:1fr 1fr;gap:10px;padding:14px}.card .desc{-webkit-line-clamp:3}.kpis{grid-template-columns:1fr 1fr}}
</style>
<header>
  <h1>@suikakoori（西瓜冰）全量帖子索引</h1>
  <div class="sub">__POSTS__ 条记录 · 采集于 __ASOF__ · 播放/点赞为采集时快照 · 删除帖为第三方归档恢复</div>
  <div class="kpis" id="kpis"></div>
</header>
<div class="chart"><img src="charts/timeline.png" alt="播放量时间线"></div>
<div class="toolbar">
  <select id="f-state"><option value="">全部状态</option><option value="live">在线</option><option value="deleted">已删除</option></select>
  <select id="f-wardrobe"></select>
  <select id="f-setting"></select>
  <select id="f-mood"></select>
  <select id="f-ai"><option value="">AI/真人不筛</option><option value="ai">AI 生成</option><option value="real">疑实拍</option><option value="uncertain">不确定</option></select>
  <span style="flex:1"></span>
  <button data-sort="date" class="on">按时间</button>
  <button data-sort="views">按播放</button>
  <button data-sort="likes">按点赞</button>
  <span class="muted" id="count"></span>
</div>
<div class="grid" id="grid"></div>
<script>
const DATA = __DATA__;
const L = { casual:'日常便装', dress:'连衣裙', skirt_set:'短裙套装', cosplay:'角色扮演', leather:'皮衣',
 sportswear:'运动装', school_uniform:'制服', other:'其他', swimwear:'泳装', lingerie:'内衣风',
 kimono:'和风', maid:'女仆装', sleepwear:'睡衣',
 living_room:'客厅', bedroom:'卧室', bathroom:'浴室', outdoor_nature:'户外自然', outdoor_street:'户外街景',
 studio_backdrop:'影棚背景', hotel:'酒店', car:'车内', indoor_public:'室内公共', other_setting:'其他',
 cool:'冷感', cute:'可爱', sexy:'性感', playful:'俏皮', melancholy:'忧郁', provocative:'挑逗', neutral:'中性',
 ai:'AI 生成', uncertain:'不确定', real:'疑实拍', human:'疑实拍' };
const t = v => L[v] || v;
const posts = DATA.posts, kpi = DATA.kpi;
const fmt = n => n>=1e6 ? (n/1e6).toFixed(1)+'M' : n>=1e3 ? Math.round(n/1e3)+'k' : String(n??'');
document.getElementById('kpis').innerHTML = [
 ['在线帖子', kpi.posts],['已删除', kpi.deleted],['总播放', fmt(kpi.views)],['总点赞', fmt(kpi.likes)],
 ['中位播放', fmt(kpi.median)],['点赞/播放', kpi.rate+'%'],['最高播放', fmt(kpi.peak.views)]
].map(([k,v])=>`<div class="kpi"><b>${v}</b><span>${k}</span></div>`).join('');
const uniq = k => [...new Set(posts.map(p=>p[k]).filter(Boolean))].sort();
const fill = (id,k,label) => { const el=document.getElementById(id); el.innerHTML='<option value="">'+label+'</option>'+uniq(k).map(v=>`<option>${v}</option>`).join(''); };
fill('f-wardrobe','wardrobe','全部服装'); fill('f-setting','setting','全部场景'); fill('f-mood','mood','全部情绪');
let sort='date';
function render(){
  const f={state:v('f-state'),wardrobe:v('f-wardrobe'),setting:v('f-setting'),mood:v('f-mood'),ai:v('f-ai')};
  let list=posts.filter(p=>(!f.state||p.state===f.state)&&(!f.wardrobe||p.wardrobe===f.wardrobe)&&(!f.setting||p.setting===f.setting)&&(!f.mood||p.mood===f.mood)&&(!f.ai||p.ai_generated===f.ai));
  list.sort((a,b)=> sort==='date' ? (b.local||'').localeCompare(a.local||'') : (b[sort]??-1)-(a[sort]??-1));
  document.getElementById('count').textContent = list.length+' 条';
  document.getElementById('grid').innerHTML = list.map(p=>`
    <div class="card">
      ${p.thumb?`<a href="${p.thumb.replace('thumbs/','thumbs/')}" target="_blank"><img loading="lazy" src="${p.thumb}" alt=""></a>`:''}
      <div class="body">
        <div class="row"><b>${p.local||''}</b><span>${p.state==='deleted'?'<span class="tag del">已删除</span>':''}</span></div>
        <div class="row"><span>▶ ${p.views?fmt(p.views):'—'}</span><span>♥ ${p.likes?fmt(p.likes):'—'}</span><span>🔁 ${p.reposts?fmt(p.reposts):'—'}</span></div>
        <div class="desc">${p.desc||''}</div>
        <div class="tags">
          ${p.ai_generated?`<span class="tag ${p.ai_generated==='ai'?'ai':''}">${t(p.ai_generated)}</span>`:''}
          ${p.wardrobe?`<span class="tag">${t(p.wardrobe)}</span>`:''}
          ${p.setting?`<span class="tag">${t(p.setting)}</span>`:''}
          ${p.mood?`<span class="tag">${t(p.mood)}</span>`:''}
        </div>
      </div>
    </div>`).join('');
}
const v=id=>document.getElementById(id).value;
['f-state','f-wardrobe','f-setting','f-mood','f-ai'].forEach(id=>document.getElementById(id).onchange=render);
document.querySelectorAll('[data-sort]').forEach(b=>b.onclick=()=>{sort=b.dataset.sort;document.querySelectorAll('[data-sort]').forEach(x=>x.classList.toggle('on',x===b));render();});
render();
</script>
</html>
"""

if __name__ == "__main__":
    main()
