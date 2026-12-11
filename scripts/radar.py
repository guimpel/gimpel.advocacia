#!/usr/bin/env python3
"""Collect public headlines and dates from official sources; never generate legal claims."""
import concurrent.futures as cf
import datetime as dt
import email.utils
import html
import json
import re
import sys
import unicodedata
import urllib.parse as u
import urllib.request as req
import xml.etree.ElementTree as ET
from pathlib import Path
from bs4 import BeautifulSoup
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "radar-dados.json"
NOW = dt.datetime.now(ZoneInfo("America/Sao_Paulo"))
TODAY = NOW.date()
CUTOFF = TODAY - dt.timedelta(days=45)
STJ = ("STJ", "https://res.stj.jus.br/hrestp-c-portalp/RSS.xml", "https://www.stj.jus.br/sites/portalp/Comunicacao/Ultimas-noticias", "stj.jus.br")
SOURCES = {
    "aneel": ("ANEEL", "https://www.gov.br/aneel/pt-br/assuntos/noticias/RSS", "https://www.gov.br/aneel/pt-br/assuntos/noticias", "gov.br"),
    "mcom": ("Ministério das Comunicações", "https://www.gov.br/mcom/pt-br/noticias/RSS", "https://www.gov.br/mcom/pt-br/noticias", "gov.br"),
    "anatel": ("Anatel", "https://www.gov.br/anatel/pt-br/assuntos/noticias/RSS", "https://www.gov.br/anatel/pt-br/assuntos/noticias", "gov.br"),
    "cade": ("CADE", "https://www.gov.br/cade/pt-br/assuntos/noticias/RSS", "https://www.gov.br/cade/pt-br/assuntos/noticias", "gov.br"),
    "anpd": ("ANPD", "https://www.gov.br/anpd/pt-br/assuntos/noticias/RSS", "https://www.gov.br/anpd/pt-br/assuntos/noticias", "gov.br"),
    "susep": ("SUSEP", "https://www.gov.br/susep/pt-br/central-de-conteudos/noticias/RSS", "https://www.gov.br/susep/pt-br/central-de-conteudos/noticias", "gov.br"),
    "mec": ("MEC", "https://www.gov.br/mec/pt-br/assuntos/noticias/RSS", "https://www.gov.br/mec/pt-br/assuntos/noticias", "gov.br"),
    "inep": ("INEP", "https://www.gov.br/inep/pt-br/centrais-de-conteudo/noticias/RSS", "https://www.gov.br/inep/pt-br/centrais-de-conteudo/noticias", "gov.br"),
    "stj": STJ,
    "tst": ("TST", "", "https://www.tst.jus.br/noticias", "tst.jus.br"),
    "stm": ("STM", "", "https://www.stm.jus.br/", "stm.jus.br"),
}
GROUPS = {
    "Energia elétrica": (["aneel"], ""),
    "Telecomunicações": (["anatel","mcom"], "telecom|radiofrequ|5g|banda larga|conectividade|internet|telefonia|espectro|fibra|antena|sinal"),
    "Tecnologia e indústria": (["cade","anpd","stj"], "tecnolog|digital|dados pessoais|software|inteligencia artificial|industria|plataforma|inovacao|cibernetic|patente|concorrencia"),
    "Seguros e sinistros": (["susep","stj"], "segur[oa]|sinistro|resseguro|indeniz|apolice|previdencia|capitalizacao"),
    "Educação superior": (["mec","inep"], "superior|universidad|graduacao|licenciatura|faculdade|enade|sisu|fies|prouni|credenciamento"),
    "Direito Civil": (["stj"], "civil|contrat|indeniz|responsabilidade|consumidor|imovel|propriedade|obrigac|credito|locacao|prescri"),
    "Direito de Família": (["stj"], "familia|divorcio|guarda|alimentos|pensao|uniao estavel|filiacao|partilha|heranca|sucess|parental"),
    "Direito do Trabalho": (["tst"], "trabalh|empreg|jornada|salari|assedi|demissao|rescis|sindicat|acidente|verba"),
    "Direito Educacional": (["mec","inep","stj"], "educa|ensino|escola|aluno|estudante|academ|diploma|matricula|mensalidade|universidad"),
    "Direito Penal": (["stj"], "penal|crime|condena|prisao|habeas corpus|reu|processo criminal|trafico|furto|roubo|juri|investigac"),
    "Direito Penal Militar": (["stm","stj"], "militar|justica militar|ipm|desercao|insubordinacao|codigo penal militar"),
}

