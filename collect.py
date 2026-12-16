import os, re, json, time, html, datetime, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

DATA = "data/news.json"
UA = {"User-Agent": "Mozilla/5.0 (pku-news bot)"}
REL = re.compile(r"фенилкетонур|\bФКУ\b|phenylketonuri|fenilcetonuria|\bPKU\b|sapropterin|pegvaliase|сапроптерин|пегвалиаз", re.I)

def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()

def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()

def short(s, n=350):
    s = clean(s)
    if len(s) <= n:
        return s
    cut = s[:n]
    p = max(cut.rfind(". "), cut.rfind("! "))
    return cut[:p + 1] if p > 150 else cut.rsplit(" ", 1)[0] + "…"

def topic(t, default):
    if re.search(r"gene therap|генн\w* терап|\baav\b|crispr|mrna", t, re.I): return "Генная терапия"
    if re.search(r"sapropterin|pegvaliase|palynziq|kuvan|sepiapterin|сапроптерин|пегвалиаз|препарат|\b(fda|ema)\b", t, re.I): return "Препараты"
    if re.search(r"\bdiet|диет|питани|nutrition", t, re.I): return "Диета"
    return default

def pubmed():
    q = {"db": "pubmed", "term": "phenylketonuria[Title/Abstract]", "sort": "date", "retmax": 15,
         "retmode": "json", "datetype": "pdat", "reldate": 90}
    ids = json.loads(get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?" + urllib.parse.urlencode(q)))["esearchresult"]["idlist"]
    out = []
    if not ids:
        return out
    root = ET.fromstring(get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?" +
                             urllib.parse.urlencode({"db": "pubmed", "id": ",".join(ids), "retmode": "xml"})))
    for a in root.iter("PubmedArticle"):
        pid = a.findtext(".//PMID")
        te = a.find(".//ArticleTitle")
        title = clean("".join(te.itertext())) if te is not None else ""
        abstract = " ".join("".join(t.itertext()) for t in a.findall(".//AbstractText"))
        j = a.findtext(".//Journal/Title") or ""
        d = a.find(".//ArticleDate")
        date = "%s-%s-%s" % (d.findtext("Year"), (d.findtext("Month") or "01").zfill(2), (d.findtext("Day") or "01").zfill(2)) if d is not None else ""
        if title and pid:
            out.append(dict(title=title, summary=short(abstract), url=f"https://pubmed.ncbi.nlm.nih.gov/{pid}/",
                            source="PubMed" + (", " + j if j else ""), date=date, lang="en",
                            topic=topic(title + " " + abstract, "Исследования")))
    return out

