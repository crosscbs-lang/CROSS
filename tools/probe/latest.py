import json, sys
sys.path.insert(0, ".")
from src.common import load_config
from src.scraper import list_latest_ids, fetch_article
cfg = load_config(); src = cfg["source"]
ids = list_latest_ids(src["list_urls"])[:40]
out = []
for aid, t in ids:
    try:
        a = fetch_article(aid, src["article_url_template"]).to_dict()
        a["body"] = a["body"][:1500]
        out.append(a)
    except Exception as e:
        out.append({"id": aid, "title": t, "err": str(e)})
print("JSONSTART" + json.dumps(out, ensure_ascii=False) + "JSONEND")