def clean(s):
    return " ".join(html.unescape(s or "").split())

def norm(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))

def valid(url, domain):
    p = u.urlsplit(url)
    return p.scheme == "https" and (p.hostname == domain or (p.hostname or "").endswith("." + domain)) and not p.username and not p.password

def date_of(s):
    s = clean(s)
    if not s:
        return None
    try:
        x = dt.datetime.fromisoformat(s.replace("Z","+00:00"))
        return x.astimezone(ZoneInfo("America/Sao_Paulo")).date() if x.tzinfo else x.date()
    except ValueError:
        pass
    try:
        x = email.utils.parsedate_to_datetime(s)
        return x.date()
    except (ValueError,TypeError):
        pass
    m = re.search(r"\b(\d{2})/(\d{2})/(\d{4})\b",s)
    if m:
        try: return dt.date(int(m[3]),int(m[2]),int(m[1]))
        except ValueError: pass
    return None

def get(url, domain):
    if not valid(url,domain): raise ValueError("URL outside source domain")
    q = req.Request(url, headers={"User-Agent":"GIMPEL-Radar/1.0 (public news aggregator)","Accept":"application/rss+xml, application/atom+xml, text/html, application/xml;q=0.9,*/*;q=0.5"})
    with req.urlopen(q,timeout=12) as res:
        if not valid(res.geturl(),domain): raise ValueError("Unexpected redirect")
        return res.read(4_000_000)

def item(title, url, date, name, domain):
    if not title or len(title)<20 or not date or not CUTOFF<=date<=TODAY or not valid(url,domain): return None
    p=u.urlsplit(url)
    url=u.urlunsplit((p.scheme,p.netloc,p.path,p.query,""))
    return {"date":date.isoformat(),"source":name,"title":clean(title),"url":url,"summary":"Título da fonte oficial. Consulte o documento original."}

def feed(data, name, domain):
    root=ET.fromstring(data)
    local=lambda t:t.rsplit("}",1)[-1]
    result=[]
    for e in root.iter():
        if local(e.tag) not in ("item","entry"): continue
        def value(*keys):
            return next((clean(c.text) for c in e if local(c.tag) in keys and c.text), "")
        url=next((c.attrib.get("href") or clean(c.text) for c in e if local(c.tag)=="link" and c.attrib.get("rel","alternate")=="alternate"),"")
        x=item(value("title"),url,date_of(value("pubDate","published","date")),name,domain)
        if x: result.append(x)
    return result

def article(url, title, name, domain):
    try:
        s=BeautifulSoup(get(url,domain),"html.parser")
        date=None
        for selector in ('meta[property="article:published_time"]','meta[name="datePublished"]','meta[itemprop="datePublished"]','meta[name="DC.date.issued"]','time[itemprop="datePublished"]','.documentPublished time','.documentPublished','.published'):
            a=s.select_one(selector)
            if a:
                date=date_of(a.get("content") or a.get("datetime") or a.get_text(" ",strip=True))
                if date: break
        if not date:
            for a in s.select('script[type="application/ld+json"]'):
                m=re.search(r'"datePublished"\s*:\s*"([^"]+)"',a.get_text())
                if m:
                    date=date_of(m[1])
                    if date: break
        if not date:
            m=re.search(r"(?:Publicado em|Publicação|Data de publicação)\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})",s.get_text(" ",strip=True),re.I)
            if m: date=date_of(m[1])
        heading=s.select_one("h1")
        if heading and len(clean(heading.get_text(" ",strip=True)))>=20: title=heading.get_text(" ",strip=True)
        return item(title,url,date,name,domain)
    except Exception as e:
        print("Article skipped:",name,type(e).__name__,file=sys.stderr)
        return None

