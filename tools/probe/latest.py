import json, sys
sys.path.insert(0, ".")
from src.common import load_config
from src.scraper import list_latest_ids, fetch_article
import requests, re
cfg = load_config(); src = cfg["source"]
out = []
for aid in ["6620700", "6620684"]:
    try:
        a = fetch_article(aid, src["article_url_template"]).to_dict()
        out.append(a)
    except Exception as e:
        out.append({"id": aid, "err": str(e)})
# search for more 구원파 articles
try:
    h = requests.get("https://www.nocutnews.co.kr/search?sv=%EA%B5%AC%EC%9B%90%ED%8C%8C", headers={"User-Agent": "Mozilla/5.0"}, timeout=20).text
    ids = []
    for m in re.finditer(r"/news/(\d{7})", h):
        if m.group(1) not in ids: ids.append(m.group(1))
    out.append({"search_ids": ids[:30]})
    for aid in ids[:12]:
        if aid in ("6620700", "6620684"): continue
        try:
            a = fetch_article(aid, src["article_url_template"]).to_dict(); a["body"] = a["body"][:2500]; out.append(a)
        except Exception as e: pass
except Exception as e:
    out.append({"search_err": str(e)})
print("JSONSTART" + json.dumps(out, ensure_ascii=False) + "JSONEND")