def trials():
    q = {"query.cond": "phenylketonuria", "sort": "LastUpdatePostDate:desc", "pageSize": 10, "format": "json"}
    j = json.loads(get("https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode(q)))
    out = []
    for s in j.get("studies", []):
        p = s["protocolSection"]
        nct = p["identificationModule"]["nctId"]
        title = p["identificationModule"].get("briefTitle", "")
        summ = short(p.get("descriptionModule", {}).get("briefSummary", ""))
        date = p.get("statusModule", {}).get("lastUpdatePostDateStruct", {}).get("date", "")
        out.append(dict(title=title, summary=summ, url=f"https://clinicaltrials.gov/study/{nct}",
                        source="ClinicalTrials.gov", date=date, lang="en", topic="Клинические испытания"))
    return out

FEEDS = [("фенилкетонурия when:30d", "ru", "RU", "RU:ru", "ru"),
         ("фенилкетонурия when:30d", "ru", "KZ", "KZ:ru", "ru"),
         ("ФКУ лечение when:30d", "ru", "RU", "RU:ru", "ru"),
         ("phenylketonuria when:30d", "en-US", "US", "US:en", "en"),
         ("PKU treatment when:30d", "en-US", "US", "US:en", "en"),
         ("phenylketonuria gene therapy when:90d", "en-US", "US", "US:en", "en"),
         ("Phenylketonurie when:30d", "de", "DE", "DE:de", "de"),
         ("fenilcetonuria when:30d", "es", "ES", "ES:es", "es")]

def news():
    out = []
    for q, hl, gl, ceid, lang in FEEDS:
        try:
            root = ET.fromstring(get("https://news.google.com/rss/search?" +
                                     urllib.parse.urlencode({"q": q, "hl": hl, "gl": gl, "ceid": ceid})))
        except Exception as ex:
            print("feed error:", q, ex); continue
        for it in list(root.iter("item"))[:12]:
            title = clean(it.findtext("title"))
            src = clean(it.findtext("source"))
            if src and title.endswith(" - " + src):
                title = title[:-len(src) - 3]
            if not REL.search(title):
                continue
            try:
                date = parsedate_to_datetime(it.findtext("pubDate")).date().isoformat()
            except Exception:
                date = ""
            out.append(dict(title=title, summary="", url=it.findtext("link") or "", source=src or "Новости",
                            date=date, lang=lang, topic=topic(title, "Новости")))
    return out

try:
    items = json.load(open(DATA, encoding="utf-8"))
except Exception:
    items = []
seen = {i["url"] for i in items}
cands = []
for f in (pubmed, trials, news):
    try:
        cands += f()
    except Exception as ex:
        print(f.__name__, "error:", ex)
new = []
for c in cands:
    if c["url"].startswith("https://") and c["url"] not in seen:
        seen.add(c["url"]); new.append(c)
new = new[:40]

now = datetime.datetime.utcnow().isoformat(timespec="seconds")
added = []
for c in new:
    f = c["lang"] != "ru"
    added.append({"title_orig": c["title"], "summary_orig": c["summary"],
                  "title_ru": "" if f else c["title"],
                  "summary_ru": "" if f else c["summary"],
                  "lang": c["lang"], "source": c["source"], "url": c["url"],
                  "date": c["date"], "topic": c["topic"], "added": now})
print("new items:", len(added))
items = sorted(added + items, key=lambda x: x.get("date") or x["added"][:10], reverse=True)[:300]
os.makedirs("data", exist_ok=True)
json.dump(items, open(DATA, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

from xml.sax.saxutils import escape as xe
repo = os.environ.get("GITHUB_REPOSITORY", "user/pku-news").split("/")
def rfc(x):
    try:
        d = datetime.datetime.fromisoformat((x.get("date") or x["added"][:10])[:10] + "T00:00:00")
    except Exception:
        d = datetime.datetime.utcnow()
    return d.strftime("%a, %d %b %Y 00:00:00 +0000")
rows = "".join(f"<item><title>{xe(x['title_ru'] or x['title_orig'])}</title><link>{xe(x['url'])}</link><guid>{xe(x['url'])}</guid><description>{xe((x['summary_ru'] or x['summary_orig']) + ' (Источник: ' + x['source'] + ')')}</description><pubDate>{rfc(x)}</pubDate></item>" for x in items[:30])
open("data/feed.xml", "w", encoding="utf-8").write(f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>ФКУ: новости о лечении</title><link>https://{repo[0]}.github.io/{repo[-1]}/</link><description>Новости о лечении фенилкетонурии</description>{rows}</channel></rss>')

tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT")
if tok and chat:
    for x in added[:5]:
        text = f"{(x['title_ru'] or x['title_orig'])}\n\n{(x['summary_ru'] or x['summary_orig'])}\n\nИсточник: {x['source']}\n{x['url']}".replace("\n\n\n", "\n\n")
        try:
            urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage",
                                   urllib.parse.urlencode({"chat_id": chat, "text": text}).encode(), timeout=20)
        except Exception as ex:
            print("Telegram error:", ex)

nw = datetime.datetime.utcnow()
if tok and chat and nw.weekday() == 0 and nw.hour < 4:
    since = (nw - datetime.timedelta(days=7)).date().isoformat()
    wk = [x for x in items if x["added"][:10] >= since][:7]
    if wk:
        text = "Дайджест недели\n\n" + "\n\n".join(f"• {x['title_ru'] or x['title_orig']}\n{x['url']}" for x in wk)
        try:
            urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage",
                                   urllib.parse.urlencode({"chat_id": chat, "text": text}).encode(), timeout=20)
        except Exception as ex:
            print("Digest error:", ex)