def collect(source):
    name,rss,page,domain=source
    if rss:
        try:
            rows=feed(get(rss,domain),name,domain)
            if rows: return rows,"rss"
        except Exception as e:
            print("RSS unavailable:",name,type(e).__name__,file=sys.stderr)
    try:
        s=BeautifulSoup(get(page,domain),"html.parser")
        candidates={}
        for a in s.select('main a[href], #content a[href], .noticias a[href], .news a[href], article a[href], h2 a[href], h3 a[href], a.summary'):
            title=clean(a.get_text(" ",strip=True))
            url=u.urljoin(page,a["href"])
            if len(title)<25 or not valid(url,domain): continue
            path=u.urlsplit(url).path.lower()
            if not any(k in path for k in ("/noticia","/noticias","/web/guest/","/web/","/comunicacao/","/materia","/artigo")): continue
            if domain=="gov.br" and not path.startswith(u.urlsplit(page).path.split("/pt-br")[0]+"/"): continue
            if url.rstrip("/")==page.rstrip("/") or re.search(r"\.(pdf|jpg|png|zip)$",path): continue
            candidates.setdefault(url,title)
            if len(candidates)>=12: break
        with cf.ThreadPoolExecutor(max_workers=3) as pool:
            rows=[x for x in pool.map(lambda x:article(x[0],x[1],name,domain),candidates.items()) if x]
        return rows,"html" if rows else "sem itens datados"
    except Exception as e:
        print("Source unavailable:",name,type(e).__name__,file=sys.stderr)
        return [],"indisponível"

def main():
    old=json.loads(OUT.read_text(encoding="utf-8"))
    with cf.ThreadPoolExecutor(max_workers=4) as pool:
        results=dict(zip(SOURCES,pool.map(collect,SOURCES.values())))
    groups=[]
    for g in old["groups"]:
        area=g["area"]; keys,pattern=GROUPS.get(area,([], ""))
        rows={}
        for x in g["items"]:
            date=date_of(x.get("date",""))
            if date and CUTOFF<=date<=TODAY: rows[x["url"]]=x
        for key in keys:
            for x in results[key][0]:
                if not pattern or re.search(pattern,norm(x["title"])):
                    rows.setdefault(x["url"],x)
        g["items"]=sorted(rows.values(),key=lambda x:x["date"],reverse=True)[:5]
        g["sources"]=[[SOURCES[key][0],SOURCES[key][2]] for key in keys]
        g["status"]="; ".join(SOURCES[key][0]+": "+results[key][1] for key in keys)
        groups.append(g)
    payload={"updated":TODAY.isoformat(),"checked_at":NOW.isoformat(timespec="seconds"),"groups":groups}
    OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Source results:", {k:(len(v[0]),v[1]) for k,v in results.items()})
    if not any(v[0] for v in results.values()):
        print("No new dated headlines retrieved; previous recent entries preserved.",file=sys.stderr)

if __name__=="__main__":
    if "--self-test" in sys.argv:
        xml=('<rss><channel><item><title>Uma notícia jurídica oficial de teste</title><link>https://www.stj.jus.br/noticias/teste</link><pubDate>'+TODAY.isoformat()+'</pubDate></item></channel></rss>').encode()
        assert len(feed(xml,"STJ","stj.jus.br"))==1
        assert date_of("Publicado em 01/12/2026")==dt.date(2026,12,1)
        assert not valid("https://stj.jus.br.invalid/","stj.jus.br")
        print("Self-tests passed")
    else:
        main()
